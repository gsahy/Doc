"""
智能家居场景 — OBIS 配置档案 (Provisioning Profile)
对应白皮书 Section 4.3.1 (Collaborative Digital Asset Configuration)

场景：ESP32-S3 智能插座 / 温控器 / 门锁
- 大批量消费品，每批次数千台
- 需要设备唯一身份证书（用于 MQTT mTLS）
- 需要共享 OTA 密钥（产品级，所有设备共用同一 OTA 通道密钥）
- 需要每设备派生的云通信密钥（隐私保护）
- 安全启动 + Flash 加密
"""

from dataclasses import dataclass, asdict, field
from typing import Literal
import json

# ── 智能家居产品档案 ─────────────────────────────

@dataclass
class SmartHomeProvisioningProfile:
    """
    智能家居设备配置档案
    Resource Manager 在 Product Workspace 中配置此档案
    """

    # ── 产品基础信息 ──────────────────────────────
    product_name: str
    product_sku: str
    chip_family: str = "ESP32-S3"
    firmware_min_version: str = "1.0.0"

    # ── 设备身份证书配置 ──────────────────────────
    # 对应白皮书 Section 6.4 — On-Device Certificate Issuance
    device_cert: dict = field(default_factory=lambda: {
        "key_algorithm": "ECDSA_P256",       # NIST P-256，功耗/安全平衡
        "validity_years": 10,                 # 消费品设计寿命
        "subject_template": {
            "CN": "smarthome-{chip_id}",
            "O": "ACME Smart Home",
            "OU": "consumer-devices",
            "C": "CN",
        },
        # 证书扩展：设备类型标识（用于云端策略路由）
        "extensions": {
            "device_type": None,              # 运行时填充：socket/thermostat/lock
            "product_sku": None,              # 运行时填充
            "firmware_version": None,         # 运行时填充
        },
        # 设备硬件证明（ESP32-S3 支持 eFuse-based HMAC attestation）
        "require_device_attestation": True,
    })

    # ── 对称密钥配置 ──────────────────────────────
    # 对应白皮书 Section 6.5 — Secure Symmetric Key Injection
    symmetric_keys: list = field(default_factory=lambda: [
        {
            "key_id_ref": "smarthome-ota-key",          # Vault 内密钥 ID 引用
            "purpose": "ota",
            "model": "shared_product_key",               # 所有同产品设备共享同一 OTA 密钥
            # 白皮书 Section 6.5: "shared product key: one key per product line"
            "algorithm": "AES_256_GCM",
            "usage": "OTA 固件包解密验证，防止非授权固件",
            "rotation_policy": "annual",                 # 年度轮换
        },
        {
            "key_id_ref": "smarthome-cloud-master-key",
            "purpose": "cloud_communication",
            "model": "per_device_derived",               # 每设备派生唯一密钥
            # 白皮书 Section 6.5: "per-device derived key: master key in EdgeHSM"
            "algorithm": "AES_256_GCM",
            "derivation_params": ["chip_id", "product_sku"],
            "usage": "设备-云端 MQTT payload 加密（GDPR 隐私保护）",
        },
    ])

    # ── 安全配置 ──────────────────────────────────
    security_config: dict = field(default_factory=lambda: {
        # ESP32-S3 安全启动 V2
        "secure_boot": {
            "enabled": True,
            "version": "V2",
            "rsa_key_size": 3072,
            "allow_key_revoke": True,        # 支持固件签名密钥轮换
        },
        # Flash 加密
        "flash_encryption": {
            "enabled": True,
            "mode": "release",               # 生产模式（UART 下载禁用）
        },
        # 调试访问控制
        "jtag_debug": {
            "production_state": "disabled",  # 出厂后禁用 JTAG
            "field_service": "not_supported",# 消费品不支持现场调试
        },
        # Anti-rollback
        "anti_rollback": {
            "enabled": True,
            "efuse_field": "SECURE_VERSION",
        },
    })

    # ── 生产治理参数 ──────────────────────────────
    # 对应白皮书 Section 4.3.2 — Production Governance Policy
    governance: dict = field(default_factory=lambda: {
        "max_quantity_per_batch": 5000,      # 消费品大批次
        "batch_validity_days": 90,            # 季度生产周期
        "version_approval_mode": "manual",   # 需要产品安全团队审批
    })

    # ── 设备管理平台集成 ──────────────────────────
    # 对应白皮书 Section 7.3 — Integration with Device Management
    device_management: dict = field(default_factory=lambda: {
        "platform": "aws_iot",               # AWS IoT Core
        "onboarding_method": "mtls_cert",    # 设备证书作为 MQTT 客户端身份
        "thing_type": "SmartHomeDevice",
        "policy_template": "smarthome-device-policy",
        "shadow_enabled": True,
        "fleet_indexing": True,
    })

    def to_workspace_config(self) -> dict:
        """生成 OBIS Product Workspace 配置 JSON"""
        return {
            "profile": "smart_home",
            "version": "1.0",
            "product": {
                "name": self.product_name,
                "sku": self.product_sku,
                "chipFamily": self.chip_family,
            },
            "digitalAssets": {
                "deviceCertificate": self.device_cert,
                "symmetricKeys": self.symmetric_keys,
                "securityConfig": self.security_config,
            },
            "productionGovernance": self.governance,
            "deviceManagement": self.device_management,
        }


# ── 场景具体实例 ──────────────────────────────────

SMART_PLUG_PROFILE = SmartHomeProvisioningProfile(
    product_name="ACME Smart Plug 16A",
    product_sku="SP-16A-EU-V2",
    chip_family="ESP32-S3",
)

SMART_THERMOSTAT_PROFILE = SmartHomeProvisioningProfile(
    product_name="ACME Smart Thermostat Pro",
    product_sku="TH-PRO-V3",
    chip_family="ESP32-S3",
)

SMART_LOCK_PROFILE = SmartHomeProvisioningProfile(
    product_name="ACME Smart Door Lock",
    product_sku="DL-BLE-V1",
    chip_family="ESP32-S3",
    # 门锁额外需要 BLE 配网密钥
)
SMART_LOCK_PROFILE.symmetric_keys.append({
    "key_id_ref": "smarthome-ble-pairing-key",
    "purpose": "ble_pairing",
    "model": "per_device_derived",
    "algorithm": "AES_128_CCM",             # BLE SMP 标准
    "usage": "蓝牙配网安全通道",
    "derivation_params": ["chip_id", "mac_address"],
})


if __name__ == "__main__":
    print("=== Smart Plug Provisioning Profile ===")
    print(json.dumps(SMART_PLUG_PROFILE.to_workspace_config(), indent=2, ensure_ascii=False))
