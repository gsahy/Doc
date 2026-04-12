/**
 * Global JWT type augmentation — applies to all files without requiring an import.
 * Augments FastifyJWT so request.user is strongly typed everywhere.
 */
import "@fastify/jwt";

declare module "@fastify/jwt" {
  interface FastifyJWT {
    payload: {
      id: string;
      tenantId: string;
      email: string;
      tenantRole: string;
    };
    user: {
      id: string;
      tenantId: string;
      email: string;
      tenantRole: string;
    };
  }
}
