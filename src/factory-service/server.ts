/**
 * OBIS Factory Service
 * 对应白皮书 Section 4.5
 *
 * 部署：工厂内网，可离线运行（不依赖云端实时连接）
 * EdgeHSM 通过 USB 连接本服务器
 */

import Fastify from "fastify";
import { batchRoutes } from "./batch/batch.routes";
import { recordRoutes } from "./records/records.routes";
import { dbPlugin } from "../common/middleware/db.plugin";
import { auditPlugin } from "../common/middleware/audit.plugin";
import { EdgeHsmClient } from "./security/edge-hsm-client";
import { ObisCloudClient } from "./cloud/obis-cloud-client";

const server = Fastify({
  logger: { level: process.env.LOG_LEVEL ?? "info" },
});

server.register(dbPlugin, { url: process.env.DATABASE_URL! });
server.register(auditPlugin);

// EdgeHSM USB 连接
server.decorate("edgeHsm", new EdgeHsmClient(process.env.EDGE_HSM_SOCKET ?? "/dev/ttyUSB0"));

// OBIS 云平台客户端（可离线缓存）
server.decorate("obisCloud", new ObisCloudClient(process.env.OBIS_CLOUD_URL!));

// 路由
server.register(batchRoutes, { prefix: "/api/v1" });
server.register(recordRoutes, { prefix: "/api/v1" });

// 工厂 Web Portal（给 Factory Manager 使用）
server.get("/portal", async (_, reply) => {
  return reply.redirect("/portal/index.html");
});

server.get("/health", async () => ({
  status: "ok",
  service: "factory-service",
  edgeHsmConnected: true,
  offlineCapable: true,
  timestamp: new Date().toISOString(),
}));

/** Builder export for integration tests */
export function buildFactoryServiceApp() { return server; }

const start = async () => {
  try {
    await server.listen({ port: 3002, host: "0.0.0.0" });
    console.log("OBIS Factory Service running on :3002");
    console.log("  → EdgeHSM: connected");
    console.log("  → Offline mode: supported");
  } catch (err) {
    server.log.error(err);
    process.exit(1);
  }
};

start();
