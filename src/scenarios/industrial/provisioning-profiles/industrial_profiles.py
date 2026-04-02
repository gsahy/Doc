"""
工业监控 — 设备配置档案
场景：工业传感器 / PLC 接口设备 / 边缘计算节点

工业场景与消费场景的关键差异：
- 更长的设备生命周期（10-20 年），证书有效期更长
- 更严格的安全调试控制（生产线设备需要受控维护窗口）
- 可能需要多证书（设备身份 + SCADA 通信 + OTA）
- 离线时段更长，需要本地缓存和断线续传
- 符合 IEC 62443 工业网络安全标准
"""

from dataclasses import dataclass, field
from typing import ClassVar


@dataclass
class IndustrialSensorProfile:
    """
    工业传感器配置档案
    符合：IEC 62443-4-2（工业设备安全技术要求）
    """
    PROFILE_NAME: ClassVar[str] = "industrial-sensor-v1"
    CHIP_FAMILY: ClassVar[str] = "STM32"

    required_crypto_assets: ClassVar[list[dict]] = [
        {
            "purpose": "device-identity",
            "key_type": "asymmetric",
            "algorithm": "ECDSA_P256",
            "injection_method": "on_device_csr",
            "cert_validity_days": 7300,           # 20 年（工业设备生命周期）
            "cert_subject_template": {
                "CN": "ics-device:{chip_id}",
                "O": "IndustrialCo",
                "OU": "PlantFloor",
            },
        },
        {
            "purpose": "ota",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "shared_product_key",
            "description": "Firmware update authentication key",
        },
        {
            "purpose": "content-protection",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "per_device_derived",
            "description": "Local measurement data encryption",
        },
    ]

    secure_boot_enabled: bool = True
    secure_debug_config: dict = field(default_factory=lambda: {
        "mode": "controlled",                  # 受控调试（不同于消费品的完全关闭）
        "reopen_requires": "maintenance_cert", # 维护证书 + 时间窗口
        "max_debug_session_hours": 8,
        "audit_debug_sessions": True,          # 每次调试会话均记录审计
    })

    # IEC 62443 合规设置
    iec62443_compliance: dict = field(default_factory=lambda: {
        "security_level": "SL2",               # 安全级别 2
        "integrity_checking": "sha256",
        "secure_storage": True,
        "encrypted_comms": True,
        "access_control": "role_based",
    })

    # MQTT 工业配置（通常连接私有 MQTT Broker 在工厂内网）
    mqtt_config: dict = field(default_factory=lambda: {
        "broker_host": "mqtt.factory-internal.local",  # 工厂内网 Broker
        "broker_port": 8883,
        "tls_version": "TLSv1.3",
        "keepalive": 30,                # 工业场景更短心跳（快速检测断线）
        "qos": 1,
        "persistent_session": True,
        "local_cache_on_disconnect": True,  # 断网期间本地缓存遥测数据
        "max_cache_mb": 512,
    })

    # 遥测上报配置
    telemetry_config: dict = field(default_factory=lambda: {
        "report_interval_seconds": 5,       # 工业场景高频采样
        "batch_upload_on_reconnect": True,  # 断线恢复后批量上传缓存数据
        "compress_payload": True,
        "include_sequence_number": True,    # 用于检测数据丢失
    })


@dataclass
class EdgeComputeNodeProfile:
    """
    边缘计算节点配置档案
    运行本地分析逻辑，需要代码完整性保护
    """
    PROFILE_NAME: ClassVar[str] = "industrial-edge-node-v1"
    CHIP_FAMILY: ClassVar[str] = "STM32"  # 或更高算力平台

    required_crypto_assets: ClassVar[list[dict]] = [
        {
            "purpose": "device-identity",
            "key_type": "asymmetric",
            "algorithm": "ECDSA_P256",
            "injection_method": "on_device_csr",
            "cert_validity_days": 7300,
        },
        {
            "purpose": "ota",
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "shared_product_key",
        },
        {
            "purpose": "content-protection",     # 本地分析模型加密
            "key_type": "symmetric",
            "algorithm": "AES_256",
            "injection_method": "per_device_derived",
            "description": "Local analytics model and data encryption",
        },
        {
            "purpose": "secure-debug",           # 远程安全诊断
            "key_type": "asymmetric",
            "algorithm": "ECDSA_P256",
            "injection_method": "on_device_csr",
            "description": "Secure remote debug session authentication",
        },
    ]

    secure_boot_enabled: bool = True
    secure_debug_config: dict = field(default_factory=lambda: {
        "mode": "controlled",
        "reopen_requires": "maintenance_cert",
        "audit_debug_sessions": True,
    })

    # 边缘计算特有：SCADA 集成
    scada_config: dict = field(default_factory=lambda: {
        "protocol": "OPC-UA",                    # 工业标准协议
        "endpoint": "opc.tcp://0.0.0.0:4840",
        "security_mode": "SignAndEncrypt",
        "security_policy": "Basic256Sha256",
        "use_device_cert_for_opcua": True,       # 复用设备身份证书
    })
