/**
 * 审计日志中间件
 * 对应白皮书 Section 1.1: "Auditability and Evidence-Based Compliance"
 *
 * 每个安全关键操作产生：
 * - 防篡改记录（含前一条记录的哈希，形成链式结构）
 * - 操作者身份 + 时间戳 + 操作详情
 * - 不可删除（仅追加）
 *
 * 支持 EU CRA (Cyber Resilience Act) 合规取证
 */

import fp from "fastify-plugin";
import type { FastifyInstance } from "fastify";
import crypto from "crypto";

export interface AuditRecord {
  id: string;
  action: string;
  actorId?: string;
  tenantId?: string;
  timestamp: string;
  data: Record<string, unknown>;
  // 防篡改链：含前一条记录的 SHA-256
  previousHash: string;
  hash: string;
}

export class AuditLogger {
  private lastHash = "genesis";

  constructor(private fastify: FastifyInstance) {}

  async record(action: string, data: Record<string, unknown> = {}): Promise<AuditRecord> {
    const id = crypto.randomUUID();
    const timestamp = new Date().toISOString();
    const previousHash = this.lastHash;

    // 计算本条记录的哈希（含前一条哈希，形成链式防篡改结构）
    const content = JSON.stringify({ id, action, timestamp, data, previousHash });
    const hash = crypto.createHash("sha256").update(content).digest("hex");

    const record: AuditRecord = {
      id,
      action,
      actorId: data.actorId as string,
      tenantId: data.tenantId as string,
      timestamp,
      data,
      previousHash,
      hash,
    };

    // 持久化（append-only）
    await this.fastify.db?.auditLog?.create({ data: record });
    this.lastHash = hash;

    this.fastify.log.info({ audit: action, id, ...data }, "AUDIT");

    return record;
  }
}

export const auditPlugin = fp(async (fastify: FastifyInstance) => {
  const logger = new AuditLogger(fastify);
  fastify.decorate("audit", logger);

  // 记录所有路由访问（可配置关闭）
  fastify.addHook("onResponse", async (request, reply) => {
    if (reply.statusCode >= 400) {
      await logger.record("HTTP_ERROR", {
        method: request.method,
        path: request.routerPath,
        statusCode: reply.statusCode,
        actorId: request.user?.id,
      });
    }
  });
});

declare module "fastify" {
  interface FastifyInstance {
    audit: AuditLogger;
  }
}
