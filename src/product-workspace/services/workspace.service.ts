/**
 * Workspace Service — 产品工作空间业务逻辑
 */

import type { Database } from "../../common/middleware/db.plugin";
import type { AuditLogger } from "../../common/middleware/audit.plugin";
import type { ProductWorkspace } from "../../common/models";

interface CreateWorkspaceInput {
  name: string;
  description?: string;
  environment: "PRODUCTION" | "TESTING";
  governancePolicy: {
    maxQuantityPerBatch: number;
    batchValidityDays: number;
    versionApprovalMode: "manual" | "auto";
  };
  tenantId: string;
  createdBy: string;
}

export class WorkspaceService {
  constructor(private db: Database, private audit: AuditLogger) {}

  async create(input: CreateWorkspaceInput): Promise<ProductWorkspace> {
    const ws = await this.db.productWorkspace.create({
      data: {
        name: input.name,
        description: input.description,
        environment: input.environment,
        tenantId: input.tenantId,
        createdBy: input.createdBy,
        maxQuantityPerBatch: input.governancePolicy.maxQuantityPerBatch,
        batchValidityDays: input.governancePolicy.batchValidityDays,
        versionApprovalMode: input.governancePolicy.versionApprovalMode,
      },
    });

    await this.audit.record("WORKSPACE_CREATED", {
      workspaceId: ws.id,
      name: ws.name,
      actorId: input.createdBy,
      tenantId: input.tenantId,
    });

    return ws as unknown as ProductWorkspace;
  }

  async listForUser(userId: string, tenantId: string): Promise<ProductWorkspace[]> {
    // 仅返回用户是成员的 workspace（严格隔离）
    const memberships = await this.db.workspaceMember.findMany({
      where: { userId },
      select: { workspaceId: true },
    });
    const memberIds = memberships.map((m: any) => m.workspaceId);

    // 加上用户自己创建的 workspace
    return this.db.productWorkspace.findMany({
      where: {
        tenantId,
        OR: [{ id: { in: memberIds } }, { createdBy: userId }],
      },
      orderBy: { createdAt: "desc" },
    }) as unknown as ProductWorkspace[];
  }

  async getById(workspaceId: string): Promise<ProductWorkspace | null> {
    return this.db.productWorkspace.findUnique({
      where: { id: workspaceId },
    }) as unknown as ProductWorkspace | null;
  }

  async updatePolicy(
    workspaceId: string,
    policy: Partial<{ maxQuantityPerBatch: number; batchValidityDays: number; versionApprovalMode: string }>,
    updatedBy: string
  ): Promise<ProductWorkspace> {
    const updated = await this.db.productWorkspace.update({
      where: { id: workspaceId },
      data: {
        ...(policy.maxQuantityPerBatch !== undefined && { maxQuantityPerBatch: policy.maxQuantityPerBatch }),
        ...(policy.batchValidityDays !== undefined && { batchValidityDays: policy.batchValidityDays }),
        ...(policy.versionApprovalMode !== undefined && { versionApprovalMode: policy.versionApprovalMode }),
      },
    });

    await this.audit.record("WORKSPACE_POLICY_UPDATED", {
      workspaceId,
      changes: policy,
      actorId: updatedBy,
      note: "Policy changes apply to future batches only, not existing ones",
    });

    return updated as unknown as ProductWorkspace;
  }

  async delete(workspaceId: string, deletedBy: string): Promise<void> {
    // 检查是否有活跃批次
    const activeBatches = await this.db.productionBatch.count({
      where: { workspaceId, status: { in: ["active", "authorized", "delivered"] } },
    });

    if (activeBatches > 0) {
      throw new Error(
        `Cannot delete workspace with ${activeBatches} active batch(es). Revoke all batches first.`
      );
    }

    await this.db.productWorkspace.delete({ where: { id: workspaceId } });
    await this.audit.record("WORKSPACE_DELETED", { workspaceId, actorId: deletedBy });
  }
}
