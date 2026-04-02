/**
 * OBIS 认证插件 & 角色守卫
 * 对应白皮书 Section 5 (Platform Governance Model)
 * 技术实现：OIDC (Keycloak) + 两级 RBAC
 *
 * 角色体系：
 * - Tenant-scoped roles: 从 JWT claims 中提取
 * - Workspace-scoped roles: 从数据库动态查询
 */

import type { FastifyInstance, FastifyRequest, FastifyReply } from "fastify";
import fp from "fastify-plugin";
import { TenantRole, WorkspaceRole } from "../models";

// ── 用户 Context 类型扩展 ──────────────────────────
declare module "fastify" {
  interface FastifyRequest {
    user: {
      id: string;
      tenantId: string;
      email: string;
      tenantRole: TenantRole;
    };
  }
}

// ── OIDC 认证插件 ──────────────────────────────────

export const authPlugin = fp(async (fastify: FastifyInstance, opts: { keycloakUrl: string; realm: string }) => {
  const jwksUri = `${opts.keycloakUrl}/realms/${opts.realm}/protocol/openid-connect/certs`;

  // 注册 JWT 插件（验证 Keycloak 签发的 JWT）
  await fastify.register(import("@fastify/jwt"), {
    secret: { public: jwksUri },
    verify: {
      algorithms: ["RS256"],
      issuer: `${opts.keycloakUrl}/realms/${opts.realm}`,
    },
  });

  // 全局 preHandler: 解析 JWT，注入 user context
  fastify.addHook("preHandler", async (request: FastifyRequest, reply: FastifyReply) => {
    // 跳过健康检查
    if (request.routerPath === "/health") return;

    try {
      await request.jwtVerify();
      const payload = request.user as any;

      // 从 Keycloak token claims 提取角色
      const realmRoles: string[] = payload?.realm_access?.roles ?? [];
      const tenantRole = extractTenantRole(realmRoles);

      request.user = {
        id: payload.sub,
        tenantId: payload.tenant_id ?? payload.sub, // 自定义 claim
        email: payload.email,
        tenantRole,
      };
    } catch (err) {
      return reply.code(401).send({ error: "Unauthorized" });
    }
  });
});

function extractTenantRole(realmRoles: string[]): TenantRole {
  // 优先级：Tenant Admin > Key Manager > Product Manager > Factory Manager > Normal User
  if (realmRoles.includes("tenant-admin")) return TenantRole.TENANT_ADMIN;
  if (realmRoles.includes("key-manager")) return TenantRole.KEY_MANAGER;
  if (realmRoles.includes("product-manager")) return TenantRole.PRODUCT_MANAGER;
  if (realmRoles.includes("factory-manager")) return TenantRole.FACTORY_MANAGER;
  return TenantRole.NORMAL_USER;
}

// ── 角色守卫（Tenant 级）──────────────────────────

/**
 * 要求特定 Tenant 角色（或更高权限）
 *
 * 用法：
 *   fastify.post("/", { preHandler: requireTenantRole(TenantRole.PRODUCT_MANAGER) }, handler)
 */
export function requireTenantRole(role: TenantRole) {
  const ROLE_HIERARCHY: TenantRole[] = [
    TenantRole.NORMAL_USER,
    TenantRole.FACTORY_MANAGER,
    TenantRole.PRODUCT_MANAGER,
    TenantRole.KEY_MANAGER,
    TenantRole.TENANT_ADMIN,
  ];

  const requiredLevel = ROLE_HIERARCHY.indexOf(role);

  return async (request: FastifyRequest, reply: FastifyReply) => {
    const userLevel = ROLE_HIERARCHY.indexOf(request.user.tenantRole);
    if (userLevel < requiredLevel) {
      return reply.code(403).send({
        error: "Insufficient role",
        required: role,
        current: request.user.tenantRole,
      });
    }
  };
}

// ── 角色守卫（Workspace 级）───────────────────────

/**
 * 要求特定 Workspace 角色
 * 从数据库动态查询用户在目标 workspace 的角色
 *
 * 关键：工作空间严格隔离，即使同 tenant 成员也需要显式邀请
 */
export function requireWorkspaceRole(minRole: WorkspaceRole) {
  const WORKSPACE_ROLE_HIERARCHY: WorkspaceRole[] = [
    WorkspaceRole.NORMAL_MEMBER,
    WorkspaceRole.RESOURCE_MANAGER,
    WorkspaceRole.VERSION_MANAGER,
    WorkspaceRole.BATCH_MANAGER,
  ];

  const requiredLevel = WORKSPACE_ROLE_HIERARCHY.indexOf(minRole);

  return async (
    request: FastifyRequest<{ Params: { workspaceId?: string } }>,
    reply: FastifyReply
  ) => {
    const workspaceId = request.params?.workspaceId;
    if (!workspaceId) {
      return reply.code(400).send({ error: "workspaceId required" });
    }

    // 查询用户在此 workspace 的角色
    const membership = await (request.server as any).db.workspaceMember.findFirst({
      where: { workspaceId, userId: request.user.id },
    });

    // Product Manager 对自己创建的所有 workspace 有最高权限
    if (!membership) {
      // 检查是否是 workspace 的创建者（Product Manager）
      const workspace = await (request.server as any).db.productWorkspace.findFirst({
        where: { id: workspaceId, createdBy: request.user.id },
      });
      if (!workspace) {
        return reply.code(403).send({
          error: "Not a member of this workspace",
          workspaceId,
        });
      }
      return; // 创建者拥有所有权限
    }

    const userLevel = WORKSPACE_ROLE_HIERARCHY.indexOf(membership.role as WorkspaceRole);
    if (userLevel < requiredLevel) {
      return reply.code(403).send({
        error: "Insufficient workspace role",
        required: minRole,
        current: membership.role,
        workspaceId,
      });
    }
  };
}
