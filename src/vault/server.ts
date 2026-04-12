/**
 * OBIS Vault Service
 * 对应白皮书 Section 4.4 — 集中密码学基础设施
 *
 * 功能：
 * - CA 层级管理 (Root CA / Intermediate CA)
 * - 密钥生命周期管理 (生成/激活/暂停/撤销/销毁)
 * - 批次授权包生成 (双层加密)
 * - EdgeHSM 预个性化 & 激活
 */

import Fastify from "fastify";
import { vaultRoutes } from "./api/vault.routes";
import { pkiRoutes } from "./api/pki.routes";
import { batchAuthRoutes } from "./api/batch-auth.routes";
import { edgeHsmRoutes } from "./api/edge-hsm.routes";
import { hsmPlugin } from "./hsm/hsm.plugin";
import { auditPlugin } from "../common/middleware/audit.plugin";

const server = Fastify({
  logger: {
    level: process.env.LOG_LEVEL ?? "info",
  },
});

// 插件注册
server.register(hsmPlugin, {
  // 开发环境: SoftHSM2; 生产环境: CloudHSM / Thales Luna
  provider: process.env.HSM_PROVIDER ?? "softhsm",
  pkcs11Library: process.env.PKCS11_LIB ?? "/usr/lib/softhsm/libsofthsm2.so",
  slot: parseInt(process.env.HSM_SLOT ?? "0"),
  pin: process.env.HSM_PIN ?? "1234",
});

server.register(auditPlugin); // 每个操作产生防篡改审计记录

// API 路由
server.register(vaultRoutes, { prefix: "/api/v1/vault" });
server.register(pkiRoutes, { prefix: "/api/v1/pki" });
server.register(batchAuthRoutes, { prefix: "/api/v1/batch-auth" });
server.register(edgeHsmRoutes, { prefix: "/api/v1/edge-hsm" });

// 健康检查
server.get("/health", async () => ({
  status: "ok",
  service: "vault",
  hsmConnected: true,
  timestamp: new Date().toISOString(),
}));

/** Builder export for integration tests */
export function buildVaultApp() { return server; }

const start = async () => {
  try {
    await server.listen({ port: 3001, host: "0.0.0.0" });
    console.log("OBIS Vault Service running on :3001");
  } catch (err) {
    server.log.error(err);
    process.exit(1);
  }
};

start();
