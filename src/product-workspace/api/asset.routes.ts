/**
 * Digital Asset API Routes
 * 对应白皮书 Section 4.3.1
 *
 * 资产类型：
 * - firmware       固件镜像（Resource Manager 上传）
 * - crypto         密码学材料引用（Key Manager 授权，Resource Manager 引用）
 * - device-config  设备配置（安全启动、安全调试、芯片设置）
 * - ps-package     Programming Station 软件包
 *
 * 注意：密码学资产只存储 Vault 密钥 ID 引用，
 *       真实密钥材料始终在 Vault HSM 内，永不导出。
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { AssetService } from "../services/asset.service";
import { requireWorkspaceRole } from "../../common/auth/role-guard";
import { WorkspaceRole } from "../../common/models";

export async function assetRoutes(fastify: FastifyInstance) {
  const svc = new AssetService(fastify.db, fastify.storage, fastify.audit);

  // ── 固件 ──────────────────────────────────────

  /**
   * POST /workspaces/:workspaceId/assets/firmware
   * 上传固件镜像（Resource Manager）
   */
  fastify.post(
    "/:workspaceId/assets/firmware",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (req: FastifyRequest<{ Params: { workspaceId: string } }>, reply: FastifyReply) => {
      const data = await req.file();
      if (!data) return reply.code(400).send({ error: "No file provided" });

      const asset = await svc.uploadFirmware({
        workspaceId: req.params.workspaceId,
        file: data,
        uploadedBy: req.user.id,
      });

      return reply.code(201).send(asset);
    }
  );

  /**
   * GET /workspaces/:workspaceId/assets/firmware
   * 列出固件资产
   */
  fastify.get(
    "/:workspaceId/assets/firmware",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (req: FastifyRequest<{ Params: { workspaceId: string } }>, _reply: FastifyReply) => {
      return svc.listFirmware(req.params.workspaceId);
    }
  );

  // ── 密码学材料引用 ──────────────────────────────

  /**
   * POST /workspaces/:workspaceId/assets/crypto
   * 添加密码学资产引用
   *
   * 前置条件：Key Manager 已在 Vault 中授予该密钥对 Product Manager 的使用权
   * Resource Manager 只能引用已被授权的密钥（无法直接创建密钥）
   */
  fastify.post(
    "/:workspaceId/assets/crypto",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: {
          keyId: string;       // Vault HSM 内的密钥 ID
          keyType: "asymmetric" | "symmetric";
          purpose: "device-identity" | "ota" | "content-protection" | "secure-debug";
          label?: string;
        };
      }>,
      reply: FastifyReply
    ) => {
      // 验证该密钥确实已被 Key Manager 授权给该 workspace
      const isGranted = await fastify.vault.verifyKeyGrant(req.body.keyId, req.params.workspaceId);
      if (!isGranted) {
        return reply.code(403).send({
          error: "Key usage not granted for this workspace. Key Manager authorization required.",
        });
      }

      const asset = await svc.addCryptoAsset({
        workspaceId: req.params.workspaceId,
        ...req.body,
        grantedByKeyManagerId: req.user.id,
      });

      return reply.code(201).send(asset);
    }
  );

  // ── 设备配置 ──────────────────────────────────

  /**
   * POST /workspaces/:workspaceId/assets/configs
   * 创建设备配置（安全启动策略、芯片设置等）
   */
  fastify.post(
    "/:workspaceId/assets/configs",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string };
        Body: {
          name: string;
          chipFamily: string;
          secureBootEnabled: boolean;
          secureDebugConfig: Record<string, unknown>;
          customFields?: Record<string, unknown>;
        };
      }>,
      reply: FastifyReply
    ) => {
      const config = await svc.createDeviceConfig({
        workspaceId: req.params.workspaceId,
        ...req.body,
        createdBy: req.user.id,
      });
      return reply.code(201).send(config);
    }
  );

  /**
   * GET /workspaces/:workspaceId/assets/configs
   * 列出设备配置
   */
  fastify.get(
    "/:workspaceId/assets/configs",
    { preHandler: requireWorkspaceRole(WorkspaceRole.NORMAL_MEMBER) },
    async (req: FastifyRequest<{ Params: { workspaceId: string } }>, _reply: FastifyReply) => {
      return svc.listConfigs(req.params.workspaceId);
    }
  );

  /**
   * PATCH /workspaces/:workspaceId/assets/configs/:configId
   * 更新设备配置（会创建新版本记录）
   */
  fastify.patch(
    "/:workspaceId/assets/configs/:configId",
    { preHandler: requireWorkspaceRole(WorkspaceRole.RESOURCE_MANAGER) },
    async (
      req: FastifyRequest<{
        Params: { workspaceId: string; configId: string };
        Body: Partial<{
          secureBootEnabled: boolean;
          secureDebugConfig: Record<string, unknown>;
          customFields: Record<string, unknown>;
        }>;
      }>,
      _reply: FastifyReply
    ) => {
      return svc.updateDeviceConfig(req.params.configId, req.body, req.user.id);
    }
  );
}
