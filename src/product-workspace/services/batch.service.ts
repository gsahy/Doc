/**
 * Batch Service — 生产批次业务逻辑
 * 对应白皮书 Section 3 (Step 3), Section 6.2
 */

import type { Database } from "../../common/middleware/db.plugin";
import type { VaultClient } from "../../common/crypto/vault-client";
import type { AuditLogger } from "../../common/middleware/audit-logger";
import {
  BatchStatus,
  type ProductionBatch,
  type DeviceProductionRecord,
} from "../../common/models";
import { addDays } from "../../common/utils/date";

interface CreateBatchInput {
  workspaceId: string;
  productVersionId: string;
  factoryId: string;
  authorizedQuantity: number;
  validityDays?: number;
  productionOrderRef?: string;
  createdBy: string;
}

export class BatchService {
  constructor(
    private db: Database,
    private vault: VaultClient,
    private audit: AuditLogger
  ) {}

  async create(input: CreateBatchInput): Promise<ProductionBatch> {
    // 1. 验证 Product Version 已审批
    const version = await this.db.productVersion.findUnique({
      where: { id: input.productVersionId },
      include: { workspace: true },
    });

    if (!version) throw new Error("Product Version not found");
    if (version.status !== "approved") {
      throw new Error(`Product Version must be approved before batch creation (status: ${version.status})`);
    }
    if (version.workspaceId !== input.workspaceId) {
      throw new Error("Product Version does not belong to this workspace");
    }

    // 2. 验证 governance policy 约束（不可绕过）
    const policy = version.workspace.governancePolicy;
    if (input.authorizedQuantity > policy.maxQuantityPerBatch) {
      throw new Error(
        `Authorized quantity (${input.authorizedQuantity}) exceeds workspace policy limit (${policy.maxQuantityPerBatch})`
      );
    }

    const validityDays = input.validityDays ?? policy.batchValidityDays;
    if (validityDays > policy.batchValidityDays) {
      throw new Error(
        `Requested validity (${validityDays} days) exceeds workspace policy limit (${policy.batchValidityDays} days)`
      );
    }

    // 3. 创建批次记录
    const now = new Date();
    const batch = await this.db.productionBatch.create({
      data: {
        workspaceId: input.workspaceId,
        productVersionId: input.productVersionId,
        factoryId: input.factoryId,
        authorizedQuantity: input.authorizedQuantity,
        provisionedCount: 0,
        validFrom: now,
        validUntil: addDays(now, validityDays),
        status: BatchStatus.CREATED,
        productionOrderRef: input.productionOrderRef,
        createdBy: input.createdBy,
      },
    });

    await this.audit.record({
      action: "BATCH_CREATED",
      batchId: batch.id,
      actorId: input.createdBy,
      workspaceId: input.workspaceId,
      factoryId: input.factoryId,
      authorizedQuantity: input.authorizedQuantity,
    });

    // 4. 触发 Vault 生成批次授权包（异步）
    this.triggerAuthPackageGeneration(batch).catch((err) => {
      console.error("Failed to generate batch auth package:", err);
    });

    return batch as unknown as ProductionBatch;
  }

  private async triggerAuthPackageGeneration(batch: any): Promise<void> {
    // 获取工厂 Identity 公钥
    const factory = await this.db.factory.findUnique({ where: { id: batch.factoryId } });
    if (!factory?.factoryIdentityCertificate) {
      throw new Error(`Factory ${batch.factoryId} is not activated (no identity certificate)`);
    }

    // 获取 Product Version 关联的所有数字资产
    const version = await this.db.productVersion.findUnique({
      where: { id: batch.productVersionId },
      include: {
        firmwareAsset: true,
        cryptoAssets: true,
        deviceConfig: true,
      },
    });

    // 请求 Vault 生成双层加密授权包
    const pkg = await this.vault.generateBatchAuthPackage({
      batchId: batch.id,
      factoryId: batch.factoryId,
      factoryIdentityPublicKeyPem: factory.factoryIdentityCertificate,
      firmwareUrl: version!.firmwareAsset.storageUrl,
      firmwareChecksum: version!.firmwareAsset.checksum,
      productKeyIds: version!.cryptoAssets.map((a: any) => a.keyId),
      deviceConfigs: version!.deviceConfig,
      authorizedQuantity: batch.authorizedQuantity,
      validUntil: batch.validUntil,
    });

    // 更新批次状态
    await this.db.productionBatch.update({
      where: { id: batch.id },
      data: {
        status: BatchStatus.AUTHORIZED,
        authorizationPackageId: pkg.id,
      },
    });

    await this.audit.record({
      action: "BATCH_AUTH_PACKAGE_GENERATED",
      batchId: batch.id,
      packageId: pkg.id,
      vaultSignaturePresent: true,
    });
  }

  async revoke(batchId: string, revokedBy: string, reason: string): Promise<ProductionBatch> {
    const batch = await this.db.productionBatch.findUnique({ where: { id: batchId } });
    if (!batch) throw new Error("Batch not found");

    if ([BatchStatus.COMPLETED, BatchStatus.REVOKED, BatchStatus.EXPIRED].includes(batch.status as BatchStatus)) {
      throw new Error(`Batch cannot be revoked from status: ${batch.status}`);
    }

    // 通知 Vault + Factory Service 触发 EdgeHSM 密钥销毁
    await this.vault.revokeBatch(batchId);

    const updated = await this.db.productionBatch.update({
      where: { id: batchId },
      data: {
        status: BatchStatus.REVOKED,
        revokedBy,
        revokedAt: new Date(),
        revokeReason: reason,
      },
    });

    await this.audit.record({
      action: "BATCH_REVOKED",
      batchId,
      revokedBy,
      reason,
      keyDestructionTriggered: true,
    });

    return updated as unknown as ProductionBatch;
  }

  async verifyFactoryOwnership(factoryId: string, tenantId: string): Promise<boolean> {
    const factory = await this.db.factory.findFirst({
      where: { id: factoryId, tenantId },
    });
    return factory !== null;
  }

  async list(workspaceId: string, filters: { status?: BatchStatus; factoryId?: string }) {
    return this.db.productionBatch.findMany({
      where: {
        workspaceId,
        ...(filters.status && { status: filters.status }),
        ...(filters.factoryId && { factoryId: filters.factoryId }),
      },
      orderBy: { createdAt: "desc" },
    });
  }

  async getById(batchId: string, workspaceId: string) {
    return this.db.productionBatch.findFirst({
      where: { id: batchId, workspaceId },
      include: { _count: { select: { deviceRecords: true } } },
    });
  }

  async getDeviceRecords(
    batchId: string,
    filters: { outcome?: "success" | "failed"; page?: number; limit?: number }
  ): Promise<DeviceProductionRecord[]> {
    const page = filters.page ?? 1;
    const limit = filters.limit ?? 50;
    return this.db.deviceProductionRecord.findMany({
      where: {
        batchId,
        ...(filters.outcome && { outcome: filters.outcome }),
      },
      skip: (page - 1) * limit,
      take: limit,
      orderBy: { timestamps: { provisioningCompleted: "desc" } },
    }) as unknown as DeviceProductionRecord[];
  }
}
