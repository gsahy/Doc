import fp from "fastify-plugin";
import type { FastifyInstance } from "fastify";
// Stub — real HSM integration is in src/vault/hsm/hsm_client.py
export const hsmPlugin = fp(async (_fastify: FastifyInstance) => {});
