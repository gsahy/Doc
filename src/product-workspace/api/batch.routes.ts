/**
 * Production Batch API Routes
 * 对应白皮书 Section 3 (Step 3), Section 5.4
 *
 * 批次生命周期：
 *   CREATED → AUTHORIZED → DELIVERED → ACTIVE → COMPLETED / EXPIRED / REVOKED
 *
 * 安全约束（平台强制）：
 * - 批次数量不能超过 governance policy 定义的 maxQuantityPerBatch
 * - 批次有效期不能超过 batchValidityDays
 * - Batch Manager 只能授权给自己 tenant 内的工厂
 * - Product Manager 可随时撤销任何批次
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { BatchService } from "../services/batch.service";
import { requireWorkspaceRole, requireTenantRole } from "../../common/auth/role-guard";
import { TenantRole, WorkspaceRole, BatchStatus } from "../../common/models";

export async function batchRoutes(fastify: FastifyInstance) {
  const svc = new BatchService(fastify.db, fastify.vault, fastify.audit);

  /**
   * POST /workspaces/:workspaceId/batches
   * 创建生产批次授权（Batch Manager）
   *
   * Chip → Module 化（PDR-MOD-004）：
   *   - Batch 通过 productVersionId 隐含 moduleId（Version 1:1 绑定 Module）
   *   - 前端 Create Batch 时选择 Version（如 "V1.0.1_ModuleA"），无需独立 moduleId 字段
   *   - 后端从 productVersion.moduleId 自动获取 Module 信息并写入 audit log
   *
   * 流程：
   * 1. 验证目标版本已审批
   * 2. 检查 governance policy 约束（数量/有效期）
   * 3. 触发 Vault 生成批次授权包
   * 4. 推送给 Factory Service（或等待手动导入）
   */
  fastify.post(
    "/:workspaceId/batches",
    { preHandler: requireWorkspaceRole(WorkspaceRole.BATCH_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: {
          productVersionId: string;
          factoryId: string;
          authorizedQuantity: number;
          validityDays?: number;
          productionOrderRef?: string;
        };
      }>,
      reply: FastifyReply
    ) => {
      const { workspaceId } = req.params;
      const { productVersionId, factoryId, authorizedQuantity, validityDays, productionOrderRef } =
        req.body;

      // 校验：目标工厂必须在 Batch Manager 自己 tenant 内
      const factoryOwnedByTenant = await svc.verifyFactoryOwnership(factoryId, req.user.tenantId);
      if (!factoryOwnedByTenant) {
        return reply.code(403).send({
          error: "Batch Manager can only authorize to factories within their own tenant",
        });
      }

      const batch = await svc.create({
        workspaceId,
        productVersionId,
        factoryId,
        authorizedQuantity,
        validityDays,
        productionOrderRef,
        createdBy: req.user.id,
      });

      return reply.code(201).send(batch);
    }
  );

  /**
   * GET /workspaces/:workspaceId/batches
   * 列出批次（workspace 成员可见，含实时进度）
   */
  fastify.get(
    "/:workspaceId/batches",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Querystring: { status?: BatchStatus; factoryId?: string };
      }>,
      _reply: FastifyReply
    ) => {
      return svc.list(req.params.workspaceId, req.query);
    }
  );

  /**
   * GET /workspaces/:workspaceId/batches/:batchId
   * 获取批次详情（含实时设备配置进度）
   */
  fastify.get(
    "/:workspaceId/batches/:batchId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{ Params: { workspaceId: string; batchId: string } }>,
      reply: FastifyReply
    ) => {
      const batch = await svc.getById(req.params.batchId, req.params.workspaceId);
      if (!batch) return reply.code(404).send({ error: "Batch not found" });
      return batch;
    }
  );

  /**
   * POST /workspaces/:workspaceId/batches/:batchId/revoke
   * 撤销批次（仅 Product Manager）
   *
   * 撤销后：
   * - Factory Service 停止接受新配置请求
   * - EdgeHSM 销毁所有关联密钥（Section 6.6）
   */
  fastify.post(
    "/:workspaceId/batches/:batchId/revoke",
    { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; batchId: string };
        Body: { reason: string };
      }>,
      _reply: FastifyReply
    ) => {
      return svc.revoke(req.params.batchId, req.user.id, req.body.reason);
    }
  );

  /**
   * GET /workspaces/:workspaceId/batches/:batchId/records
   * 获取批次的设备生产记录（审计用途）
   */
  fastify.get(
    "/:workspaceId/batches/:batchId/records",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; batchId: string };
        Querystring: { outcome?: "success" | "failed"; page?: number; limit?: number };
      }>,
      _reply: FastifyReply
    ) => {
      return svc.getDeviceRecords(req.params.batchId, req.query);
    }
  );
}
