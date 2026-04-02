"""
OBIS Vault — KMS 密钥生命周期管理
对应白皮书 Section 4.4.2 (KMS Capabilities)

核心原则：
- 所有密钥在 FIPS 140-3 Level 3 HSM 内生成和存储
- 密钥永不以明文形式离开 HSM 边界
- Key Manager 创建密钥，通过"使用权授予"委托给 Product Manager
- 支持 BYOK（Enterprise BYOK 导入 / Cloud-Native BYOK 外部 KMS）
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional, Literal
from enum import Enum

from ..hsm.hsm_client import HsmClient, get_hsm_client
from ...common.audit import AuditLogger, get_audit_logger
from ...common.auth.role_guard import require_tenant_role, TenantRole

router = APIRouter(prefix="/kms", tags=["KMS"])


class KeyAlgorithm(str, Enum):
    ECDSA_P256 = "ECDSA_P256"
    ECDSA_P384 = "ECDSA_P384"
    AES_256 = "AES_256"
    AES_128 = "AES_128"


class KeyState(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    REVOKED = "revoked"


class KeyPurpose(str, Enum):
    DEVICE_IDENTITY_CA = "device-identity-ca"
    OTA_SYMMETRIC = "ota-symmetric"
    CONTENT_PROTECTION = "content-protection"
    SECURE_DEBUG = "secure-debug"
    VAULT_SIGNING = "vault-signing"


# ── Request 模型 ──────────────────────────────────

class CreateKeyRequest(BaseModel):
    name: str
    algorithm: KeyAlgorithm
    purpose: KeyPurpose
    extractable: bool = False  # 生产密钥永远不可导出
    metadata: Optional[dict] = None


class GrantKeyUsageRequest(BaseModel):
    grantTo: str        # Product Manager user ID
    workspaceId: str    # 限定 workspace 作用域
    usageScopes: list[str] = Field(
        default=["sign", "verify"],
        description="允许的密钥操作范围"
    )
    expiresAt: Optional[str] = None


class ByokImportRequest(BaseModel):
    """Enterprise BYOK: OEM 生成密钥并导入 Vault HSM"""
    name: str
    algorithm: KeyAlgorithm
    purpose: KeyPurpose
    # 用 Vault 提供的包装密钥（wrapping key）加密后的密钥材料
    wrappedKeyMaterial: str  # base64
    wrappingKeyId: str


class ExternalKmsConfig(BaseModel):
    """Cloud-Native BYOK: 密钥留在客户的 KMS 内"""
    provider: Literal["aws_kms", "azure_key_vault", "gcp_kms"]
    keyArn: str          # AWS KMS Key ARN / Azure Key ID / GCP Key Name
    credentials: dict    # 访问凭证（加密存储）
    region: Optional[str] = None


# ── 密钥管理 API ──────────────────────────────────

@router.post("/keys", summary="创建密钥（仅 Key Manager）")
async def create_key(
    req: CreateKeyRequest,
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    在 FIPS 140-3 Level 3 HSM 内生成密钥。
    密钥创建后立即处于 ACTIVE 状态，但尚未授权给任何 workspace。
    """
    if req.extractable:
        raise HTTPException(400, "Production keys must be non-extractable (extractable=false)")

    key = await hsm.generate_key(
        name=req.name,
        algorithm=req.algorithm.value,
        purpose=req.purpose.value,
        tenant_id=current_user.tenant_id,
        metadata=req.metadata or {},
    )

    await audit.record("KEY_CREATED", {
        "keyId": key["id"],
        "algorithm": req.algorithm,
        "purpose": req.purpose,
        "createdBy": current_user.id,
        "hsmBoundary": "FIPS_140_3_Level_3",
    })

    # 返回密钥元数据，永不返回密钥材料
    return {
        "keyId": key["id"],
        "name": req.name,
        "algorithm": req.algorithm,
        "purpose": req.purpose,
        "state": KeyState.ACTIVE,
        "extractable": False,
        "createdAt": key["created_at"],
        "note": "Key material is non-exportable and permanently bound within HSM",
    }


@router.post("/keys/{key_id}/grants", summary="授予密钥使用权（Key Manager → Product Manager）")
async def grant_key_usage(
    key_id: str,
    req: GrantKeyUsageRequest,
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    Key Manager 将密钥使用权委托给 Product Manager / workspace。
    授予的是使用权，不是密钥材料本身。
    """
    grant = await hsm.create_key_grant(
        key_id=key_id,
        granted_to=req.grantTo,
        workspace_id=req.workspaceId,
        usage_scopes=req.usageScopes,
        expires_at=req.expiresAt,
        granted_by=current_user.id,
    )

    await audit.record("KEY_USAGE_GRANTED", {
        "keyId": key_id,
        "grantedTo": req.grantTo,
        "workspaceId": req.workspaceId,
        "grantedBy": current_user.id,
        "usageScopes": req.usageScopes,
    })

    return grant


@router.delete("/keys/{key_id}/grants/{grant_id}", summary="撤销密钥使用权")
async def revoke_key_grant(
    key_id: str,
    grant_id: str,
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    await hsm.revoke_key_grant(key_id, grant_id)
    await audit.record("KEY_GRANT_REVOKED", {
        "keyId": key_id,
        "grantId": grant_id,
        "revokedBy": current_user.id,
    })
    return {"status": "revoked"}


@router.patch("/keys/{key_id}/state", summary="变更密钥状态（激活/暂停/吊销）")
async def update_key_state(
    key_id: str,
    body: dict,   # { "state": "suspended" | "revoked" }
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    new_state = KeyState(body.get("state"))
    await hsm.update_key_state(key_id, new_state.value)

    await audit.record("KEY_STATE_CHANGED", {
        "keyId": key_id,
        "newState": new_state,
        "changedBy": current_user.id,
        "reason": body.get("reason"),
    })

    return {"keyId": key_id, "state": new_state}


@router.get("/keys", summary="列出密钥（仅显示元数据，不含密钥材料）")
async def list_keys(
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
):
    keys = await hsm.list_keys(tenant_id=current_user.tenant_id)
    # 确保响应中不含任何密钥材料
    return [
        {k: v for k, v in key.items() if k not in ("keyMaterial", "privateKey", "secretKey")}
        for key in keys
    ]


# ── BYOK 支持 ─────────────────────────────────────

@router.post("/keys/byok/import", summary="Enterprise BYOK: 导入 OEM 自有密钥")
async def byok_import(
    req: ByokImportRequest,
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 4.4.2: Enterprise BYOK
    OEM 在自己的设施内生成密钥，用 Vault 提供的包装密钥加密后导入。
    导入后密钥由 Vault HSM 管理，原始密钥材料不再存在于 Vault 外。
    """
    key = await hsm.import_wrapped_key(
        name=req.name,
        algorithm=req.algorithm.value,
        wrapped_key_material=req.wrappedKeyMaterial,
        wrapping_key_id=req.wrappingKeyId,
    )

    await audit.record("BYOK_KEY_IMPORTED", {
        "keyId": key["id"],
        "algorithm": req.algorithm,
        "importedBy": current_user.id,
    })

    return {"keyId": key["id"], "name": req.name, "state": KeyState.ACTIVE}


@router.post("/keys/byok/external-kms", summary="Cloud-Native BYOK: 注册外部 KMS 密钥")
async def byok_external_kms(
    req: ExternalKmsConfig,
    current_user=Depends(require_tenant_role(TenantRole.KEY_MANAGER)),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 4.4.2: Cloud-Native BYOK
    密钥保留在客户的 AWS KMS / Azure Key Vault / GCP KMS 内，
    Vault 通过安全 API 调用执行操作，不持有密钥材料。
    """
    # TODO: 实现外部 KMS 适配器（AWS KMS / Azure Key Vault / GCP KMS）
    raise HTTPException(501, "External KMS integration not yet implemented in demo")
