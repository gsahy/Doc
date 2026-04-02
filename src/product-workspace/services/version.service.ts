/**
 * Version Service — Product Version 生命周期
 * 对应白皮书 Section 4.3.2
 */

import type { Database } from "../../common/middleware/db.plugin";
import type { AuditLogger } from "../../common/middleware/audit.plugin";
import type { ProductVersion, VersionStatus } from "../../common/models";

interface CreateVersionInput {
  workspaceId: string;
  versionNumber: string;
  firmwareAssetId: string;
  cryptoAssetIds: string[];
  deviceConfigId: string;
  programmingStationPackageId?: string;
  changeNotes?: string;
  createdBy: string;
}

export class VersionService {
  constructor(private db: Database, private audit: AuditLogger) {}

  async create(input: CreateVersionInput): Promise<ProductVersion> {
    // 检查版本号在该 workspace 内唯一
    const existing = await this.db.productVersion.findFirst({
      where: { workspaceId: input.workspaceId, versionNumber: input.versionNumber },
    });
    if (existing) {
      throw new Error(
        `Version ${input.versionNumber} already exists in this workspace. Create a new version number.`
      );
    }

    const version = await this.db.productVersion.create({
      data: {
        workspaceId: input.workspaceId,
        versionNumber: input.versionNumber,
        status: "DRAFT",
        firmwareAssetId: input.firmwareAssetId,
        deviceConfigId: input.deviceConfigId,
        programmingStationPackageId: input.programmingStationPackageId,
        changeNotes: input.changeNotes,
        createdBy: input.createdBy,
      },
    });

    await this.audit.record("VERSION_CREATED", {
      versionId: version.id,
      workspaceId: input.workspaceId,
      versionNumber: input.versionNumber,
      actorId: input.createdBy,
    });

    return version as unknown as ProductVersion;
  }

  async approve(versionId: string, approvedBy: string, notes?: string): Promise<ProductVersion> {
    const version = await this.db.productVersion.findUnique({ where: { id: versionId } });
    if (!version) throw new Error("Version not found");

    if (!["DRAFT", "PENDING_APPROVAL"].includes(version.status)) {
      throw new Error(`Cannot approve version in status: ${version.status}`);
    }

    const updated = await this.db.productVersion.update({
      where: { id: versionId },
      data: {
        status: "APPROVED",
        approvedBy,
        approvedAt: new Date(),
      },
    });

    await this.audit.record("VERSION_APPROVED", {
      versionId,
      versionNumber: version.versionNumber,
      approvedBy,
      notes,
      // 每次审批都产生不可篡改记录（EU CRA 合规取证）
      complianceNote: "Approval record is tamper-evident via audit chain hash",
    });

    return updated as unknown as ProductVersion;
  }

  async reject(versionId: string, rejectedBy: string, reason: string): Promise<ProductVersion> {
    const version = await this.db.productVersion.findUnique({ where: { id: versionId } });
    if (!version) throw new Error("Version not found");

    const updated = await this.db.productVersion.update({
      where: { id: versionId },
      data: {
        status: "REJECTED",
        rejectionReason: reason,
      },
    });

    await this.audit.record("VERSION_REJECTED", {
      versionId,
      versionNumber: version.versionNumber,
      rejectedBy,
      reason,
    });

    return updated as unknown as ProductVersion;
  }

  async list(
    workspaceId: string,
    filters: { status?: VersionStatus; page?: number; limit?: number }
  ): Promise<{ versions: ProductVersion[]; total: number }> {
    const page = filters.page ?? 1;
    const limit = filters.limit ?? 20;

    const [versions, total] = await Promise.all([
      this.db.productVersion.findMany({
        where: {
          workspaceId,
          ...(filters.status && { status: filters.status }),
        },
        orderBy: { createdAt: "desc" },
        skip: (page - 1) * limit,
        take: limit,
      }),
      this.db.productVersion.count({
        where: {
          workspaceId,
          ...(filters.status && { status: filters.status }),
        },
      }),
    ]);

    return { versions: versions as unknown as ProductVersion[], total };
  }

  async getById(versionId: string, workspaceId: string): Promise<ProductVersion | null> {
    return this.db.productVersion.findFirst({
      where: { id: versionId, workspaceId },
      include: {
        firmware: true,
        deviceConfig: true,
      },
    }) as unknown as ProductVersion | null;
  }
}
