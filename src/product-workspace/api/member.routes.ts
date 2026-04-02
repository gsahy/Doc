/**
 * Workspace Member Routes — 多方协作管理
 * 对应白皮书 Section 4.3.1, 5.4
 *
 * 核心设计：
 * - Product Manager 邀请成员并分配 workspace 角色
 * - 成员可以是同 tenant 用户，也可以是外部合作方（ODM / 合同工厂）
 * - 严格隔离：无跨 workspace 可见性
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { requireTenantRole, requireWorkspaceRole } from "../../common/auth/auth.plugin";
import { TenantRole, WorkspaceRole } from "../../common/models";

export async function memberRoutes(fastify: FastifyInstance) {

  /**
   * POST /workspaces/:workspaceId/members
   * 邀请成员并分配角色（仅 Product Manager）
   *
   * 支持：
   * - 同 tenant 用户（by userId）
   * - 外部合作方（by email，系统发送邀请）
   */
  fastify.post(
    "/:workspaceId/members",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: {
          userId?: string;
          email?: string;      // 外部合作方（ODM / 工厂）
          role: WorkspaceRole;
        };
      }>,
      reply: FastifyReply
    ) => {
      const { workspaceId } = req.params;
      const { userId, email, role } = req.body;

      if (!userId && !email) {
        return reply.code(400).send({ error: "Either userId or email is required" });
      }

      // 确保 workspace 属于当前 PM
      const ws = await fastify.db.productWorkspace.findFirst({
        where: { id: workspaceId, createdBy: req.user.id },
      });
      if (!ws) return reply.code(403).send({ error: "Not the owner of this workspace" });

      let targetUserId = userId;

      if (!targetUserId && email) {
        // 外部邀请：查找或创建用户记录
        let user = await fastify.db.user.findFirst({ where: { email } });
        if (!user) {
          // 创建占位用户（待其通过 OIDC 登录后完善）
          user = await fastify.db.user.create({
            data: {
              tenantId: req.user.tenantId,
              email,
              tenantRole: "NORMAL_USER",
            },
          });
          // TODO: 发送邀请邮件
        }
        targetUserId = user.id;
      }

      // 检查是否已是成员
      const existing = await fastify.db.workspaceMember.findFirst({
        where: { workspaceId, userId: targetUserId! },
      });
      if (existing) {
        return reply.code(409).send({ error: "User is already a member of this workspace" });
      }

      const member = await fastify.db.workspaceMember.create({
        data: {
          workspaceId,
          userId: targetUserId!,
          role,
          invitedBy: req.user.id,
        },
      });

      await fastify.audit.record("WORKSPACE_MEMBER_ADDED", {
        workspaceId,
        addedUserId: targetUserId,
        role,
        invitedBy: req.user.id,
      });

      return reply.code(201).send(member);
    }
  );

  /**
   * GET /workspaces/:workspaceId/members
   * 列出成员（任意成员可查看）
   */
  fastify.get(
    "/:workspaceId/members",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string } }>,
      _reply: FastifyReply
    ) => {
      const members = await fastify.db.workspaceMember.findMany({
        where: { workspaceId: req.params.workspaceId },
        include: { user: { select: { id: true, email: true, tenantRole: true } } },
      });
      return members;
    }
  );

  /**
   * PATCH /workspaces/:workspaceId/members/:userId
   * 更新成员角色（Product Manager）
   */
  fastify.patch(
    "/:workspaceId/members/:userId",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; userId: string };
        Body: { role: WorkspaceRole };
      }>,
      reply: FastifyReply
    ) => {
      const { workspaceId, userId } = req.params;

      const updated = await fastify.db.workspaceMember.updateMany({
        where: { workspaceId, userId },
        data: { role: req.body.role },
      });

      if (updated.count === 0) return reply.code(404).send({ error: "Member not found" });

      await fastify.audit.record("WORKSPACE_MEMBER_ROLE_CHANGED", {
        workspaceId,
        targetUserId: userId,
        newRole: req.body.role,
        changedBy: req.user.id,
      });

      return { workspaceId, userId, role: req.body.role };
    }
  );

  /**
   * DELETE /workspaces/:workspaceId/members/:userId
   * 移除成员（Product Manager）
   */
  fastify.delete(
    "/:workspaceId/members/:userId",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string; userId: string } }>,
      reply: FastifyReply
    ) => {
      const { workspaceId, userId } = req.params;

      await fastify.db.workspaceMember.deleteMany({ where: { workspaceId, userId } });

      await fastify.audit.record("WORKSPACE_MEMBER_REMOVED", {
        workspaceId,
        removedUserId: userId,
        removedBy: req.user.id,
      });

      return reply.code(204).send();
    }
  );
}
