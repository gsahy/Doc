/**
 * Factory Service — 工厂管理 & Programming Station API
 * 对应白皮书 Section 4.5, 6.1 (Factory Deployment and Activation)
 *
 * 职责：
 * - 工厂注册与激活（含 EdgeHSM 身份证书颁发）
 * - Programming Station 注册、配置、软件包分发
 * - 工厂侧 Web Portal 数据接口
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";

export async function factoryApiRoutes(fastify: FastifyInstance) {

  // ── 工厂激活 ────────────────────────────────────

  /**
   * POST /api/v1/factories/activate
   * 激活工厂：Vault 验证 EdgeHSM 身份证书，颁发工厂 Identity 证书
   *
   * 对应白皮书 Section 6.1:
   * "OBIS Vault verifies the EdgeHSM's identity certificate and cryptographic credentials.
   *  Upon successful verification, OBIS Vault issues a factory identity certificate."
   */
  fastify.post(
    "/factories/activate",
    async (
      req: FastifyRequest<{
        Body: {
          factoryId: string;
          edgeHsmSerialNumber: string;
          /** EdgeHSM 在 pre-personalization 时颁发的身份证书 */
          edgeHsmIdentityCertPem: string;
          /** EdgeHSM 对激活挑战的签名（证明硬件私钥存在） */
          activationChallengeSignature: string;
        };
      }>,
      reply: FastifyReply
    ) => {
      const { factoryId, edgeHsmSerialNumber, edgeHsmIdentityCertPem, activationChallengeSignature } =
        req.body;

      // 1. 向 OBIS Vault 发起工厂激活请求
      const activation = await fastify.obisCloud.activateFactory({
        factoryId,
        edgeHsmSerialNumber,
        edgeHsmIdentityCertPem,
        activationChallengeSignature,
      });

      if (!activation.success) {
        return reply.code(403).send({ error: activation.error });
      }

      // 2. 将工厂 Identity 证书存入本地（用于后续 Batch 包解密）
      await fastify.db.factoryIdentity.upsert({
        where: { factoryId },
        create: {
          factoryId,
          identityCertPem: activation.factoryIdentityCertPem,
          activatedAt: new Date(),
        },
        update: {
          identityCertPem: activation.factoryIdentityCertPem,
          activatedAt: new Date(),
        },
      });

      // 3. 初始化 EdgeHSM anti-replay 计数器
      await fastify.edgeHsm.initializeAntiReplayCounter(edgeHsmSerialNumber);

      await fastify.audit.record("FACTORY_ACTIVATED", {
        factoryId,
        edgeHsmSerialNumber,
        activatedAt: new Date().toISOString(),
      });

      return {
        status: "activated",
        factoryId,
        factoryIdentityCertThumbprint: activation.thumbprint,
        message: "Factory is now eligible to receive Production Batches",
      };
    }
  );

  /**
   * GET /api/v1/factories/status
   * 工厂状态概览（Web Portal 首页数据）
   */
  fastify.get("/factories/status", async (_req, _reply) => {
    const [activeBatches, totalDevicesProvisioned, edgeHsmStatus] = await Promise.all([
      fastify.db.productionBatch.count({ where: { status: "active" } }),
      fastify.db.deviceProductionRecord.count({ where: { outcome: "success" } }),
      fastify.edgeHsm.getStatus(),
    ]);

    return {
      activeBatches,
      totalDevicesProvisioned,
      edgeHsm: edgeHsmStatus,
      uptime: process.uptime(),
      timestamp: new Date().toISOString(),
    };
  });

  // ── Programming Station 管理 ─────────────────────

  /**
   * POST /api/v1/programming-stations
   * 注册新的 Programming Station
   *
   * 对应白皮书 Section 4.5:
   * "Factory managers register, configure, and allocate batches to Programming Stations"
   */
  fastify.post(
    "/programming-stations",
    async (
      req: FastifyRequest<{
        Body: {
          name: string;
          description?: string;
          /** USB 端口数量（决定并发配置通道数） */
          channelCount: number;
          chipFamilies: string[];  // 支持的芯片型号
        };
      }>,
      reply: FastifyReply
    ) => {
      const station = await fastify.db.programmingStation.create({
        data: {
          ...req.body,
          status: "idle",
          registeredAt: new Date(),
          lastSeenAt: new Date(),
        },
      });

      await fastify.audit.record("PROGRAMMING_STATION_REGISTERED", {
        stationId: station.id,
        name: req.body.name,
        channelCount: req.body.channelCount,
      });

      return reply.code(201).send(station);
    }
  );

  /**
   * GET /api/v1/programming-stations
   * 列出所有 Programming Stations 及其状态
   */
  fastify.get("/programming-stations", async (_req, _reply) => {
    return fastify.db.programmingStation.findMany({
      include: {
        currentBatch: {
          select: { id: true, authorizedQuantity: true, provisionedCount: true },
        },
      },
      orderBy: { name: "asc" },
    });
  });

  /**
   * POST /api/v1/programming-stations/:stationId/allocate-batch
   * 将 Production Batch 分配给 Programming Station
   * Programming Station Software 将自动下载对应的 PS 软件包
   */
  fastify.post(
    "/programming-stations/:stationId/allocate-batch",
    async (
      req: FastifyRequest<{
        Params: { stationId: string };
        Body: { batchId: string };
      }>,
      reply: FastifyReply
    ) => {
      const { stationId } = req.params;
      const { batchId } = req.body;

      // 验证批次存在且处于 active 状态
      const batch = await fastify.db.productionBatch.findUnique({ where: { id: batchId } });
      if (!batch || batch.status !== "active") {
        return reply.code(400).send({ error: "Batch not available for allocation" });
      }

      await fastify.db.programmingStation.update({
        where: { id: stationId },
        data: { currentBatchId: batchId, status: "allocated" },
      });

      await fastify.audit.record("BATCH_ALLOCATED_TO_STATION", {
        batchId,
        stationId,
      });

      return { stationId, batchId, status: "allocated" };
    }
  );

  /**
   * GET /api/v1/programming-stations/:stationId/package
   * Programming Station Software 调用此接口下载生产软件包
   * （固件 + 配置，密钥在 EdgeHSM 内，不通过此接口下发）
   */
  fastify.get(
    "/programming-stations/:stationId/package",
    async (
      req: FastifyRequest<{ Params: { stationId: string } }>,
      reply: FastifyReply
    ) => {
      const station = await fastify.db.programmingStation.findUnique({
        where: { id: req.params.stationId },
        include: { currentBatch: true },
      });

      if (!station?.currentBatchId) {
        return reply.code(404).send({ error: "No batch allocated to this station" });
      }

      // 从 Protected Sandbox 获取软件包下载 URL（已签名，时效限制）
      const packageUrl = await fastify.protectedSandbox.getSignedPackageUrl(
        station.currentBatchId,
        { expiresInSeconds: 300 }
      );

      return {
        batchId: station.currentBatchId,
        packageUrl,
        firmwareChecksum: station.currentBatch?.firmwareChecksum,
        expiresAt: new Date(Date.now() + 300_000).toISOString(),
      };
    }
  );

  /**
   * POST /api/v1/programming-stations/:stationId/heartbeat
   * Programming Station 定期心跳，上报状态（在线/生产中/空闲）
   */
  fastify.post(
    "/programming-stations/:stationId/heartbeat",
    async (
      req: FastifyRequest<{
        Params: { stationId: string };
        Body: {
          status: "idle" | "provisioning" | "error";
          channelStatuses: Array<{ channelId: number; status: string; deviceId?: string }>;
          provisionedSinceLastHeartbeat: number;
        };
      }>,
      _reply: FastifyReply
    ) => {
      const { stationId } = req.params;
      await fastify.db.programmingStation.update({
        where: { id: stationId },
        data: {
          status: req.body.status,
          lastSeenAt: new Date(),
          channelStatuses: req.body.channelStatuses,
        },
      });

      // 推送实时状态给 Web Portal（通过 Redis Pub/Sub）
      await fastify.redis.publish(
        `station:${stationId}:status`,
        JSON.stringify({ ...req.body, timestamp: new Date().toISOString() })
      );

      return { received: true };
    }
  );
}
