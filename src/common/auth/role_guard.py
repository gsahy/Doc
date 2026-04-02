"""
角色守卫 — Python FastAPI 版本
对应白皮书 Section 5.2–5.4: Two-Tier Role Model
"""

from fastapi import HTTPException, Header
from enum import Enum
from typing import Optional
import os


class TenantRole(str, Enum):
    TENANT_ADMIN    = "tenant-admin"
    KEY_MANAGER     = "key-manager"
    PRODUCT_MANAGER = "product-manager"
    FACTORY_MANAGER = "factory-manager"
    NORMAL_USER     = "normal-user"


ROLE_HIERARCHY = [
    TenantRole.NORMAL_USER,
    TenantRole.FACTORY_MANAGER,
    TenantRole.PRODUCT_MANAGER,
    TenantRole.KEY_MANAGER,
    TenantRole.TENANT_ADMIN,
]


class CurrentUser:
    def __init__(self, user_id: str, tenant_id: str, email: str, role: TenantRole):
        self.id = user_id
        self.tenant_id = tenant_id
        self.email = email
        self.role = role


def require_tenant_role(required_role: TenantRole):
    """FastAPI Depends factory — 验证 Tenant 角色"""
    def dependency(authorization: Optional[str] = Header(None)) -> CurrentUser:
        if not authorization:
            raise HTTPException(401, "Authorization header required")

        # TODO: 验证 Keycloak JWT，提取 claims
        # 开发 Mock：从 Header 提取角色
        if os.getenv("NODE_ENV") in ("development", "test"):
            mock_role = _extract_mock_role(authorization)
            user = CurrentUser("mock-user-id", "mock-tenant-id", "dev@obis.local", mock_role)
        else:
            user = _verify_jwt_and_extract_user(authorization)

        required_level = ROLE_HIERARCHY.index(required_role)
        user_level = ROLE_HIERARCHY.index(user.role)

        if user_level < required_level:
            raise HTTPException(
                403,
                detail={
                    "error": "Insufficient role",
                    "required": required_role,
                    "current": user.role,
                },
            )
        return user

    return dependency


def _extract_mock_role(auth_header: str) -> TenantRole:
    """开发环境：从 token 名称提取角色"""
    token = auth_header.replace("Bearer ", "")
    if "KEY_MANAGER" in token:
        return TenantRole.KEY_MANAGER
    if "PRODUCT_MANAGER" in token:
        return TenantRole.PRODUCT_MANAGER
    if "FACTORY_MANAGER" in token:
        return TenantRole.FACTORY_MANAGER
    return TenantRole.NORMAL_USER


def _verify_jwt_and_extract_user(auth_header: str) -> CurrentUser:
    """生产环境：验证 Keycloak JWT"""
    # TODO: 使用 python-jose 或 authlib 验证 JWT
    raise NotImplementedError("JWT verification requires Keycloak configuration")
