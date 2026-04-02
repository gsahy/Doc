/**
 * Asset Service — 数字资产管理
 * 对应白皮书 Section 4.3.1
 */

import type { Database } from "../../common/middleware/db.plugin";
import type { AuditLogger } from "../../common/middleware/audit.plugin";
import crypto from "crypto";

interface StorageClient {
  upload(bucket: string, key: string, data: Buffer, contentType: string): Promise<string>;
}

interface UploadFirmwareInput {
  workspaceId: string;
  file: { filename: string; toBuffer: () => Promise<Buffer> };
  uploadedBy: string;
}

interface AddCryptoAssetInput {
  workspaceId: string;
  keyId: string;
  keyType: "asymmetric" | "symmetric";
  purpose: string;
  label?: string;
  grantedByKeyManagerId: string;
}

interface CreateDeviceConfigInput {
  workspaceId: string;
  name: string;
  chipFamily: string;
  secureBootEnabled: boolean;
  secureDebugConfig: Record<string, unknown>;
  customFields?: Record<string, unknown>;
  createdBy: string;
}

export class AssetService {
  constructor(
    private db: Database,
    private storage: StorageClient,
    private audit: AuditLogger
  ) {}

  // ── 固件资产 ──────────────────────────────────

  async uploadFirmware(input: UploadFirmwareInput) {
    const buffer = await input.file.toBuffer();

    // 计算 SHA-256 校验和
    const checksum = "sha256:" + crypto.createHash("sha256").update(buffer).digest("hex");

    // 上传到对象存储（MinIO / S3）
    const storageKey = `${input.workspaceId}/firmware/${Date.now()}-${input.file.filename}`;
    const storageUrl = await this.storage.upload(
      "obis-artifacts",
      storageKey,
      buffer,
      "application/octet-stream"
    );

    // 从文件名提取版本（实际场景应从 metadata 中获取）
    const version = input.file.filename.replace(/[^0-9.]/g, "") || "unknown";

    const asset = await this.db.firmwareAsset.create({
      data: {
        workspaceId: input.workspaceId,
        name: input.file.filename,
        version,
        checksum,
        storageUrl,
        sizeBytes: BigInt(buffer.length),
        uploadedBy: input.uploadedBy,
      },
    });

    await this.audit.record("FIRMWARE_UPLOADED", {
      assetId: asset.id,
      workspaceId: input.workspaceId,
      filename: input.file.filename,
      checksum,
      sizeBytes: buffer.length,
      actorId: input.uploadedBy,
    });

    return asset;
  }

  async listFirmware(workspaceId: string) {
    return this.db.firmwareAsset.findMany({
      where: { workspaceId },
      orderBy: { uploadedAt: "desc" },
      // 不返回 storageUrl（安全考量，避免直接暴露内部存储路径）
      select: {
        id: true,
        name: true,
        version: true,
        checksum: true,
        sizeBytes: true,
        uploadedBy: true,
        uploadedAt: true,
      },
    });
  }

  // ── 密码学资产引用 ────────────────────────────

  async addCryptoAsset(input: AddCryptoAssetInput) {
    const asset = await this.db.cryptoAssetRef.create({
      data: {
        workspaceId: input.workspaceId,
        keyId: input.keyId,
        keyType: input.keyType,
        purpose: input.purpose,
        label: input.label,
        grantedByKeyManagerId: input.grantedByKeyManagerId,
      },
    });

    await this.audit.record("CRYPTO_ASSET_ADDED", {
      assetId: asset.id,
      workspaceId: input.workspaceId,
      keyId: input.keyId,
      purpose: input.purpose,
      note: "Key material remains in Vault HSM boundary",
    });

    return asset;
  }

  // ── 设备配置 ──────────────────────────────────

  async createDeviceConfig(input: CreateDeviceConfigInput) {
    const config = await this.db.deviceConfig.create({
      data: {
        workspaceId: input.workspaceId,
        name: input.name,
        chipFamily: input.chipFamily,
        secureBootEnabled: input.secureBootEnabled,
        secureDebugConfig: input.secureDebugConfig,
        customFields: input.customFields ?? {},
        createdBy: input.createdBy,
      },
    });

    await this.audit.record("DEVICE_CONFIG_CREATED", {
      configId: config.id,
      workspaceId: input.workspaceId,
      chipFamily: input.chipFamily,
      secureBootEnabled: input.secureBootEnabled,
      actorId: input.createdBy,
    });

    return config;
  }

  async listConfigs(workspaceId: string) {
    return this.db.deviceConfig.findMany({
      where: { workspaceId },
      orderBy: { createdAt: "desc" },
    });
  }

  async updateDeviceConfig(
    configId: string,
    updates: Partial<{
      secureBootEnabled: boolean;
      secureDebugConfig: Record<string, unknown>;
      customFields: Record<string, unknown>;
    }>,
    updatedBy: string
  ) {
    const updated = await this.db.deviceConfig.update({
      where: { id: configId },
      data: updates,
    });

    await this.audit.record("DEVICE_CONFIG_UPDATED", {
      configId,
      changes: Object.keys(updates),
      actorId: updatedBy,
    });

    return updated;
  }
}
