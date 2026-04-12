"""
OBIS Vault — Batch Authorization Package Generator
对应白皮书 Section 6.2

双层加密结构：
  外层: ECDH(ephemeral_key, factory_identity_key) → AES-256-GCM
  内层: GlobalPlatform Secure Channel → EdgeHSM 边界内解密

安全保证：
- 每批次使用唯一 ECDH 临时密钥 → 批次间密钥隔离
- 产品密钥仅在 EdgeHSM 硬件边界内可见
- 明文头含时间戳，Factory Service 可提前过期检测
- 包含 Vault 数字签名 (ECDSA, FIPS 186-5)
"""

import os
import json
import struct
from datetime import datetime, timezone
from dataclasses import dataclass, asdict
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ec import (
    ECDH, EllipticCurvePublicKey, generate_private_key, SECP256R1,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding, PublicFormat, load_pem_public_key,
)
from cryptography.hazmat.primitives.asymmetric.utils import (
    encode_dss_signature,
)
import base64
import hashlib


@dataclass
class BatchHeader:
    """
    明文头 — 工厂侧可在不解密的情况下验证包有效性
    对应白皮书 Section 6.2: "plaintext header carries routing and validity metadata"
    """
    package_version: str
    target_factory_id: str
    edge_hsm_id: str
    batch_id: str
    issued_at: str          # ISO 8601
    valid_until: str         # ISO 8601
    ephemeral_public_key: str   # base64 DER


@dataclass 
class OuterPayload:
    """外层解密后的内容（Factory Service 可见）"""
    firmware_url: str
    firmware_checksum: str
    device_configs: dict
    programming_station_package_url: str
    inner_encrypted_keys: str   # base64, 仅 EdgeHSM 可解密
    usage_access_credential: str  # base64, per-batch 认证凭证


@dataclass
class InnerPayload:
    """
    内层内容 — 仅在 EdgeHSM 硬件边界内解密
    对应白皮书 Section 6.2: "inner encryption layer provides additional hardware-bound protection"
    """
    product_keys: list[dict]     # [{key_id, key_material, usage_policy}]
    usage_access_credential: str # EdgeHSM 侧的 per-batch 认证凭证副本
    issuance_timestamp: str      # 防重放时间戳


class BatchAuthPackageGenerator:
    """
    批次授权包生成器
    
    TODO (生产实现):
    - 将 _derive_outer_key / _generate_inner_layer 替换为真实 HSM PKCS#11 调用
    - 使用 CloudHSM / Thales Luna 执行密钥操作
    - 从 Vault HSM 内签名，私钥不离开 HSM 边界
    """

    def __init__(self, vault_signing_key_id: str, hsm_client=None):
        self.vault_signing_key_id = vault_signing_key_id
        self.hsm = hsm_client  # SoftHSM2 / CloudHSM 客户端

    def generate(
        self,
        batch_id: str,
        factory_id: str,
        edge_hsm_id: str,
        factory_identity_public_key_pem: str,
        firmware_url: str,
        firmware_checksum: str,
        product_keys: list[dict],
        device_configs: dict,
        programming_station_package_url: str,
        valid_until: datetime,
    ) -> dict:
        """
        生成完整的批次授权包

        Returns:
            dict: {header, encrypted_payload, vault_signature, signed_at}
        """
        now = datetime.now(timezone.utc)

        # 1. 生成 ECDH 临时密钥对（每批次唯一）
        ephemeral_private = generate_private_key(SECP256R1())
        ephemeral_public = ephemeral_private.public_key()
        ephemeral_public_bytes = ephemeral_public.public_bytes(
            Encoding.DER, PublicFormat.SubjectPublicKeyInfo
        )

        # 2. 明文头
        header = BatchHeader(
            package_version="1.0",
            target_factory_id=factory_id,
            edge_hsm_id=edge_hsm_id,
            batch_id=batch_id,
            issued_at=now.isoformat(),
            valid_until=valid_until.isoformat(),
            ephemeral_public_key=base64.b64encode(ephemeral_public_bytes).decode(),
        )

        # 3. 内层载荷（EdgeHSM 解密）
        per_batch_credential_edge = os.urandom(32)  # EdgeHSM 侧凭证
        per_batch_credential_factory = os.urandom(32)  # Factory Service 侧凭证

        inner_payload = InnerPayload(
            product_keys=product_keys,
            usage_access_credential=base64.b64encode(per_batch_credential_edge).decode(),
            issuance_timestamp=now.isoformat(),
        )

        # 4. 内层加密（模拟 GlobalPlatform Secure Channel）
        # TODO: 生产环境使用真实 GP SCP03
        inner_encrypted = self._encrypt_inner_layer(
            edge_hsm_id=edge_hsm_id,
            payload=asdict(inner_payload),
        )

        # 5. 外层载荷
        outer_payload = OuterPayload(
            firmware_url=firmware_url,
            firmware_checksum=firmware_checksum,
            device_configs=device_configs,
            programming_station_package_url=programming_station_package_url,
            inner_encrypted_keys=base64.b64encode(inner_encrypted).decode(),
            usage_access_credential=base64.b64encode(per_batch_credential_factory).decode(),
        )

        # 6. 外层加密（ECDH + AES-256-GCM）
        factory_public_key = load_pem_public_key(factory_identity_public_key_pem.encode())
        outer_encrypted = self._encrypt_outer_layer(
            ephemeral_private=ephemeral_private,
            factory_public_key=factory_public_key,
            payload=asdict(outer_payload),
            aad=json.dumps(asdict(header)).encode(),  # AAD 绑定明文头
        )

        # 7. Vault 签名（ECDSA, 覆盖 header + encrypted_payload）
        signing_input = (
            json.dumps(asdict(header)).encode()
            + b"||"
            + outer_encrypted
        )
        signature = self._sign(signing_input)

        return {
            "header": asdict(header),
            "encrypted_payload": base64.b64encode(outer_encrypted).decode(),
            "vault_signature": base64.b64encode(signature).decode(),
            "signed_at": now.isoformat(),
        }

    def _derive_outer_key(
        self,
        ephemeral_private,
        factory_public_key: EllipticCurvePublicKey,
        salt: bytes,
    ) -> bytes:
        """
        ECDH 密钥协商 + HKDF 派生
        对应白皮书: "ECDH using per-batch ephemeral private key and factory identity public key"
        标准: NIST SP 800-56A
        """
        shared_secret = ephemeral_private.exchange(ECDH(), factory_public_key)
        hkdf = HKDF(algorithm=SHA256(), length=32, salt=salt, info=b"obis-batch-outer-v1")
        return hkdf.derive(shared_secret)

    def _encrypt_outer_layer(
        self,
        ephemeral_private,
        factory_public_key: EllipticCurvePublicKey,
        payload: dict,
        aad: bytes,
    ) -> bytes:
        salt = os.urandom(16)
        key = self._derive_outer_key(ephemeral_private, factory_public_key, salt)
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)
        plaintext = json.dumps(payload).encode()
        ciphertext = aesgcm.encrypt(nonce, plaintext, aad)
        # 格式: salt(16) || nonce(12) || ciphertext
        return salt + nonce + ciphertext

    def _encrypt_inner_layer(self, edge_hsm_id: str, payload: dict) -> bytes:
        """
        模拟 GlobalPlatform Secure Channel 内层加密
        生产实现: 使用 EdgeHSM 的硬件绑定安全通道密钥
        """
        # TODO: 替换为真实 GP SCP03 实现
        # 此处使用 EdgeHSM ID 派生密钥（仅 demo 用途）
        demo_key = hashlib.sha256(f"edge-hsm-demo-{edge_hsm_id}".encode()).digest()
        aesgcm = AESGCM(demo_key)
        nonce = os.urandom(12)
        plaintext = json.dumps(payload).encode()
        ciphertext = aesgcm.encrypt(nonce, plaintext, None)
        return nonce + ciphertext

    def _sign(self, data: bytes) -> bytes:
        """
        使用 Vault HSM 内的签名密钥进行 ECDSA 签名
        生产实现: PKCS#11 C_Sign 调用，私钥不离开 HSM
        """
        # TODO: 替换为 HSM PKCS#11 签名
        # Demo: 使用软件密钥模拟
        from cryptography.hazmat.primitives.asymmetric import ec
        demo_key = generate_private_key(SECP256R1())
        signature = demo_key.sign(data, ec.ECDSA(SHA256()))
        return signature


if __name__ == "__main__":
    # Demo: 生成一个测试授权包
    gen = BatchAuthPackageGenerator(vault_signing_key_id="vault-signing-key-001")

    # 模拟工厂 Identity 公钥（实际从 EdgeHSM 激活时颁发的证书中提取）
    from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, NoEncryption, PrivateFormat

    factory_key = generate_private_key(SECP256R1())
    factory_pub_pem = factory_key.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
    ).decode()

    package = gen.generate(
        batch_id="batch-001",
        factory_id="factory-shenzhen-01",
        edge_hsm_id="edge-hsm-sn-12345",
        factory_identity_public_key_pem=factory_pub_pem,
        firmware_url="s3://obis-artifacts/fw-v1.2.3.bin",
        firmware_checksum="sha256:abc123...",
        product_keys=[
            {"key_id": "device-ca-key-001", "key_material": "...", "usage_policy": {"max_uses": 1000}},
            {"key_id": "ota-symmetric-key-001", "key_material": "...", "usage_policy": {"max_uses": 1000}},
        ],
        device_configs={"secure_boot": True, "chip_family": "ESP32-S3"},
        programming_station_package_url="s3://obis-artifacts/ps-pkg-v1.0.zip",
        valid_until=datetime(2026, 6, 30, tzinfo=timezone.utc),
    )

    print("Batch Authorization Package generated:")
    print(f"  Batch ID: {package['header']['batch_id']}")
    print(f"  Target Factory: {package['header']['target_factory_id']}")
    print(f"  Valid Until: {package['header']['valid_until']}")
    print(f"  Package size: {len(str(package))} chars")
    print("  ✅ Product keys protected within inner encrypted layer")
