/**
 * Factory Service — 设备生产记录管理
 * 对应白皮书 Section 3 (Step 6–7)
 *
 * 功能：
 * - 接收 Programming Station 提交的设备生产记录
 * - 聚合并提交至 OBIS 云平台
 * - 为设备管理平台准备 Trust Artifact（Step 7）
 * - 与 MES/ERP 集成（Section 7.2）
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import type { DeviceProductionRecord } from "../../common/models";

export async function recordRoutes(fastify: FastifyInstance) {

  /**
   * POST /records
   * Programming Station 提交单台设备生产记录
   */
  fastify.post(
    "/records",
    async (
      req: FastifyRequest<{ Body: DeviceProductionRecord }>,
      reply: FastifyReply
    ) => {
      const record = req.body;

      // 验证批次仍处于活跃状态
      const batch = await fastify.db.productionBatch.findUnique({
        where: { id: record.batchId },
      });

      if (!batch) return reply.code(404).send({ error: "Batch not found" });
      if (batch.status !== "active") {
        return reply.code(409).send({ error: `Batch is not active: ${batch.status}` });
      }

      // 检查是否已超出授权数量
      const currentCount = await fastify.db.deviceProductionRecord.count({
        where: { batchId: record.batchId, outcome: "success" },
      });

      if (record.outcome === "success" && currentCount >= batch.authorizedQuantity) {
        fastify.log.warn({ batchId: batch.id }, "Batch quantity limit reached, triggering key destruction");
        // 触发 EdgeHSM 密钥销毁（Section 6.6: Batch Completion）
        await fastify.edgeHsm.destroyBatchKeys({
          batchId: batch.id,
          trigger: "quantity_exhausted",
        });
        await fastify.db.productionBatch.update({
          where: { id: batch.id },
          data: { status: "completed" },
        });
        return reply.code(409).send({ error: "Batch quantity limit reached" });
      }

      // 保存记录
      const saved = await fastify.db.deviceProductionRecord.create({ data: record });

      // 更新已配置数量
      if (record.outcome === "success") {
        await fastify.db.productionBatch.update({
          where: { id: record.batchId },
          data: { provisionedCount: { increment: 1 } },
        });
      }

      // 异步提交到 OBIS 云平台
      fastify.obisCloud.submitDeviceRecord(saved).catch((err) => {
        fastify.log.error({ err, recordId: saved.id }, "Failed to submit record to cloud");
      });

      return reply.code(201).send({ id: saved.id, status: "recorded" });
    }
  );

  /**
   * GET /records/batch/:batchId
   * 获取批次的所有设备记录（含汇总统计）
   */
  fastify.get(
    "/records/batch/:batchId",
    async (
      req: FastifyRequest<{
        Params: { batchId: string };
        Querystring: { outcome?: string; page?: number };
      }>,
      reply: FastifyReply
    ) => {
      const { batchId } = req.params;
      const page = req.query.page ?? 1;
      const limit = 100;

      const [records, total, successCount, failCount] = await Promise.all([
        fastify.db.deviceProductionRecord.findMany({
          where: { batchId, ...(req.query.outcome && { outcome: req.query.outcome }) },
          skip: (page - 1) * limit,
          take: limit,
          orderBy: { timestamps: { provisioningCompleted: "desc" } },
        }),
        fastify.db.deviceProductionRecord.count({ where: { batchId } }),
        fastify.db.deviceProductionRecord.count({ where: { batchId, outcome: "success" } }),
        fastify.db.deviceProductionRecord.count({ where: { batchId, outcome: "failed" } }),
      ]);

      return {
        batchId,
        summary: { total, success: successCount, failed: failCount },
        records,
        pagination: { page, limit, totalPages: Math.ceil(total / limit) },
      };
    }
  );

  /**
   * GET /records/batch/:batchId/trust-artifacts
   * 准备 Trust Artifact 包（用于 Step 7：交接给设备管理平台）
   *
   * 对应白皮书 Section 3 Step 7:
   * "device identity certificates, trust anchors, per-device production records"
   */
  fastify.get(
    "/records/batch/:batchId/trust-artifacts",
    async (
      req: FastifyRequest<{ Params: { batchId: string } }>,
      reply: FastifyReply
    ) => {
      const { batchId } = req.params;

      const records = await fastify.db.deviceProductionRecord.findMany({
        where: { batchId, outcome: "success" },
      });

      const batch = await fastify.db.productionBatch.findUnique({
        where: { id: batchId },
        include: { productVersion: { include: { cryptoAssets: true } } },
      });

      if (!batch) return reply.code(404).send({ error: "Batch not found" });

      // 构建 Trust Artifact 包
      const trustArtifacts = {
        batchId,
        productVersionId: batch.productVersionId,
        generatedAt: new Date().toISOString(),

        // 每台设备的身份信息（不含私钥）
        deviceIdentities: records.map((r: any) => ({
          deviceSerialNumber: r.deviceSerialNumber,
          chipId: r.chipId,
          certificateThumbprint: r.deviceCertificateThumbprint,
          firmwareVersion: r.firmwareVersion,
          provisionedAt: r.timestamps?.provisioningCompleted,
          factoryId: r.factory?.id,
        })),

        // 信任锚点（CA 链）
        trustAnchors: batch.productVersion?.cryptoAssets
          ?.filter((a: any) => a.purpose === "device-identity")
          ?.map((a: any) => a.keyId) ?? [],

        // 元数据
        metadata: {
          totalDevices: records.length,
          productionOrderRef: batch.productionOrderRef,
          factoryId: batch.factoryId,
        },
      };

      return trustArtifacts;
    }
  );

  /**
   * POST /records/batch/:batchId/handoff
   * 将 Trust Artifact 推送给设备管理平台（Section 7.3）
   */
  fastify.post(
    "/records/batch/:batchId/handoff",
    async (
      req: FastifyRequest<{
        Params: { batchId: string };
        Body: { targetPlatformUrl: string; apiKey?: string };
      }>,
      reply: FastifyReply
    ) => {
      // TODO: 实现推送逻辑（AWS IoT / Azure IoT Hub / 自建平台）
      return { status: "handoff_initiated", batchId: req.params.batchId };
    }
  );
}
