"""
OBIS Vault — PKI 服务
对应白皮书 Section 4.4.2, 6.3, 6.4

功能：
- Root CA / Intermediate CA 层级管理
- CSR 签发（设备证书）
- 证书吊销（OCSP / CRL）
- 外部 PKI 集成（OEM 自有 Root CA 委托）
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timedelta, timezone
import base64

from ..hsm.hsm_client import HsmClient, get_hsm_client
from ..hsm.ca_manager import CaManager
from ..models import CaType, CertificateStatus
from ...common.audit import AuditLogger, get_audit_logger

router = APIRouter(prefix="/pki", tags=["PKI"])


# ── Request/Response 模型 ─────────────────────────

class CreateCaRequest(BaseModel):
    name: str
    caType: CaType  # "root" | "intermediate"
    subject: dict   # CN, O, OU, C 等
    validityDays: int = Field(default=3650, le=7300)  # 最长 20 年
    keyAlgorithm: str = "ECDSA_P256"
    # 中间 CA 需要指定父 CA
    parentCaId: Optional[str] = None
    # 外部 Root CA 委托场景：上传签名好的证书
    signedCertificatePem: Optional[str] = None


class SignCsrRequest(BaseModel):
    csrPem: str
    caId: str            # 签名用的 CA（在 EdgeHSM 内执行）
    batchId: str         # 批次 ID，用于审计记录
    deviceSerialNumber: str
    validityDays: int = Field(default=3650, le=3650)
    # 可选：设备硬件证明签名（Section 6.4）
    attestationSignature: Optional[str] = None
    chipCertificatePem: Optional[str] = None


class RevokeCertificateRequest(BaseModel):
    certificateThumbprint: str
    reason: str  # key_compromise / ca_compromise / affiliation_changed / cessation_of_operation


# ── CA 层级管理 ───────────────────────────────────

@router.post("/cas", summary="创建 CA（在 HSM 内生成密钥）")
async def create_ca(
    req: CreateCaRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.3:
    "OBIS Vault generates Intermediate CA key pairs within FIPS 140-3 Level 3 HSM"

    三种场景：
    1. Root CA：在 HSM 内自签名生成
    2. Intermediate CA（OBIS 管理 Root）：HSM 生成密钥 → 内部 Root CA 签名
    3. Intermediate CA（外部 Root）：HSM 生成密钥 → 返回 CSR → OEM 用外部 Root 签名 → 上传证书
    """
    ca_manager = CaManager(hsm)

    if req.caType == "root":
        ca = await ca_manager.create_root_ca(
            name=req.name,
            subject=req.subject,
            validity_days=req.validityDays,
            key_algorithm=req.keyAlgorithm,
        )
        await audit.record("CA_CREATED", {"caId": ca["id"], "caType": "root", "name": req.name})
        return ca

    elif req.caType == "intermediate":
        if req.parentCaId is None and req.signedCertificatePem is None:
            # 外部 Root CA 场景：返回 CSR，等待 OEM 签名
            csr = await ca_manager.generate_intermediate_csr(
                name=req.name,
                subject=req.subject,
                key_algorithm=req.keyAlgorithm,
            )
            return {
                "status": "csr_generated",
                "csrPem": csr["csrPem"],
                "pendingCaId": csr["pendingCaId"],
                "instructions": "Submit this CSR to your external Root CA for signing, then call PATCH /pki/cas/{pendingCaId}/certificate",
            }
        elif req.signedCertificatePem:
            # 导入外部签名的证书完成 CA 创建
            ca = await ca_manager.import_signed_certificate(
                pending_ca_id=req.parentCaId,
                signed_cert_pem=req.signedCertificatePem,
            )
            await audit.record("CA_CERTIFICATE_IMPORTED", {"caId": ca["id"]})
            return ca
        else:
            # 内部签名
            ca = await ca_manager.create_intermediate_ca(
                name=req.name,
                subject=req.subject,
                parent_ca_id=req.parentCaId,
                validity_days=req.validityDays,
                key_algorithm=req.keyAlgorithm,
            )
            await audit.record("CA_CREATED", {"caId": ca["id"], "caType": "intermediate", "parentCaId": req.parentCaId})
            return ca


@router.get("/cas", summary="列出 CA 层级")
async def list_cas(hsm: HsmClient = Depends(get_hsm_client)):
    ca_manager = CaManager(hsm)
    return await ca_manager.list_all()


@router.get("/cas/{ca_id}/chain", summary="获取证书链（PEM 格式）")
async def get_certificate_chain(ca_id: str, hsm: HsmClient = Depends(get_hsm_client)):
    ca_manager = CaManager(hsm)
    chain = await ca_manager.get_chain(ca_id)
    if not chain:
        raise HTTPException(404, "CA not found")
    return {"caId": ca_id, "certificateChainPem": chain}


# ── 设备证书签发 ──────────────────────────────────

@router.post("/certificates/sign", summary="签发设备证书（在 EdgeHSM 执行）")
async def sign_device_certificate(
    req: SignCsrRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    """
    对应白皮书 Section 6.4 — On-Device Certificate Issuance

    关键安全点：
    - 设备私钥在设备端生成，此接口只接收 CSR（公钥 + 身份信息）
    - 如果设备提供了硬件证明签名（attestation），EdgeHSM 验证其真实性
    - 签名操作在 EdgeHSM 硬件边界内执行
    - 每次签名产生审计记录，关联到 batchId + deviceSerialNumber
    """
    ca_manager = CaManager(hsm)

    # 验证 CSR 格式
    try:
        csr_obj = ca_manager.parse_csr(req.csrPem)
    except Exception as e:
        raise HTTPException(400, f"Invalid CSR: {e}")

    # 可选：验证硬件证明（Section 6.4）
    attestation_verified = False
    if req.attestationSignature and req.chipCertificatePem:
        attestation_verified = await ca_manager.verify_device_attestation(
            csr_pem=req.csrPem,
            attestation_sig=req.attestationSignature,
            chip_cert_pem=req.chipCertificatePem,
        )
        if not attestation_verified:
            raise HTTPException(403, "Device hardware attestation verification failed")

    # 在 EdgeHSM 内用授权的 CA 密钥签名
    cert = await ca_manager.sign_device_csr(
        csr_pem=req.csrPem,
        ca_id=req.caId,
        batch_id=req.batchId,
        validity_days=req.validityDays,
        subject_override={
            "serialNumber": req.deviceSerialNumber,
        },
    )

    await audit.record("DEVICE_CERT_ISSUED", {
        "batchId": req.batchId,
        "deviceSerialNumber": req.deviceSerialNumber,
        "caId": req.caId,
        "certThumbprint": cert["thumbprint"],
        "attestationVerified": attestation_verified,
    })

    return {
        "certificatePem": cert["certificatePem"],
        "thumbprint": cert["thumbprint"],
        "validFrom": cert["validFrom"],
        "validUntil": cert["validUntil"],
        "attestationVerified": attestation_verified,
    }


# ── 证书吊销 ──────────────────────────────────────

@router.post("/certificates/revoke", summary="吊销设备证书")
async def revoke_certificate(
    req: RevokeCertificateRequest,
    hsm: HsmClient = Depends(get_hsm_client),
    audit: AuditLogger = Depends(get_audit_logger),
):
    ca_manager = CaManager(hsm)
    await ca_manager.revoke_certificate(req.certificateThumbprint, req.reason)

    await audit.record("CERT_REVOKED", {
        "thumbprint": req.certificateThumbprint,
        "reason": req.reason,
    })

    return {"status": "revoked", "thumbprint": req.certificateThumbprint}


@router.get("/cas/{ca_id}/crl", summary="获取证书吊销列表（CRL）")
async def get_crl(ca_id: str, hsm: HsmClient = Depends(get_hsm_client)):
    ca_manager = CaManager(hsm)
    crl_pem = await ca_manager.generate_crl(ca_id)
    return {"caId": ca_id, "crlPem": crl_pem}
