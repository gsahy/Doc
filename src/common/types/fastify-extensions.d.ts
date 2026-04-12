/**
 * Global Fastify instance type augmentations
 * Declares optional plugin-injected properties so TypeScript doesn't error on them.
 */
import type { ObisCloudClient } from "../../factory-service/cloud/obis-cloud-client";
import type { VaultClient } from "../crypto/vault-client";

declare module "fastify" {
  interface FastifyInstance {
    /** EdgeHSM client (factory-service) */
    edgeHsm?: unknown;
    /** OBIS Cloud client (factory-service) */
    obisCloud?: ObisCloudClient;
    /** Vault client (product-workspace) */
    vault?: VaultClient;
    /** Redis client */
    redis?: unknown;
    /** File storage client */
    storage?: unknown;
    /** Protected sandbox runtime */
    protectedSandbox?: unknown;
  }
}
