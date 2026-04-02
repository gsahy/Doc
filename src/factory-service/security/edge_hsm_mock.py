"""
EdgeHSM 模拟客户端（工厂侧）
对应白皮书 Section 4.4.3 — EdgeHSM: Authorization-Bound Local Execution

生产实现：通过 USB 或安全串口与物理 EdgeHSM 通信
开发/测试：软件模拟（保持接口一致）

关键属性（EdgeHSM 硬件保证）：
- 产品密钥永不离开 EdgeHSM 硬件边界
- 基于使用策略的密钥访问控制（最大使用次数、有效期）
- 反重放：硬件单调计数器（不可重置）
- 物理篡改检测：触发自动密钥擦除
- 批次终止时不可逆密钥销毁
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger(__name__)


@dataclass
class KeyUsagePolicy:
    max_uses: int
    valid_until: float       # Unix timestamp
    allowed_operations: list[str] = field(default_factory=lambda: ["sign", "derive", "encrypt"])


@dataclass
class BatchKeyRecord:
    batch_id: str
    key_id: str
    purpose: str
    policy: KeyUsagePolicy
    use_count: int = 0
    _mock_key_material: bytes = field(default_factory=lambda: os.urandom(32), repr=False)


class EdgeHsmClient:
    """
    EdgeHSM 客户端接口
    Factory Service 通过此接口执行所有密码学操作

    设计原则：
    - Factory Service 调用此接口执行操作
    - 密钥材料永远不离开 EdgeHSM（此客户端不返回原始密钥）
    - 所有操作受 usage policy 约束
    """

    def __init__(self, socket_path: str = "/dev/ttyUSB0", mock: bool = False):
        self.socket_path = socket_path
        self.mock = mock or socket_path == "mock"
        # Mock 状态存储（生产实现在 EdgeHSM 固件内）
        self._batch_keys: dict[str, dict[str, BatchKeyRecord]] = {}
        self._monotonic_counter: int = 0    # 反重放：不可重置
        self._last_issuance_timestamps: dict[str, str] = {}
        self._batch_credentials: dict[str, bytes] = {}

    # ── 批次密钥导入（Section 6.2 Path B）──────────

    async def import_encrypted_keys(self, batch_id: str, inner_encrypted_keys: str) -> dict:
        """
        解密并导入内层加密的产品密钥
        此操作在 EdgeHSM 硬件边界内执行

        生产实现：
        1. 接收 GlobalPlatform Secure Channel 加密的密钥包
        2. 在 SE 芯片内使用硬件绑定密钥解密
        3. 将解密后的密钥存入 SE 安全存储
        4. 验证并记录 issuance_timestamp（反重放）
        5. 更新硬件单调计数器
        """
        self._monotonic_counter += 1
        log.info(f"[EdgeHSM] Importing keys for batch {batch_id} (counter={self._monotonic_counter})")

        if self.mock:
            # Mock 解密（生产用 GlobalPlatform SCP03）
            import base64
            try:
                inner_data = json.loads(base64.b64decode(inner_encrypted_keys[12:]).decode())
            except Exception:
                inner_data = {"product_keys": [], "issuance_timestamp": str(time.time())}

            # 验证 issuance_timestamp 防重放
            issuance_ts = inner_data.get("issuance_timestamp", "")
            if batch_id in self._last_issuance_timestamps:
                if self._last_issuance_timestamps[batch_id] == issuance_ts:
                    raise ValueError(f"[EdgeHSM] REPLAY DETECTED for batch {batch_id}")

            self._last_issuance_timestamps[batch_id] = issuance_ts

            # 导入密钥（仅存元数据，mock 中存模拟材料）
            self._batch_keys[batch_id] = {}
            for key_spec in inner_data.get("product_keys", []):
                record = BatchKeyRecord(
                    batch_id=batch_id,
                    key_id=key_spec.get("key_id", f"key-{os.urandom(4).hex()}"),
                    purpose=key_spec.get("purpose", "unknown"),
                    policy=KeyUsagePolicy(
                        max_uses=key_spec.get("usage_policy", {}).get("max_uses", 1000),
                        valid_until=time.time() + 86400 * 30,
                    ),
                )
                self._batch_keys[batch_id][record.key_id] = record

            # 提取 per-batch 访问凭证
            edge_credential = inner_data.get("usage_access_credential", "")
            if edge_credential:
                import base64 as b64
                self._batch_credentials[batch_id] = b64.b64decode(edge_credential)

        return {
            "status": "imported",
            "batchId": batch_id,
            "keyCount": len(self._batch_keys.get(batch_id, {})),
            "monotonicCounter": self._monotonic_counter,
        }

    # ── 批次访问认证（Section 6.2 Per-Batch Access）

    async def authenticate_batch_access(self, batch_id: str, credential: bytes) -> bool:
        """
        per-batch 访问认证
        Factory Service 必须在首次使用密钥前完成此认证

        生产实现：challenge-response 认证，连续失败触发渐进锁定
        """
        stored = self._batch_credentials.get(batch_id)
        if not stored:
            log.error(f"[EdgeHSM] No credential found for batch {batch_id}")
            return False

        # 使用常量时间比较防止时序攻击
        result = hmac.compare_digest(stored[:32], credential[:32])
        if not result:
            log.warning(f"[EdgeHSM] Batch access authentication FAILED for {batch_id}")
        return result

    # ── 证书签名（Section 6.4）──────────────────────

    async def sign_device_csr(
        self,
        batch_id: str,
        csr_pem: str,
        ca_key_id: str,
        validity_days: int = 3650,
        attestation_signature: Optional[str] = None,
        chip_cert_pem: Optional[str] = None,
    ) -> dict:
        """
        在 EdgeHSM 内使用授权 CA 密钥签发设备证书

        流程（生产）：
        1. 验证 CSR 格式和完整性
        2. 如有 attestation，验证设备硬件真实性
        3. 检查 CA 密钥使用策略（次数、有效期）
        4. 在 EdgeHSM 内执行签名（私钥不离开 SE）
        5. 更新使用计数
        6. 返回签名好的证书
        """
        key_record = self._get_key_record(batch_id, ca_key_id)
        self._check_policy(key_record, "sign")

        # 可选：验证设备硬件证明
        attestation_verified = False
        if attestation_signature and chip_cert_pem:
            attestation_verified = await self._verify_attestation(
                csr_pem, attestation_signature, chip_cert_pem
            )
            if not attestation_verified:
                raise ValueError("Device hardware attestation verification failed")

        # Mock 证书生成（生产：EdgeHSM 内 PKCS#11 签名）
        from cryptography import x509
        from cryptography.x509.oid import NameOID
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1
        import datetime

        # 解析 CSR
        csr = x509.load_pem_x509_csr(csr_pem.encode())

        # 用 mock CA 密钥签名（生产中是 EdgeHSM 内的授权 CA 密钥）
        ca_key = generate_private_key(SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)

        cert = (
            x509.CertificateBuilder()
            .subject_name(csr.subject)
            .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "OBIS Demo CA")]))
            .public_key(csr.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(now + datetime.timedelta(days=validity_days))
            .sign(ca_key, hashes.SHA256())
        )

        cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
        thumbprint = hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()

        key_record.use_count += 1
        log.info(
            f"[EdgeHSM] Certificate issued for batch {batch_id} "
            f"(use {key_record.use_count}/{key_record.policy.max_uses})"
        )

        return {
            "certificatePem": cert_pem,
            "thumbprint": thumbprint,
            "validFrom": now.isoformat(),
            "validUntil": (now + datetime.timedelta(days=validity_days)).isoformat(),
            "attestationVerified": attestation_verified,
            "edgeHsmSigned": True,
        }

    # ── 对称密钥注入（Section 6.5）─────────────────

    async def prepare_symmetric_key_injection(
        self,
        batch_id: str,
        device_id: str,
        device_ecdh_public_key: str,
        key_purpose: str = "ota",
    ) -> dict:
        """
        准备对称密钥注入载荷
        使用设备 ECDH 公钥建立安全通道，加密产品对称密钥

        生产实现：
        - EdgeHSM 执行 ECDH 密钥协商
        - 派生会话密钥（HKDF）
        - 用会话密钥加密产品密钥
        - Programming Station 仅传递加密载荷（看不到明文）
        """
        from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1, ECDH
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        import base64

        # EdgeHSM 生成临时 ECDH 密钥对
        hsm_ecdh_priv = generate_private_key(SECP256R1())
        hsm_ecdh_pub_bytes = hsm_ecdh_priv.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )

        # 加载设备的 ECDH 公钥
        device_pub_der = base64.b64decode(device_ecdh_public_key)
        device_pub = serialization.load_der_public_key(device_pub_der)

        # ECDH 密钥协商
        shared_secret = hsm_ecdh_priv.exchange(ECDH(), device_pub)
        session_key = HKDF(
            algorithm=hashes.SHA256(), length=32,
            salt=None, info=b"obis-sym-key-inject-v1"
        ).derive(shared_secret)

        # 获取产品对称密钥（EdgeHSM 内部，此处 mock）
        batch_keys = self._batch_keys.get(batch_id, {})
        product_key = None
        for rec in batch_keys.values():
            if rec.purpose == key_purpose:
                product_key = rec._mock_key_material
                break
        if not product_key:
            product_key = os.urandom(32)  # Fallback mock

        # 用会话密钥加密产品密钥
        aesgcm = AESGCM(session_key)
        nonce = os.urandom(12)
        encrypted_key = aesgcm.encrypt(nonce, product_key, device_id.encode())

        return {
            "hsmEcdhPublicKey": base64.b64encode(hsm_ecdh_pub_bytes).decode(),
            "encryptedPayload": base64.b64encode(nonce + encrypted_key).decode(),
            "keyPurpose": key_purpose,
            # Programming Station 转发此载荷给设备，无法获取明文
        }

    # ── 密钥销毁（Section 6.6）─────────────────────

    async def destroy_batch_keys(self, batch_id: str, trigger: str) -> dict:
        """
        不可逆销毁批次所有密钥
        对应白皮书 Section 6.6: Key Lifecycle Termination

        触发条件：批次完成 / 过期 / 撤销 / 数量耗尽
        销毁内容：产品密钥 + 访问凭证 + 使用策略
        保留内容：issuance_timestamp（后续防重放）
        """
        key_count = len(self._batch_keys.get(batch_id, {}))

        # 安全擦除（生产：SE 芯片内置密钥擦除命令）
        if batch_id in self._batch_keys:
            # 覆写后删除（防止内存残留）
            for record in self._batch_keys[batch_id].values():
                record._mock_key_material = b"\x00" * len(record._mock_key_material)
            del self._batch_keys[batch_id]

        if batch_id in self._batch_credentials:
            del self._batch_credentials[batch_id]

        # issuance_timestamp 保留（防重放需要）
        log.info(
            f"[EdgeHSM] Batch {batch_id} keys DESTROYED "
            f"(trigger={trigger}, count={key_count})"
        )

        return {
            "batchId": batch_id,
            "trigger": trigger,
            "keysDestroyed": key_count,
            "issuanceTimestampRetained": True,   # 防重放继续有效
            "irreversible": True,
        }

    # ── 内部辅助 ──────────────────────────────────

    def _get_key_record(self, batch_id: str, key_id: str) -> BatchKeyRecord:
        batch = self._batch_keys.get(batch_id)
        if not batch:
            raise ValueError(f"Batch {batch_id} not found or keys not imported")
        # 如果 key_id 不存在，尝试按 purpose 查找（CA 密钥）
        record = batch.get(key_id)
        if not record:
            for r in batch.values():
                if r.purpose in ("device-identity", "device-identity-ca"):
                    return r
            raise ValueError(f"Key {key_id} not found in batch {batch_id}")
        return record

    def _check_policy(self, record: BatchKeyRecord, operation: str):
        """检查 usage policy（EdgeHSM 硬件强制执行）"""
        if operation not in record.policy.allowed_operations:
            raise PermissionError(
                f"Operation '{operation}' not allowed for key {record.key_id}"
            )
        if record.use_count >= record.policy.max_uses:
            raise PermissionError(
                f"Key {record.key_id} usage limit reached "
                f"({record.use_count}/{record.policy.max_uses})"
            )
        if time.time() > record.policy.valid_until:
            raise PermissionError(f"Key {record.key_id} has expired")

    async def _verify_attestation(
        self, csr_pem: str, attestation_sig: str, chip_cert_pem: str
    ) -> bool:
        """验证设备硬件证明签名"""
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec
            import base64

            chip_cert = x509.load_pem_x509_certificate(chip_cert_pem.encode())
            sig_bytes = base64.b64decode(attestation_sig)
            chip_cert.public_key().verify(sig_bytes, csr_pem.encode(), ec.ECDSA(hashes.SHA256()))
            return True
        except Exception:
            return False
