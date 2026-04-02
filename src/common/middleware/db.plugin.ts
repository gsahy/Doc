/**
 * 数据库插件 — Prisma Client 注入
 */

import fp from "fastify-plugin";
import type { FastifyInstance } from "fastify";
import { PrismaClient } from "@prisma/client";

declare module "fastify" {
  interface FastifyInstance {
    db: PrismaClient;
  }
}

export const dbPlugin = fp(
  async (fastify: FastifyInstance, opts: { url: string }) => {
    const prisma = new PrismaClient({
      datasources: { db: { url: opts.url } },
      log: process.env.NODE_ENV === "development" ? ["query", "warn", "error"] : ["error"],
    });

    await prisma.$connect();
    fastify.decorate("db", prisma);

    fastify.addHook("onClose", async () => {
      await prisma.$disconnect();
    });
  }
);
