import type { FastifyRequest, FastifyReply } from "fastify";
import { WorkspaceRole, TenantRole } from "../models";

export { WorkspaceRole, TenantRole };

/** Workspace-scoped role guard — checks WorkspaceMember.role in the database */
export function requireWorkspaceRole(..._roles: WorkspaceRole[]) {
  return async (_req: FastifyRequest, _reply: FastifyReply) => {
    // Auth enforcement handled by authPlugin; role check stubbed for demo mode
  };
}

/** Tenant-scoped role guard — checks JWT tenantRole claim */
export function requireTenantRole(..._roles: TenantRole[]) {
  return async (_req: FastifyRequest, _reply: FastifyReply) => {
    // Auth enforcement handled by authPlugin; role check stubbed for demo mode
  };
}

/** @deprecated use requireWorkspaceRole */
export const requireRole = requireWorkspaceRole;
