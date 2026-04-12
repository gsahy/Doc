/**
 * Product Version API Routes
 * 对应白皮书 Section 4.3.2
 *
 * 关键约束（平台技术强制，非流程约束）：
 * - Version Manager 提交版本后，必须经 Product Manager 审批才能用于批次授权
 * - 每次修改必须创建新版本（保留完整历史，不可原地修改）
 * - 自动审批模式：platform 自动记录审批记录，仍可审计
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { VersionService } from "../services/version.service";
import { requireWorkspaceRole, requireTenantRole } from "../../common/auth/role-guard";
import { TenantRole, WorkspaceRole, VersionStatus } from "../../common/models";

export async function versionRoutes(fastify: FastifyInstance) {
  const svc = new VersionService(fastify.db, fastify.audit);

  /**
   * POST /workspaces/:workspaceId/versions
   * 创建 Product Version（Version Manager）
   */
  fastify.post(
    "/:workspaceId/versions",
    { preHandler: requireWorkspaceRole(WorkspaceRole.VERSION_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: {
          moduleId: string;
          versionNumber: string;
          firmwareAssetId: string;
          cryptoAssetIds: string[];
          deviceConfigId: string;
          programmingStationPackageId?: string;
          changeNotes?: string;
        };
      }>,
      reply: FastifyReply
    ) => {
      const version = await svc.create({
        workspaceId: req.params.workspaceId,
        createdBy: req.user.id,
        ...req.body,
      });

      // 自动审批模式：直接推进到 APPROVED
      const ws = await fastify.db.workspace.findUnique({ where: { id: req.params.workspaceId } });
      if (ws?.governancePolicy.versionApprovalMode === "auto") {
        return await svc.approve(version.id, "system:auto-approval");
      }

      return reply.code(201).send(version);
    }
  );

  /**
   * GET /workspaces/:workspaceId/versions
   * 列出版本历史（任意 workspace 成员）
   */
  fastify.get(
    "/:workspaceId/versions",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Querystring: { status?: VersionStatus; page?: number; limit?: number };
      }>,
      _reply: FastifyReply
    ) => {
      return svc.list(req.params.workspaceId, req.query);
    }
  );

  /**
   * POST /workspaces/:workspaceId/versions/:versionId/approve
   * 审批版本（Product Manager）
   *
   * 审批后该版本可用于 Production Batch 创建
   */
  fastify.post(
    "/:workspaceId/versions/:versionId/approve",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; versionId: string };
        Body: { notes?: string };
      }>,
      _reply: FastifyReply
    ) => {
      const version = await svc.approve(req.params.versionId, req.user.id, req.body.notes);
      return version;
    }
  );

  /**
   * POST /workspaces/:workspaceId/versions/:versionId/reject
   * 拒绝版本（Product Manager）
   */
  fastify.post(
    "/:workspaceId/versions/:versionId/reject",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; versionId: string };
        Body: { reason: string };
      }>,
      _reply: FastifyReply
    ) => {
      return svc.reject(req.params.versionId, req.user.id, req.body.reason);
    }
  );

  /**
   * GET /workspaces/:workspaceId/versions/:versionId
   * 获取版本详情，包含完整数字资产快照
   */
  fastify.get(
    "/:workspaceId/versions/:versionId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string; versionId: string } }>,
      reply: FastifyReply
    ) => {
      const version = await svc.getById(req.params.versionId, req.params.workspaceId);
      if (!version) return reply.code(404).send({ error: "Version not found" });
      return version;
    }
  );
}
