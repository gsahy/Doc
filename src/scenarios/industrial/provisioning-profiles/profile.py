"""
工业监控场景 — OBIS 配置档案 (Provisioning Profile)
对应白皮书 Section 4.3.1

场景：工业传感器节点 / 工业网关 / PLC 接口设备
- 中等批量（每产线数十~数百台）
- IEC 62443 安全等级 SL2（高可用 + 完整性保护）
- 设备唯一身份 + 端到端加密现场数据
- 支持 Modbus/OPC-UA 协议桥接
- 现场服务调试（secure debug 可控开放）
- 严格审计（每条操作记录需签名）
"""

from dataclasses import dataclass, asdict, field
from typing import Literal
import json


@dataclass
class IndustrialProvisioningProfile:
    """
    工业监控设备配置档案
    安全要求高于消费品（IEC 62443 SL2）
    """

    product_name: str
    product_sku: str
    asset_class: str         # sensor_node / gateway / hmi / plc_interface
    chip_family: str = "STM32"
    plant_id: str = ""       # 工厂/产线标识（生产时填充）

    # ── 设备身份证书（增强版）────────────────────
    device_cert: dict = field(default_factory=lambda: {
        "key_algorithm": "ECDSA_P384",       # P-384：更高安全强度（工业场景）
        "validity_years": 5,                  # 5 年，需定期轮换（合规要求）
        "subject_template": {
            "CN": "industrial-{asset_id}",
            "O": "ACME Industrial",
            "OU": "ot-devices",              # OT（运营技术）设备标识
            "L": "{plant_id}",               # 工厂/产线位置
            "C": "CN",
        },
        # 工业设备扩展属性（X.509 Custom OID）
        "extensions": {
            "asset_tag": None,               # 资产编号（ERP/CMDB）
            "safety_class": "SL2",           # IEC 62443 安全等级
            "device_class": None,            # sensor / actuator / gateway
            "plant_zone": None,              # 工厂区域（Purdue 模型层级）
            "maintenance_expiry": None,      # 下次预防性维护日期
        },
        # 工业设备通常部署在隔离网络，不要求硬件证明
        "require_device_attestation": False,
        # 证书轮换提醒：提前 90 天
        "renewal_reminder_days": 90,
    })

    # ── 对称密钥（工业场景多密钥用途）──────────
    symmetric_keys: list = field(default_factory=lambda: [
        {
            "key_id_ref": "industrial-field-data-key",
            "purpose": "field_data_encryption",
            "model": "per_device_derived",       # 每设备唯一密钥（端到端加密）
            "algorithm": "AES_256_GCM",
            "derivation_params": ["chip_id", "asset_tag", "plant_id"],
            "usage": "现场传感器数据端到端加密（防止中间人窃听生产数据）",
        },
        {
            "key_id_ref": "industrial-scada-key",
            "purpose": "scada_channel",
            "model": "per_device_derived",       # SCADA 通道独立密钥
            "algorithm": "AES_256_GCM",
            "derivation_params": ["chip_id", "plant_id"],
            "usage": "SCADA/DCS 控制指令通道加密",
        },
        {
            "key_id_ref": "industrial-local-storage-key",
            "purpose": "local_storage",
            "model": "per_device_derived",       # 本地存储加密（离线场景）
            "algorithm": "AES_256_CBC",
            "derivation_params": ["chip_id"],
            "usage": "设备本地日志/缓存数据加密（断网场景数据保护）",
        },
        {
            "key_id_ref": "industrial-ota-key",
            "purpose": "ota",
            "model": "per_device_derived",       # 工业 OTA：每设备独立密钥（更高安全级别）
            "algorithm": "AES_256_GCM",
            "usage": "固件 OTA 更新包加密（维护窗口内手动触发）",
        },
    ])

    # ── 安全配置（工业增强）──────────────────────
    security_config: dict = field(default_factory=lambda: {
        "secure_boot": {
            "enabled": True,
            "dual_bank": True,              # 双 Bank 安全回滚（工业可用性要求）
            "signature_algorithm": "ECDSA_P384",
            "key_revocation": True,
        },
        "flash_encryption": {
            "enabled": True,
            "mode": "release",
        },
        "jtag_debug": {
            "production_state": "locked",   # 出厂锁定
            # 工业场景支持现场服务调试（消费品不支持）
            # 白皮书 Section 1.1: Operational Flexibility — secure debug re-opening
            "field_service": {
                "enabled": True,
                "auth_method": "challenge_response",   # 挑战-响应，需要 OBIS Vault 授权
                "session_duration_hours": 4,           # 调试会话限时
                "audit_required": True,                # 每次调试记录审计日志
            },
        },
        "tamper_detection": {
            "enabled": True,
            "triggers": ["case_open", "voltage_glitch", "temperature_extreme"],
            "response": "wipe_keys",        # 篡改检测后擦除密钥
        },
        "audit_log": {
            "local_signing": True,          # 本地审计日志用设备密钥签名
            "tamper_evident": True,
            "retention_days": 365,          # IEC 62443 要求 1 年留存
            "upload_interval_minutes": 5,
        },
        "anti_rollback": {
            "enabled": True,
            "hardware_counter": True,       # 硬件单调计数器（防回滚攻击）
        },
        "watchdog": {
            "enabled": True,
            "timeout_seconds": 30,
            "action": "reboot",
        },
    })

    # ── 通信协议配置 ──────────────────────────────
    protocols: dict = field(default_factory=lambda: {
        "primary": "mqtt5",                 # MQTT 5.0 over TLS 1.3（云端通信）
        "fieldbus": "modbus_rtu",           # Modbus RTU（本地现场总线）
        "management": "opcua",              # OPC-UA（SCADA 集成）
        "mqtt_qos": 2,                      # Exactly-once（工业数据不允许丢失）
        "heartbeat_interval_seconds": 10,   # 心跳间隔（比消费品更频繁）
        "reconnect_backoff_max_seconds": 60,
    })

    # ── 生产治理（工业：小批次严格管控）──────────
    governance: dict = field(default_factory=lambda: {
        "max_quantity_per_batch": 200,      # 工业产品批次小
        "batch_validity_days": 30,
        "version_approval_mode": "manual",  # 必须人工审批（安全关键系统）
        "require_production_order": True,   # 必须关联 ERP 工单
    })

    def to_workspace_config(self) -> dict:
        return {
            "profile": "industrial",
            "version": "1.0",
            "compliance": ["IEC_62443_SL2", "ISO_27001"],
            "product": {
                "name": self.product_name,
                "sku": self.product_sku,
                "assetClass": self.asset_class,
                "chipFamily": self.chip_family,
            },
            "digitalAssets": {
                "deviceCertificate": self.device_cert,
                "symmetricKeys": self.symmetric_keys,
                "securityConfig": self.security_config,
                "protocols": self.protocols,
            },
            "productionGovernance": self.governance,
        }


# ── 工业产品实例 ──────────────────────────────────

INDUSTRIAL_SENSOR_PROFILE = IndustrialProvisioningProfile(
    product_name="ACME Industrial Sensor Node S200",
    product_sku="IS-S200-RS485",
    asset_class="sensor_node",
    chip_family="STM32",
)

INDUSTRIAL_GATEWAY_PROFILE = IndustrialProvisioningProfile(
    product_name="ACME Industrial Edge Gateway G500",
    product_sku="IG-G500-4G",
    asset_class="gateway",
    chip_family="ESP32-S3",   # 工业网关可用 ESP32-S3
)
# 网关额外需要 VPN 通道密钥
INDUSTRIAL_GATEWAY_PROFILE.symmetric_keys.append({
    "key_id_ref": "industrial-vpn-key",
    "purpose": "vpn_tunnel",
    "model": "per_device_derived",
    "algorithm": "AES_256_GCM",
    "usage": "工业 VPN 隧道加密（MQTT over VPN）",
    "derivation_params": ["chip_id", "plant_id"],
})

INDUSTRIAL_HMI_PROFILE = IndustrialProvisioningProfile(
    product_name="ACME HMI Terminal H100",
    product_sku="HMI-H100-10IN",
    asset_class="hmi",
    chip_family="STM32",
)


if __name__ == "__main__":
    print("=== Industrial Sensor Provisioning Profile ===")
    print(json.dumps(INDUSTRIAL_SENSOR_PROFILE.to_workspace_config(), indent=2, ensure_ascii=False))
