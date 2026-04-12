"""
Vault — 批次授权包 API
对应白皮书 Section 6.2
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone
import uuid

from .batch_auth_generator import BatchAuthPackageGenerator
from ..hsm.hsm_client import HsmClient, get_hsm_client
from ...common.audit import AuditLogger, get_audit_logger

router = APIRouter(prefix="/batch-auth", tags=["Batch Authorization"])


class GenerateBatchAuthPackageRequest(BaseModel):
    batchId: str
    factoryId: str
    factoryIdentityPublicKeyPem: str
    firmwareUrl: str
    firmwareChecksum: str
    productKeyIds: list[str]
    deviceConfigs: dict
    authorizedQuantity: int
    validUntil: str   # ISO 8601


@router.post("/generate", summary="生成批次授权包（双层加密）")
async def generate_batch_auth_package(
    req: GenerateBatchAuthPackageRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.2: Batch Authorization Package Generation

    生成双层加密批次授权包：
    - 外层 ECDH + AES-256-GCM（工厂 Identity Key 解密）
    - 内层 GlobalPlatform Secure Channel（EdgeHSM 边界内解密）
    - 全包 ECDSA 数字签名（Vault signing key）
    """
    # 从 HSM 获取产品密钥材料（密钥不离开 HSM，此处获取的是加密后的形式）
    product_keys = []
    for key_id in req.productKeyIds:
        # 实际场景：从 HSM 导出密钥到 inner layer 加密包（密钥不以明文离开 HSM）
        product_keys.append({
            "key_id": key_id,
            "key_material": f"[HSM_WRAPPED_{key_id}]",  # Demo: 实际是 HSM 包装的密钥材料
            "usage_policy": {"max_uses": req.authorizedQuantity},
        })

    gen = BatchAuthPackageGenerator(vault_signing_key_id="vault-master-signing-key")

    valid_until = datetime.fromisoformat(req.validUntil)
    package = gen.generate(
        batch_id=req.batchId,
        factory_id=req.factoryId,
        edge_hsm_id=f"edge-hsm-{req.factoryId}",   # TODO: 从数据库查找实际 EdgeHSM ID
        factory_identity_public_key_pem=req.factoryIdentityPublicKeyPem,
        firmware_url=req.firmwareUrl,
        firmware_checksum=req.firmwareChecksum,
        product_keys=product_keys,
        device_configs=req.deviceConfigs,
        programming_station_package_url=f"s3://obis-artifacts/ps-pkg-{req.batchId}.zip",
        valid_until=valid_until,
    )

    package_id = str(uuid.uuid4())

    await audit.record("BATCH_AUTH_PACKAGE_GENERATED", {
        "packageId": package_id,
        "batchId": req.batchId,
        "factoryId": req.factoryId,
        "dualLayerEncryption": True,
        "vaultSigned": True,
    })

    return {"packageId": package_id, **package}


@router.post("/{batch_id}/revoke", summary="撤销批次（通知工厂销毁密钥）")
async def revoke_batch(
    batch_id: str,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    # TODO: 通知 Factory Service 触发 EdgeHSM 密钥销毁
    await audit.record("BATCH_REVOKED_BY_VAULT", {"batchId": batch_id})
    return {"batchId": batch_id, "status": "revocation_signal_sent"}


@router.post("/grants/verify", summary="验证密钥是否授权给 workspace")
async def verify_key_grant(
    body: dict,
    hsm: HsmClient = Depends(get_hsm_client),
):
    granted = await hsm.verify_key_grant(
        key_id=body.get("keyId"),
        workspace_id=body.get("workspaceId"),
    )
    return {"granted": granted}
