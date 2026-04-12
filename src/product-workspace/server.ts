/**
 * OBIS Product Workspace Service
 * 对应白皮书 Section 4.3
 *
 * 职责：
 * - 产品工作空间 CRUD
 * - 数字资产管理（固件 / 密码学材料 / 设备配置）
 * - Product Version 创建与审批
 * - Production Batch 授权发起
 * - 多方协作角色管理
 */

import Fastify from "fastify";
import fastifyJwt from "@fastify/jwt";
import fastifyMultipart from "@fastify/multipart";
import { workspaceRoutes } from "./api/workspace.routes";
import { moduleRoutes } from "./api/module.routes";   // Chip → Module 化（PDR-MOD-001/004）
import { assetRoutes } from "./api/asset.routes";
import { versionRoutes } from "./api/version.routes";
import { batchRoutes } from "./api/batch.routes";
import { memberRoutes } from "./api/member.routes";
import { dbPlugin } from "../common/middleware/db.plugin";
import { authPlugin } from "../common/auth/auth.plugin";
import { auditPlugin } from "../common/middleware/audit.plugin";

const server = Fastify({
  logger: { level: process.env.LOG_LEVEL ?? "info" },
});

// ── 插件 ──────────────────────────────────────
server.register(dbPlugin, { url: process.env.DATABASE_URL! });
server.register(authPlugin, {
  keycloakUrl: process.env.KEYCLOAK_URL!,
  realm: process.env.KEYCLOAK_REALM ?? "obis",
});
server.register(fastifyMultipart, { limits: { fileSize: 500 * 1024 * 1024 } }); // 500MB 固件上限
server.register(auditPlugin);

// ── 路由 ──────────────────────────────────────
server.register(workspaceRoutes, { prefix: "/api/v1/workspaces" });
server.register(moduleRoutes,    { prefix: "/api/v1/workspaces" }); // Module CRUD + 脚本冲突检测
server.register(assetRoutes,     { prefix: "/api/v1/workspaces" });
server.register(versionRoutes,   { prefix: "/api/v1/workspaces" });
server.register(batchRoutes,     { prefix: "/api/v1/workspaces" });
server.register(memberRoutes,    { prefix: "/api/v1/workspaces" });

server.get("/health", async () => ({
  status: "ok",
  service: "product-workspace",
  timestamp: new Date().toISOString(),
}));

/** Builder export for integration tests */
export function buildProductWorkspaceApp() { return server; }

const start = async () => {
  try {
    await server.listen({ port: 3000, host: "0.0.0.0" });
    console.log("OBIS Product Workspace Service running on :3000");
  } catch (err) {
    server.log.error(err);
    process.exit(1);
  }
};

start();
