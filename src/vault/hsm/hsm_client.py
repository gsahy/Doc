"""
SoftHSM2 客户端 — PKCS#11 接口封装
开发/测试环境 HSM 模拟

生产环境替换路径：
  - AWS CloudHSM:  替换 _pkcs11_lib 路径 + 适配 Cavium HSM 的 PKCS#11 扩展
  - Thales Luna:   替换 _pkcs11_lib 路径 + 使用 LunaPKCS11 provider
  - nCipher nShield: 类似替换

FIPS 140-3 Level 3 合规注意事项（生产）：
  - 只使用 FIPS 批准的算法（ECDSA P-256/384, AES-256-GCM, SHA-256/384）
  - 禁止 RSA < 2048、3DES、MD5、SHA-1（签名）
  - 所有密钥必须 non-extractable（CKA_EXTRACTABLE = FALSE）
"""

import os
import uuid
import hashlib
from typing import Optional
from datetime import datetime, timezone

try:
    import pkcs11
    from pkcs11 import Mechanism, KeyType, Attribute, ObjectClass
    from pkcs11.util.ec import encode_named_curve_parameters
    PKCS11_AVAILABLE = True
except ImportError:
    PKCS11_AVAILABLE = False

# 内存 Mock — 仅用于 unit test 和 CI 无 SoftHSM2 环境
_MOCK_KEY_STORE: dict = {}


class HsmClient:
    """
    PKCS#11 HSM 客户端
    开发: SoftHSM2
    生产: AWS CloudHSM / Thales Luna / nCipher
    """

    def __init__(
        self,
        pkcs11_lib: str = "/usr/lib/softhsm/libsofthsm2.so",
        slot: int = 0,
        pin: str = "1234",
        use_mock: bool = False,
    ):
        self._use_mock = use_mock or not PKCS11_AVAILABLE
        self._slot = slot
        self._pin = pin

        if not self._use_mock:
            lib = pkcs11.lib(pkcs11_lib)
            self._token = lib.get_token(slot_id=slot)
            self._session = self._token.open(user_pin=pin, rw=True)

    # ── 密钥生成 ──────────────────────────────────

    async def generate_key(
        self,
        name: str,
        algorithm: str,
        purpose: str,
        tenant_id: str,
        metadata: dict = {},
    ) -> dict:
        """在 HSM 内生成密钥，返回密钥元数据（不含材料）"""
        key_id = str(uuid.uuid4())

        if self._use_mock:
            _MOCK_KEY_STORE[key_id] = {
                "id": key_id,
                "name": name,
                "algorithm": algorithm,
                "purpose": purpose,
                "tenant_id": tenant_id,
                "state": "active",
                "extractable": False,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "_mock_key_material": os.urandom(32),  # 仅 Mock 内部使用
            }
            return _MOCK_KEY_STORE[key_id]

        # PKCS#11 密钥生成
        if algorithm.startswith("ECDSA"):
            curve = "P-256" if "256" in algorithm else "P-384"
            pub, priv = self._session.generate_keypair(
                KeyType.EC,
                ec_params=encode_named_curve_parameters(curve),
                store=True,
                label=f"{tenant_id}:{name}",
                id=key_id.encode(),
                capabilities={
                    Attribute.SIGN: True,
                    Attribute.VERIFY: True,
                    Attribute.EXTRACTABLE: False,  # 关键：密钥不可导出
                    Attribute.SENSITIVE: True,
                },
            )
        elif algorithm.startswith("AES"):
            key_len = 32 if "256" in algorithm else 16
            priv = self._session.generate_key(
                KeyType.AES,
                key_len * 8,
                store=True,
                label=f"{tenant_id}:{name}",
                id=key_id.encode(),
                capabilities={
                    Attribute.ENCRYPT: True,
                    Attribute.DECRYPT: True,
                    Attribute.EXTRACTABLE: False,
                    Attribute.SENSITIVE: True,
                },
            )
        else:
            raise ValueError(f"Unsupported algorithm: {algorithm}")

        return {
            "id": key_id,
            "name": name,
            "algorithm": algorithm,
            "purpose": purpose,
            "tenant_id": tenant_id,
            "state": "active",
            "extractable": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    async def sign(self, key_id: str, data: bytes) -> bytes:
        """使用 HSM 内密钥签名（私钥不离开 HSM）"""
        if self._use_mock:
            key_entry = _MOCK_KEY_STORE.get(key_id)
            if not key_entry:
                raise ValueError(f"Key not found: {key_id}")
            # Mock: HMAC-SHA256 模拟签名
            import hmac
            return hmac.new(key_entry["_mock_key_material"], data, hashlib.sha256).digest()

        priv = self._session.get_key(
            object_class=ObjectClass.PRIVATE_KEY,
            id=key_id.encode(),
        )
        return priv.sign(data, mechanism=Mechanism.ECDSA_SHA256)

    async def create_key_grant(
        self,
        key_id: str,
        granted_to: str,
        workspace_id: str,
        usage_scopes: list,
        expires_at: Optional[str],
        granted_by: str,
    ) -> dict:
        """创建密钥使用权记录（存储在 DB，非 HSM 内）"""
        grant_id = str(uuid.uuid4())
        # TODO: 持久化到数据库
        return {
            "grantId": grant_id,
            "keyId": key_id,
            "grantedTo": granted_to,
            "workspaceId": workspace_id,
            "usageScopes": usage_scopes,
            "expiresAt": expires_at,
            "grantedBy": granted_by,
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }

    async def revoke_key_grant(self, key_id: str, grant_id: str):
        # TODO: 数据库更新
        pass

    async def update_key_state(self, key_id: str, new_state: str):
        if self._use_mock:
            if key_id in _MOCK_KEY_STORE:
                _MOCK_KEY_STORE[key_id]["state"] = new_state
            return
        # TODO: PKCS#11 CKA_WRAP_WITH_TRUSTED / CKA_UNWRAP_WITH_TRUSTED 等状态管理

    async def list_keys(self, tenant_id: str) -> list:
        if self._use_mock:
            return [
                {k: v for k, v in entry.items() if k != "_mock_key_material"}
                for entry in _MOCK_KEY_STORE.values()
                if entry.get("tenant_id") == tenant_id
            ]
        # TODO: PKCS#11 FindObjects
        return []

    async def import_wrapped_key(
        self, name: str, algorithm: str, wrapped_key_material: str, wrapping_key_id: str
    ) -> dict:
        """Enterprise BYOK: 导入包装密钥"""
        # TODO: 实现 PKCS#11 C_UnwrapKey
        raise NotImplementedError("BYOK import requires PKCS#11 C_UnwrapKey implementation")

    async def verify_key_grant(self, key_id: str, workspace_id: str) -> bool:
        """验证密钥是否已授权给指定 workspace"""
        # TODO: 查询数据库中的 grant 记录
        return True  # Mock: 总是返回 True（demo 用）

    def close(self):
        if not self._use_mock and hasattr(self, "_session"):
            self._session.close()


# ── FastAPI 依赖注入 ──────────────────────────────

_hsm_instance: Optional[HsmClient] = None


def get_hsm_client() -> HsmClient:
    global _hsm_instance
    if _hsm_instance is None:
        use_mock = os.getenv("HSM_PROVIDER", "softhsm") == "mock"
        _hsm_instance = HsmClient(
            pkcs11_lib=os.getenv("PKCS11_LIB", "/usr/lib/softhsm/libsofthsm2.so"),
            slot=int(os.getenv("HSM_SLOT", "0")),
            pin=os.getenv("HSM_PIN", "1234"),
            use_mock=use_mock,
        )
    return _hsm_instance
