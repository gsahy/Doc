/**
 * Product Workspace API Routes
 * 对应白皮书 Section 4.3, 5.3–5.4
 *
 * 访问控制：
 * - 创建 Workspace：需要 Product Manager 角色
 * - 查看 Workspace：仅限 workspace 成员（严格隔离，无跨 workspace 可见性）
 * - 修改 governance policy：仅 Product Manager
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { WorkspaceService } from "../services/workspace.service";
import { requireTenantRole, requireWorkspaceRole } from "../../common/auth/role-guard";
import { TenantRole, WorkspaceRole, WorkspaceEnvironment } from "../../common/models";

export async function workspaceRoutes(fastify: FastifyInstance) {
  const svc = new WorkspaceService(fastify.db, fastify.audit);

  /**
   * POST /workspaces
   * 创建产品工作空间（仅 Product Manager）
   */
  fastify.post(
    "/",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Body: {
          name: string;
          description?: string;
          environment: WorkspaceEnvironment;
          governancePolicy: {
            maxQuantityPerBatch: number;
            batchValidityDays: number;
            versionApprovalMode: "manual" | "auto";
          };
        };
      }>,
      reply: FastifyReply
    ) => {
      const workspace = await svc.create({
        ...req.body,
        tenantId: req.user.tenantId,
        createdBy: req.user.id,
      });
      return reply.code(201).send(workspace);
    }
  );

  /**
   * GET /workspaces
   * 列出当前用户可访问的 workspace（严格隔离）
   */
  fastify.get("/", async (req: FastifyRequest, reply: FastifyReply) => {
    const workspaces = await svc.listForUser(req.user.id, req.user.tenantId);
    return workspaces;
  });

  /**
   * GET /workspaces/:workspaceId
   * 获取 workspace 详情（需要 workspace 成员身份）
   */
  fastify.get(
    "/:workspaceId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string } }>,
      reply: FastifyReply
    ) => {
      const ws = await svc.getById(req.params.workspaceId);
      if (!ws) return reply.code(404).send({ error: "Workspace not found" });
      return ws;
    }
  );

  /**
   * PATCH /workspaces/:workspaceId/policy
   * 更新 governance policy（仅 Product Manager）
   *
   * 注意：governance policy 修改不影响已授权批次，仅影响后续批次
   */
  fastify.patch(
    "/:workspaceId/policy",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: Partial<{
          maxQuantityPerBatch: number;
          batchValidityDays: number;
          versionApprovalMode: "manual" | "auto";
        }>;
      }>,
      reply: FastifyReply
    ) => {
      const updated = await svc.updatePolicy(req.params.workspaceId, req.body, req.user.id);
      return updated;
    }
  );

  /**
   * DELETE /workspaces/:workspaceId
   * 仅在没有活跃批次时允许删除（Product Manager）
   */
  fastify.delete(
    "/:workspaceId",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string } }>,
      reply: FastifyReply
    ) => {
      await svc.delete(req.params.workspaceId, req.user.id);
      return reply.code(204).send();
    }
  );
}
