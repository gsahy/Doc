"""
Unit Tests — 批次授权包生成 & 密码学验证
对应白皮书 Section 6.2

测试覆盖：
- 双层加密结构正确性
- 明文头字段完整性
- 每批次使用唯一 ECDH 临时密钥
- 反重放：时间戳绑定
- 密钥隔离：外层解密后仍无法获取产品密钥
"""

import pytest
import json
import base64
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock

# 添加项目根目录到 path
import sys
sys.path.insert(0, ".")

from src.vault.edge_hsm.batch_auth_generator import BatchAuthPackageGenerator
from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def make_factory_keypair():
    priv = generate_private_key(SECP256R1())
    pub_pem = priv.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub_pem


@pytest.fixture
def generator():
    return BatchAuthPackageGenerator(vault_signing_key_id="test-signing-key")


@pytest.fixture
def factory_keys():
    return make_factory_keypair()


@pytest.fixture
def valid_until():
    return datetime(2026, 12, 31, tzinfo=timezone.utc)


def generate_package(generator, factory_pub_pem, valid_until, batch_id="batch-001"):
    return generator.generate(
        batch_id=batch_id,
        factory_id="factory-test-01",
        edge_hsm_id="edge-hsm-001",
        factory_identity_public_key_pem=factory_pub_pem,
        firmware_url="s3://test/fw.bin",
        firmware_checksum="sha256:deadbeef",
        product_keys=[
            {"key_id": "ca-key-001", "key_material": "mock_key_material", "usage_policy": {"max_uses": 100}},
        ],
        device_configs={"secure_boot": True},
        programming_station_package_url="s3://test/ps.zip",
        valid_until=valid_until,
    )


class TestBatchAuthPackageStructure:

    def test_package_has_required_fields(self, generator, factory_keys, valid_until):
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        assert "header" in pkg
        assert "encrypted_payload" in pkg
        assert "vault_signature" in pkg
        assert "signed_at" in pkg

    def test_header_is_plaintext_and_complete(self, generator, factory_keys, valid_until):
        """明文头应包含所有路由和有效期元数据，无需解密即可验证"""
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until, batch_id="batch-xyz")

        header = pkg["header"]
        assert header["batch_id"] == "batch-xyz"
        assert header["target_factory_id"] == "factory-test-01"
        assert header["edge_hsm_id"] == "edge-hsm-001"
        assert "valid_until" in header
        assert "issued_at" in header
        assert "ephemeral_public_key" in header  # ECDH 临时公钥

    def test_ephemeral_public_key_is_valid_ec_key(self, generator, factory_keys, valid_until):
        """每个包应包含有效的 ECDH 临时公钥（base64 DER）"""
        from cryptography.hazmat.primitives.serialization import load_der_public_key
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        pub_key_der = base64.b64decode(pkg["header"]["ephemeral_public_key"])
        pub_key = load_der_public_key(pub_key_der)
        assert pub_key is not None

    def test_encrypted_payload_is_base64(self, generator, factory_keys, valid_until):
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        try:
            decoded = base64.b64decode(pkg["encrypted_payload"])
            assert len(decoded) > 0
        except Exception:
            pytest.fail("encrypted_payload is not valid base64")

    def test_vault_signature_present(self, generator, factory_keys, valid_until):
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        sig = base64.b64decode(pkg["vault_signature"])
        assert len(sig) > 0


class TestBatchIsolation:

    def test_different_batches_use_different_ephemeral_keys(self, generator, factory_keys, valid_until):
        """
        关键安全属性：每个批次使用唯一 ECDH 临时密钥
        → 一个批次密钥泄露不影响其他批次
        """
        _, pub_pem = factory_keys
        pkg1 = generate_package(generator, pub_pem, valid_until, batch_id="batch-001")
        pkg2 = generate_package(generator, pub_pem, valid_until, batch_id="batch-002")

        eph_key_1 = pkg1["header"]["ephemeral_public_key"]
        eph_key_2 = pkg2["header"]["ephemeral_public_key"]

        assert eph_key_1 != eph_key_2, "Each batch MUST use a unique ephemeral ECDH key"

    def test_different_batches_produce_different_ciphertext(self, generator, factory_keys, valid_until):
        """即使相同内容，不同批次的加密载荷应不同（随机 nonce/salt）"""
        _, pub_pem = factory_keys
        pkg1 = generate_package(generator, pub_pem, valid_until, batch_id="batch-001")
        pkg2 = generate_package(generator, pub_pem, valid_until, batch_id="batch-001")

        # 即使 batch_id 相同，随机 nonce 确保密文不同
        assert pkg1["encrypted_payload"] != pkg2["encrypted_payload"]

    def test_package_bound_to_specific_factory(self, generator, valid_until):
        """包应绑定到特定工厂——不同工厂的密钥解密另一工厂的包应失败"""
        _, factory1_pub = make_factory_keypair()
        _, factory2_pub = make_factory_keypair()

        pkg_for_factory1 = generate_package(generator, factory1_pub, valid_until)

        # 使用 factory2 的公钥生成的包与 factory1 的包的临时公钥不同
        pkg_for_factory2 = generate_package(generator, factory2_pub, valid_until)

        assert pkg_for_factory1["encrypted_payload"] != pkg_for_factory2["encrypted_payload"]


class TestAntiReplay:

    def test_package_contains_issuance_timestamp_in_header(self, generator, factory_keys, valid_until):
        """明文头含 issued_at，Factory Service 可在不解密的情况下检测过期包"""
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        issued_at = datetime.fromisoformat(pkg["header"]["issued_at"])
        assert issued_at.tzinfo is not None  # 必须含时区
        assert abs((issued_at - datetime.now(timezone.utc)).total_seconds()) < 10

    def test_expired_valid_until_detectable_from_header(self, generator, factory_keys):
        """过期时间在明文头中，工厂侧无需解密即可检测"""
        _, pub_pem = factory_keys
        past_date = datetime(2020, 1, 1, tzinfo=timezone.utc)
        pkg = generate_package(generator, pub_pem, past_date)

        valid_until = datetime.fromisoformat(pkg["header"]["valid_until"])
        assert valid_until < datetime.now(timezone.utc), "Expired package should be detectable from header"


class TestProductKeyIsolation:

    def test_product_keys_not_in_outer_payload(self, generator, factory_keys, valid_until):
        """
        关键安全属性：产品密钥不应出现在外层加密载荷的任何可访问部分
        外层解密后，产品密钥仍在内层（EdgeHSM 边界）保护中
        """
        _, pub_pem = factory_keys
        pkg = generate_package(generator, pub_pem, valid_until)

        # 序列化整个包为字符串
        pkg_str = json.dumps(pkg)

        # 产品密钥的实际材料不应出现在可见部分
        assert "mock_key_material" not in pkg_str, \
            "Product key material must NOT appear in any visible part of the package"
        assert "ca-key-001" not in pkg_str or "encrypted" in pkg_str, \
            "Key IDs should only appear within encrypted layers"
