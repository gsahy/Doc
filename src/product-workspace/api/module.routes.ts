/**
 * Module API Routes
 * Chip → Module 化改造（PDR-MOD-001/004）
 *
 * 端点设计：
 *   POST   /workspaces/:workspaceId/modules          创建 Module
 *   GET    /workspaces/:workspaceId/modules          列出所有 Module（含统计）
 *   PATCH  /workspaces/:workspaceId/modules/:id      更新 Module（芯片绑定变更产生 audit）
 *   DELETE /workspaces/:workspaceId/modules/:id      删除 Module（需无关联 Version/Asset）
 *   GET    /workspaces/:workspaceId/modules/:id/scripts/active-conflict
 *          多脚本冲突检测（S5 Warning Banner，BR-S5-02）
 */

import type { FastifyInstance } from "fastify";
import { ModuleService } from "../services/module.service";
import { requireWorkspaceRole } from "../../common/auth/role-guard";
import { WorkspaceRole } from "../../common/models";
import type { CreateModuleDto, UpdateModuleDto } from "../models/dto";

export async function moduleRoutes(fastify: FastifyInstance) {
  const svc = new ModuleService(fastify.db, fastify.audit);

  /**
   * POST /workspaces/:workspaceId/modules
   * 创建 Module（Resource Manager 或 Product Manager）
   */
  fastify.post<{ Params: { workspaceId: string }; Body: CreateModuleDto }>(
    "/:workspaceId/modules",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (req, reply) => {
      const { workspaceId } = req.params;
      const { name, description, chipVendor, chipSeries, chipPart, colorToken } = req.body;

      const module = await svc.create({
        workspaceId,
        name,
        description,
        chipVendor,
        chipSeries,
        chipPart,
        colorToken,
        createdBy: req.user.id,
      });

      return reply.code(201).send(module);
    }
  );

  /**
   * GET /workspaces/:workspaceId/modules
   * 列出所有 Module（按 sortOrder 升序，BR-S1-04）
   * 含 activeVersionCount / activeBatchCount 聚合统计（Overview Tab 卡片用）
   */
  fastify.get<{ Params: { workspaceId: string } }>(
    "/:workspaceId/modules",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (req, reply) => {
      const modules = await svc.list(req.params.workspaceId);
      return reply.send({ modules });
    }
  );

  /**
   * PATCH /workspaces/:workspaceId/modules/:moduleId
   * 更新 Module（芯片绑定变更产生 audit log，缓解 R3 风险）
   */
  fastify.patch<{ Params: { workspaceId: string; moduleId: string }; Body: UpdateModuleDto }>(
    "/:workspaceId/modules/:moduleId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (req, reply) => {
      const { workspaceId, moduleId } = req.params;
      const updated = await svc.update({
        moduleId,
        workspaceId,
        ...req.body,
        updatedBy: req.user.id,
      });
      return reply.send(updated);
    }
  );

  /**
   * DELETE /workspaces/:workspaceId/modules/:moduleId
   * 删除 Module（仅当无关联 Version、Asset 时允许）
   */
  fastify.delete<{ Params: { workspaceId: string; moduleId: string } }>(
    "/:workspaceId/modules/:moduleId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (req, reply) => {
      const { workspaceId, moduleId } = req.params;

      const versionCount = await fastify.db.productVersion.count({
        where: { workspaceId, moduleId },
      });
      if (versionCount > 0) {
        return reply.code(409).send({
          error: `Cannot delete Module: ${versionCount} version(s) are associated with this Module. Delete or migrate versions first.`,
        });
      }

      await fastify.db.module.delete({ where: { id: moduleId } });
      await fastify.audit.record("MODULE_DELETED", {
        moduleId,
        workspaceId,
        actorId: req.user.id,
      });

      return reply.code(204).send();
    }
  );

  /**
   * GET /workspaces/:workspaceId/modules/:moduleId/scripts/active-conflict
   * 多脚本冲突检测（Story S5 Warning Banner，BR-S5-02）
   */
  fastify.get<{ Params: { workspaceId: string; moduleId: string } }>(
    "/:workspaceId/modules/:moduleId/scripts/active-conflict",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (req, reply) => {
      const { workspaceId, moduleId } = req.params;
      const result = await svc.checkScriptConflict(workspaceId, moduleId);
      return reply.send(result);
    }
  );
}
