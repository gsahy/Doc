"""
智能家居 — 设备配置档案
场景：智能门锁 / 温控器 / 传感器 Hub

配置特点：
- 设备唯一 ECDSA 身份证书（用于云端 mTLS 认证）
- 共享产品 OTA 密钥（所有同型号设备共用，用于验证 OTA 包）
- 每设备派生的内容保护密钥（本地加密存储）
- 安全调试默认关闭（消费者设备）
"""

from dataclasses import dataclass, field
from typing import ClassVar


@dataclass
class SmartHomeLockProfile:
    """
    智能门锁配置档案
    对应 OBIS Product Workspace 中的 DeviceConfig
    """
    PROFILE_NAME: ClassVar[str] = "smart-home-lock-v1"
    CHIP_FAMILY: ClassVar[str] = "ESP32-S3"

    # 密钥需求（Resource Manager 在 Workspace 中引用的 Vault 密钥）
    required_crypto_assets: ClassVar[list[dict]] = [
        {
            "purpose": "device-identity",
            "key_type": "asymmetric",
            "algorithm": "ECDSA_P256",
            "injection_method": "on_device_csr",  # 设备端生成密钥对，CSR 送 EdgeHSM 签名
            "cert_validity_days": 3650,
        },
        {
            "purpose": "ota",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "shared_product_key",  # 同型号设备共享
            "description": "OTA firmware signature verification key",
        },
        {
            "purpose": "content-protection",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "per_device_derived",  # 主密钥 + 设备 ID → 派生唯一密钥
            "description": "Local storage encryption key",
        },
    ]

    # 设备安全配置
    secure_boot_enabled: bool = True
    secure_debug_config: dict = field(default_factory=lambda: {
        "mode": "closed",              # 出厂关闭调试接口
        "reopen_requires": "oem_cert",  # 重新打开需要 OEM 证书（安全调试）
    })

    # 芯片特定设置
    chip_config: dict = field(default_factory=lambda: {
        "flash_encryption": True,
        "nvs_encryption": True,
        "jtag_disabled": True,
        "uart_bootloader_disabled": True,
    })

    # MQTT 连接设置（配置阶段写入设备）
    mqtt_config: dict = field(default_factory=lambda: {
        "broker_host": "iot.yourdomain.com",
        "broker_port": 8883,
        "tls_version": "TLSv1.3",
        "use_device_cert": True,   # 使用配置阶段颁发的设备证书
    })

    # 证书主题模板
    cert_subject_template: dict = field(default_factory=lambda: {
        "CN": "device:{chip_id}",
        "O": "YourBrand",
        "OU": "SmartHome",
        "L": "SmartLock",
    })


@dataclass
class SmartHomeSensorHubProfile:
    """传感器 Hub 配置档案（更轻量，仅设备身份 + OTA）"""
    PROFILE_NAME: ClassVar[str] = "smart-home-sensor-hub-v1"
    CHIP_FAMILY: ClassVar[str] = "ESP32-C3"  # 低功耗型号

    required_crypto_assets: ClassVar[list[dict]] = [
        {
            "purpose": "device-identity",
            "key_type": "asymmetric",
            "algorithm": "ECDSA_P256",
            "injection_method": "on_device_csr",
        },
        {
            "purpose": "ota",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "shared_product_key",
        },
    ]

    secure_boot_enabled: bool = True
    secure_debug_config: dict = field(default_factory=lambda: {"mode": "closed"})

    # 低功耗 MQTT 配置
    mqtt_config: dict = field(default_factory=lambda: {
        "broker_host": "iot.yourdomain.com",
        "broker_port": 8883,
        "tls_version": "TLSv1.3",
        "keepalive": 120,         # 更长的心跳间隔（省电）
        "clean_session": False,   # 持久会话，断线恢复订阅
    })


# ── 快速生成 OBIS Workspace 配置 ──────────────────

def to_workspace_config(profile) -> dict:
    """将配置档案转换为 OBIS Product Workspace 的 DeviceConfig JSON"""
    return {
        "name": profile.PROFILE_NAME,
        "chipFamily": profile.CHIP_FAMILY,
        "secureBootEnabled": profile.secure_boot_enabled,
        "secureDebugConfig": profile.secure_debug_config,
        "customFields": {
            "chipConfig": profile.chip_config if hasattr(profile, "chip_config") else {},
            "mqttConfig": profile.mqtt_config,
            "certSubjectTemplate": profile.cert_subject_template
                if hasattr(profile, "cert_subject_template") else {},
            "requiredCryptoAssets": profile.required_crypto_assets,
        },
    }


if __name__ == "__main__":
    import json
    lock_profile = SmartHomeLockProfile()
    print("Smart Lock Workspace Config:")
    print(json.dumps(to_workspace_config(lock_profile), indent=2))
