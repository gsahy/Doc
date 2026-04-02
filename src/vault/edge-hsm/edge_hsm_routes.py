"""
EdgeHSM 管理路由
对应白皮书 Section 6.1 (Pre-Personalization & Bootstrap), 6.6 (Key Lifecycle Termination)
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone
import uuid

from ..hsm.hsm_client import HsmClient, get_hsm_client
from ...common.audit import AuditLogger, get_audit_logger

router = APIRouter(prefix="/edge-hsm", tags=["EdgeHSM"])


class RegisterEdgeHsmRequest(BaseModel):
    serialNumber: str
    firmwareVersion: str
    factoryId: str


class ActivateEdgeHsmRequest(BaseModel):
    edgeHsmId: str
    factoryId: str
    # EdgeHSM 在激活时提供自身的 identity certificate（pre-personalization 阶段注入）
    identityCertificatePem: str
    # Challenge-response 验证
    challengeResponse: str


class DestroyBatchKeysRequest(BaseModel):
    batchId: str
    trigger: str  # batch_completion | batch_expiration | batch_revocation | quantity_exhausted | factory_manager_deletion


# ── EdgeHSM 注册 & 激活 ───────────────────────────

@router.post("/register", summary="注册 EdgeHSM 设备（工厂部署时）")
async def register_edge_hsm(
    req: RegisterEdgeHsmRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.1: Factory Deployment and Activation (第一步)
    Factory Manager 在工厂服务器插入 EdgeHSM USB 后注册到平台
    """
    edge_hsm_id = str(uuid.uuid4())

    # 生成激活 Challenge（随机数，EdgeHSM 用 identity 密钥签名后返回）
    challenge = secrets_hex(32)

    # TODO: 持久化到数据库
    await audit.record("EDGE_HSM_REGISTERED", {
        "edgeHsmId": edge_hsm_id,
        "serialNumber": req.serialNumber,
        "factoryId": req.factoryId,
        "status": "pre_personalized",
    })

    return {
        "edgeHsmId": edge_hsm_id,
        "status": "registered",
        "activationChallenge": challenge,
        "instructions": "Sign the challenge with EdgeHSM identity key and call POST /edge-hsm/activate",
    }


@router.post("/activate", summary="激活 EdgeHSM（验证 identity，颁发 factory identity certificate）")
async def activate_edge_hsm(
    req: ActivateEdgeHsmRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.1: Factory Deployment and Activation

    激活流程：
    1. Vault 验证 EdgeHSM 的 identity certificate（pre-personalization 阶段颁发）
    2. 验证 challenge-response（确认 EdgeHSM 持有对应私钥）
    3. 颁发 Factory Identity Certificate（绑定到指定工厂）
    4. 初始化 issuance timestamp record（anti-replay 基础）

    安全设计：
    EdgeHSM identity cert（pre-personalization）与 Factory identity cert（activation）
    分离，确保密码学操作需要两个独立实体的互相验证
    """
    # 1. 验证 EdgeHSM identity certificate
    cert_valid = await _verify_edge_hsm_identity_cert(req.identityCertificatePem, hsm)
    if not cert_valid:
        await audit.record("EDGE_HSM_ACTIVATION_FAILED", {
            "edgeHsmId": req.edgeHsmId,
            "reason": "invalid_identity_certificate",
        })
        raise HTTPException(403, "EdgeHSM identity certificate verification failed")

    # 2. 验证 challenge-response
    challenge_valid = await _verify_challenge_response(
        req.edgeHsmId, req.challengeResponse, req.identityCertificatePem
    )
    if not challenge_valid:
        raise HTTPException(403, "Challenge-response verification failed")

    # 3. 颁发 Factory Identity Certificate（工厂范围身份绑定）
    factory_identity_cert = await hsm.issue_factory_identity_cert(
        edge_hsm_id=req.edgeHsmId,
        factory_id=req.factoryId,
        edge_hsm_identity_cert_pem=req.identityCertificatePem,
    )

    # 4. 初始化 anti-replay issuance timestamp record
    # （EdgeHSM 侧也会初始化硬件单调计数器）
    initial_timestamp = datetime.now(timezone.utc).isoformat()

    await audit.record("EDGE_HSM_ACTIVATED", {
        "edgeHsmId": req.edgeHsmId,
        "factoryId": req.factoryId,
        "factoryCertThumbprint": factory_identity_cert["thumbprint"],
        "issuanceTimestampInitialized": initial_timestamp,
    })

    return {
        "edgeHsmId": req.edgeHsmId,
        "status": "active",
        "factoryIdentityCertificate": factory_identity_cert["certificatePem"],
        "activatedAt": datetime.now(timezone.utc).isoformat(),
        "note": "Factory is now eligible to receive Production Batches",
    }


# ── 密钥销毁（Key Lifecycle Termination）──────────

@router.post("/destroy-batch-keys", summary="销毁批次密钥（EdgeHSM 不可逆擦除）")
async def destroy_batch_keys(
    req: DestroyBatchKeysRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.6: Key Lifecycle Termination

    触发条件（任一）：
    - batch_completion:       所有授权设备配置完成 / 使用次数上限
    - batch_expiration:       批次有效期到期
    - batch_revocation:       OEM 显式撤销
    - quantity_exhausted:     数量上限
    - factory_manager_deletion: Factory Manager 手动删除

    销毁范围：
    ✓ 产品密钥（CA 签发密钥 + 对称密钥）
    ✓ 访问认证凭证（Usage Access Authentication Key）
    ✓ 关联使用策略和授权状态

    保留（anti-replay 用）：
    ✓ Issuance timestamp record（防止后续重放同一批次包）
    """
    destroyed = await hsm.destroy_batch_keys(
        batch_id=req.batchId,
        trigger=req.trigger,
    )

    await audit.record("BATCH_KEYS_DESTROYED", {
        "batchId": req.batchId,
        "trigger": req.trigger,
        "destroyedKeyCount": destroyed.get("key_count", 0),
        "issuanceTimestampPreserved": True,
        "irreversible": True,
    })

    return {
        "batchId": req.batchId,
        "status": "keys_destroyed",
        "trigger": req.trigger,
        "destroyedAt": datetime.now(timezone.utc).isoformat(),
        "issuanceTimestampPreserved": True,
        "irreversible": True,
    }


@router.get("/{edge_hsm_id}/status", summary="查询 EdgeHSM 状态")
async def get_edge_hsm_status(
    edge_hsm_id: str,
    hsm: HsmClient = Depends(get_hsm_client),
):
    # TODO: 从数据库查询
    return {
        "edgeHsmId": edge_hsm_id,
        "status": "active",
        "activeBatchCount": 0,
        "lastSeenAt": datetime.now(timezone.utc).isoformat(),
    }


# ── 内部辅助 ──────────────────────────────────────

import os

def secrets_hex(n: int) -> str:
    return os.urandom(n).hex()

async def _verify_edge_hsm_identity_cert(cert_pem: str, hsm: HsmClient) -> bool:
    """验证 EdgeHSM identity cert 是否由 OBIS Vault 颁发"""
    # TODO: 用 Vault CA 验证证书链
    return bool(cert_pem)  # Mock: 总返回 True

async def _verify_challenge_response(edge_hsm_id: str, response: str, cert_pem: str) -> bool:
    """验证 EdgeHSM 用 identity 私钥对 challenge 的签名"""
    # TODO: 从 cert_pem 提取公钥，验证签名
    return bool(response)  # Mock
