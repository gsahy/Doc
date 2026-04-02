/**
 * Factory Service — 生产批次管理
 * 对应白皮书 Section 4.5, 6.2
 *
 * 职责：
 * - 接收并验证 Vault 生成的批次授权包
 * - 管理 Programming Station 分配
 * - 生产记录管理
 *
 * 安全要点：
 * - Factory Service 永远不接触明文产品密钥
 * - 所有密钥操作在 EdgeHSM 硬件边界内完成
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import { BatchStatus, type ProductionBatch } from "../../common/models";
import { verifyVaultSignature } from "../security/signature-verifier";
import { EdgeHsmClient } from "../security/edge-hsm-client";
import { AntiReplayChecker } from "../security/anti-replay";
import { BatchRepository } from "../repositories/batch.repository";
import { AuditLogger } from "../../common/middleware/audit-logger";

export async function batchRoutes(fastify: FastifyInstance) {
  const batchRepo = new BatchRepository(fastify.db);
  const auditLog = new AuditLogger(fastify);
  const antiReplay = new AntiReplayChecker(fastify.redis);
  const edgeHsm = new EdgeHsmClient(process.env.EDGE_HSM_SOCKET!);

  /**
   * POST /batches/import
   * 接收并导入批次授权包
   *
   * 安全流程 (对应白皮书 Section 6.2):
   * 1. 验证 Vault 数字签名
   * 2. 检查明文头有效期（无需解密）
   * 3. 反重放检查（防止重复导入）
   * 4. 外层解密（Factory Identity Key）
   * 5. 固件/配置 → Protected Sandbox (Path A)
   * 6. 内层加密密钥包 → EdgeHSM 解密激活 (Path B)
   */
  fastify.post(
    "/batches/import",
    async (
      request: FastifyRequest<{ Body: { package: Record<string, unknown>; deliveryMode: "online" | "manual" } }>,
      reply: FastifyReply
    ) => {
      const { package: authPackage, deliveryMode } = request.body;
      const header = authPackage.header as Record<string, string>;

      fastify.log.info({ batchId: header.batch_id }, "Importing batch authorization package");

      // Step 1: 验证 Vault 签名（无论在线还是手动导入，验证逻辑相同）
      const isValid = await verifyVaultSignature(authPackage);
      if (!isValid) {
        await auditLog.record({
          action: "BATCH_IMPORT_FAILED",
          reason: "invalid_vault_signature",
          batchId: header.batch_id,
        });
        return reply.code(400).send({ error: "Invalid Vault signature" });
      }

      // Step 2: 检查明文头有效期
      const validUntil = new Date(header.valid_until);
      if (validUntil < new Date()) {
        return reply.code(400).send({ error: "Batch authorization package has expired" });
      }

      // Step 3: 反重放检查
      const isReplayed = await antiReplay.check(header.batch_id, header.issued_at);
      if (isReplayed) {
        await auditLog.record({
          action: "BATCH_IMPORT_REJECTED",
          reason: "replay_detected",
          batchId: header.batch_id,
        });
        return reply.code(409).send({ error: "Replay detected: package already imported" });
      }

      // Step 4: 外层解密（工厂 Identity Key）
      const outerPayload = await decryptOuterLayer(authPackage);

      // Step 5 (Path A): 固件 & 配置 → Protected Sandbox
      await batchRepo.storeFirmwareAndConfig({
        batchId: header.batch_id,
        firmwareUrl: outerPayload.firmware_url,
        firmwareChecksum: outerPayload.firmware_checksum,
        deviceConfigs: outerPayload.device_configs,
        programmingStationPackageUrl: outerPayload.programming_station_package_url,
      });

      // Step 6 (Path B): 内层加密密钥包 → EdgeHSM（Factory Service 不知道解密内容）
      await edgeHsm.importEncryptedKeys({
        batchId: header.batch_id,
        innerEncryptedKeys: outerPayload.inner_encrypted_keys,
        // EdgeHSM 独立验证 issuance_timestamp，防重放（独立于 Factory Service 检查）
      });

      // 记录导入成功
      await antiReplay.markProcessed(header.batch_id, header.issued_at);
      await batchRepo.updateStatus(header.batch_id, BatchStatus.ACTIVE);
      await auditLog.record({
        action: "BATCH_IMPORTED",
        batchId: header.batch_id,
        factoryId: header.target_factory_id,
        deliveryMode,
      });

      return reply.code(201).send({
        batchId: header.batch_id,
        status: BatchStatus.ACTIVE,
        authorizedQuantity: outerPayload.device_configs.authorized_quantity,
      });
    }
  );

  /**
   * POST /batches/:batchId/allocate
   * 将批次分配给 Programming Station
   */
  fastify.post(
    "/batches/:batchId/allocate",
    async (
      request: FastifyRequest<{
        Params: { batchId: string };
        Body: { programmingStationId: string };
      }>,
      reply: FastifyReply
    ) => {
      const { batchId } = request.params;
      const { programmingStationId } = request.body;

      const batch = await batchRepo.findById(batchId);
      if (!batch) return reply.code(404).send({ error: "Batch not found" });
      if (batch.status !== BatchStatus.ACTIVE) {
        return reply.code(400).send({ error: `Batch is not active (status: ${batch.status})` });
      }

      await batchRepo.allocateToProgrammingStation(batchId, programmingStationId);
      await auditLog.record({
        action: "BATCH_ALLOCATED",
        batchId,
        programmingStationId,
      });

      return { batchId, programmingStationId, status: "allocated" };
    }
  );

  /**
   * DELETE /batches/:batchId
   * 终止批次 — 触发 EdgeHSM 密钥销毁
   * 对应白皮书 Section 6.6: Key Lifecycle Termination
   */
  fastify.delete(
    "/batches/:batchId",
    async (
      request: FastifyRequest<{ Params: { batchId: string } }>,
      reply: FastifyReply
    ) => {
      const { batchId } = request.params;

      // 通知 EdgeHSM 销毁所有关联密钥
      await edgeHsm.destroyBatchKeys({
        batchId,
        trigger: "factory_manager_deletion",
        // EdgeHSM 将安全擦除：产品密钥 + 访问凭证 + 使用策略
        // 但保留 issuance_timestamp（用于后续防重放）
      });

      await batchRepo.updateStatus(batchId, BatchStatus.REVOKED);
      await auditLog.record({
        action: "BATCH_TERMINATED",
        batchId,
        trigger: "factory_manager_deletion",
        keyDestructionConfirmed: true,
      });

      return { batchId, status: "terminated", keysDestroyed: true };
    }
  );
}

// ─── 辅助函数 ───────────────────────────────────

async function decryptOuterLayer(authPackage: Record<string, unknown>) {
  // TODO: 使用工厂 Identity 私钥执行 ECDH 解密
  // 生产实现: 私钥存储在 TEE 或受保护的存储中
  throw new Error("Not implemented — requires factory identity private key");
}
