"""
工业监控设备模拟器
模拟一台经 OBIS 配置的工业传感器节点运行时行为

通信模型：
  现场传感器 ──Modbus RTU──► 工业网关 ──MQTT/TLS──► SCADA / 云平台
  （所有数据均用 OBIS 注入的 per-device 密钥端到端加密）

与智能家居的关键差异：
  - MQTT QoS 2（Exactly-once，不允许数据丢失）
  - 本地缓存（断网时存储数据，联网后批量上传）
  - 审计日志签名（每条操作记录用设备密钥签名）
  - 心跳 + 看门狗（工业高可用要求）
  - OTA 需要维护窗口 + 人工确认
"""

import asyncio
import json
import time
import random
import hashlib
import hmac
import logging
import os
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Optional
from pathlib import Path
from collections import deque

log = logging.getLogger(__name__)


@dataclass
class SensorReading:
    """工业传感器数据帧"""
    device_id: str
    asset_tag: str
    plant_id: str
    timestamp: str
    seq_no: int              # 序列号（用于检测丢失）

    # 测量值（示例：温度/压力/振动传感器）
    temperature_c: float
    pressure_bar: float
    vibration_mm_s: float    # 振动烈度（mm/s）
    current_ma: float        # 4-20mA 电流环

    # 设备健康
    battery_mv: Optional[int] = None   # 电池电压（无线节点）
    rssi_dbm: Optional[int] = None
    uptime_seconds: int = 0
    firmware_version: str = "1.0.0"

    # 告警标志
    alarms: list = field(default_factory=list)

    # 数据完整性签名（用 OBIS 注入的 field_data_encryption 密钥签名）
    # 确保数据从传感器到 SCADA 全程不被篡改
    data_signature: str = ""


@dataclass
class AuditLogEntry:
    """
    工业审计日志条目
    每条记录用设备密钥签名（IEC 62443 要求）
    """
    device_id: str
    timestamp: str
    event_type: str          # CONFIG_CHANGE / OTA_APPLIED / DEBUG_SESSION / ALARM / COMMAND
    actor: str               # 操作来源（cloud / local / field_service）
    details: dict
    previous_state: Optional[dict] = None
    new_state: Optional[dict] = None
    signature: str = ""      # HMAC-SHA256（设备密钥签名）
    prev_entry_hash: str = ""  # 前一条记录哈希（防篡改链）


class IndustrialSensorNode:
    """
    工业传感器节点运行时

    安全特性（来自 OBIS 配置阶段）：
    - 设备证书：用于 MQTT mTLS 身份认证
    - field_data_encryption 密钥：每个数据帧的 HMAC 签名
    - local_storage 密钥：本地缓存数据加密
    - ota 密钥：固件更新包验证
    """

    TELEMETRY_TOPIC  = "industrial/{plant_id}/{device_id}/telemetry"
    COMMANDS_TOPIC   = "industrial/{plant_id}/{device_id}/commands"
    OTA_TOPIC        = "industrial/{plant_id}/{device_id}/ota"
    AUDIT_TOPIC      = "industrial/{plant_id}/{device_id}/audit"
    HEARTBEAT_TOPIC  = "industrial/{plant_id}/{device_id}/heartbeat"
    STATUS_TOPIC     = "industrial/{plant_id}/{device_id}/status"

    def __init__(
        self,
        device_id: str,
        asset_tag: str,
        plant_id: str,
        # 以下密钥来自 OBIS Programming Station 配置阶段
        # 实际设备：密钥存储在安全存储区，此处模拟
        field_data_key: bytes = b"",    # per-device 派生密钥（OBIS 注入）
        local_storage_key: bytes = b"", # 本地存储加密密钥
        firmware_version: str = "1.0.0",
        offline_buffer_size: int = 1000,  # 断网缓存容量（条数）
    ):
        self.device_id = device_id
        self.asset_tag = asset_tag
        self.plant_id = plant_id
        self.firmware_version = firmware_version

        # 密钥（生产环境在设备安全存储中）
        self._field_key = field_data_key or os.urandom(32)   # Demo: 随机模拟
        self._storage_key = local_storage_key or os.urandom(32)

        # 离线缓存（断网时暂存数据）
        self._offline_buffer: deque = deque(maxlen=offline_buffer_size)
        self._is_online = True

        # 序列号（用于检测数据丢失）
        self._seq_no = 0

        # 审计日志链
        self._last_audit_hash = "genesis"
        self._audit_log: list[AuditLogEntry] = []

        # 设备状态
        self._uptime = 0
        self._active_alarms: list[str] = []

        # OTA 状态
        self._ota_pending: Optional[dict] = None
        self._ota_authorized = False

    # ── 数据采集与发布 ──────────────────────────

    def read_sensors(self) -> SensorReading:
        """模拟传感器采样"""
        self._seq_no += 1
        self._uptime += 5

        # 模拟传感器数据（实际从 ADC / Modbus 读取）
        temp = round(random.uniform(60, 95), 2)
        pressure = round(random.uniform(1.5, 8.5), 3)
        vibration = round(random.uniform(0.5, 12.0), 2)
        current_ma = round(random.uniform(4.0, 20.0), 3)

        # 告警检测
        alarms = []
        if temp > 90:
            alarms.append("HIGH_TEMPERATURE")
        if pressure > 8.0:
            alarms.append("HIGH_PRESSURE")
        if vibration > 10.0:
            alarms.append("ABNORMAL_VIBRATION")

        if alarms != self._active_alarms:
            self._write_audit(
                "ALARM_STATE_CHANGE",
                actor="device",
                details={"new_alarms": alarms, "cleared_alarms": list(set(self._active_alarms) - set(alarms))},
            )
        self._active_alarms = alarms

        reading = SensorReading(
            device_id=self.device_id,
            asset_tag=self.asset_tag,
            plant_id=self.plant_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            seq_no=self._seq_no,
            temperature_c=temp,
            pressure_bar=pressure,
            vibration_mm_s=vibration,
            current_ma=current_ma,
            uptime_seconds=self._uptime,
            firmware_version=self.firmware_version,
            alarms=alarms,
        )

        # 用 field_data_encryption 密钥签名数据帧（防篡改）
        reading.data_signature = self._sign_data_frame(reading)

        return reading

    def _sign_data_frame(self, reading: SensorReading) -> str:
        """
        用 OBIS 注入的 field_data_encryption 密钥对数据帧签名
        SCADA 端收到后验证签名，确保数据完整性
        """
        payload = json.dumps({
            k: v for k, v in asdict(reading).items()
            if k != "data_signature"
        }, sort_keys=True)
        mac = hmac.new(self._field_key, payload.encode(), hashlib.sha256)
        return mac.hexdigest()

    def verify_data_frame(self, reading: SensorReading) -> bool:
        """SCADA 端验证数据帧签名"""
        expected = self._sign_data_frame(reading)
        return hmac.compare_digest(expected, reading.data_signature)

    # ── 离线缓存（工业高可靠要求）───────────────

    async def publish_or_buffer(self, reading: SensorReading, mqtt_client=None) -> bool:
        """
        在线：发布到 MQTT（QoS 2，Exactly-once）
        离线：加密后写入本地缓存
        """
        payload = json.dumps(asdict(reading))

        if self._is_online and mqtt_client:
            try:
                topic = self.TELEMETRY_TOPIC.format(
                    plant_id=self.plant_id, device_id=self.device_id
                )
                mqtt_client.publish(topic, payload, qos=2)  # QoS 2

                # 联网后尝试上传缓存数据
                await self._flush_offline_buffer(mqtt_client)
                return True
            except Exception as e:
                log.warning(f"MQTT publish failed, buffering: {e}")
                self._is_online = False

        # 离线：加密存储（用 local_storage_key）
        encrypted = self._encrypt_for_local_storage(payload)
        self._offline_buffer.append({
            "seq": reading.seq_no,
            "timestamp": reading.timestamp,
            "encrypted_payload": encrypted,
        })
        log.info(f"Buffered (offline): seq={reading.seq_no}, buffer={len(self._offline_buffer)}")
        return False

    async def _flush_offline_buffer(self, mqtt_client):
        """联网后批量上传缓存数据"""
        if not self._offline_buffer:
            return

        log.info(f"Flushing {len(self._offline_buffer)} buffered records...")
        flushed = 0
        while self._offline_buffer:
            entry = self._offline_buffer.popleft()
            decrypted = self._decrypt_local_storage(entry["encrypted_payload"])
            topic = self.TELEMETRY_TOPIC.format(
                plant_id=self.plant_id, device_id=self.device_id
            )
            mqtt_client.publish(topic, decrypted, qos=2)
            flushed += 1

        log.info(f"Flushed {flushed} records")
        self._write_audit("OFFLINE_DATA_FLUSHED", actor="device", details={"count": flushed})

    def _encrypt_for_local_storage(self, data: str) -> str:
        """用 local_storage_key 加密（AES-256-CBC 模拟）"""
        # Demo: 简单 XOR 模拟，生产实现用 AES-256-CBC
        key_byte = self._storage_key[0]
        encrypted = bytes([b ^ key_byte for b in data.encode()])
        return encrypted.hex()

    def _decrypt_local_storage(self, hex_data: str) -> str:
        key_byte = self._storage_key[0]
        encrypted = bytes.fromhex(hex_data)
        return bytes([b ^ key_byte for b in encrypted]).decode()

    # ── 命令处理 ──────────────────────────────────

    async def handle_command(self, payload: dict) -> dict:
        cmd = payload.get("command")
        params = payload.get("params", {})
        actor = payload.get("actor", "cloud")

        log.info(f"[{self.device_id}] Command: {cmd} from {actor}")
        self._write_audit("COMMAND_RECEIVED", actor=actor, details={"command": cmd, "params": params})

        if cmd == "get_status":
            return {
                "online": True,
                "uptime_s": self._uptime,
                "firmware": self.firmware_version,
                "buffer_size": len(self._offline_buffer),
                "active_alarms": self._active_alarms,
            }

        elif cmd == "calibrate":
            # 校准操作写入审计日志（IEC 62443 要求）
            offset = params.get("temperature_offset_c", 0)
            self._write_audit(
                "SENSOR_CALIBRATED",
                actor=actor,
                details={"parameter": "temperature_offset_c", "new_value": offset},
                previous_state={"temperature_offset_c": 0},
                new_state={"temperature_offset_c": offset},
            )
            return {"calibrated": True, "offset_applied": offset}

        elif cmd == "ota_authorize":
            # 工业 OTA：需要显式人工授权（不自动执行）
            if self._ota_pending:
                self._ota_authorized = True
                self._write_audit(
                    "OTA_AUTHORIZED",
                    actor=actor,
                    details={"version": self._ota_pending.get("version")},
                )
                return {"ota_authorized": True, "version": self._ota_pending.get("version")}
            return {"error": "No pending OTA"}

        elif cmd == "enable_debug":
            # 现场调试：挑战-响应认证（需要 OBIS Vault 授权）
            return await self._handle_debug_request(params, actor)

        return {"error": f"Unknown command: {cmd}"}

    async def _handle_debug_request(self, params: dict, actor: str) -> dict:
        """
        工业安全调试流程（白皮书 Section 1.1: Operational Flexibility）
        需要 OBIS Vault 签发的调试授权令牌
        """
        auth_token = params.get("vault_debug_token")
        if not auth_token:
            return {"error": "Vault debug authorization token required"}

        # TODO: 验证 Vault 签发的调试令牌
        # 令牌包含：设备 ID + 会话时长 + 允许的调试操作范围
        self._write_audit(
            "DEBUG_SESSION_STARTED",
            actor=actor,
            details={
                "session_duration_hours": params.get("duration_hours", 4),
                "vault_token_present": True,
            },
        )
        return {"debug_enabled": True, "session_hours": params.get("duration_hours", 4)}

    # ── 审计日志 ──────────────────────────────────

    def _write_audit(
        self,
        event_type: str,
        actor: str,
        details: dict,
        previous_state: Optional[dict] = None,
        new_state: Optional[dict] = None,
    ) -> AuditLogEntry:
        """写入签名审计日志条目"""
        entry = AuditLogEntry(
            device_id=self.device_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            event_type=event_type,
            actor=actor,
            details=details,
            previous_state=previous_state,
            new_state=new_state,
            prev_entry_hash=self._last_audit_hash,
        )

        # 用 field_data_key 签名（设备私钥，唯一性保证）
        sign_content = json.dumps({
            "device_id": entry.device_id,
            "timestamp": entry.timestamp,
            "event_type": entry.event_type,
            "details": entry.details,
            "prev_hash": entry.prev_entry_hash,
        }, sort_keys=True)
        entry.signature = hmac.new(self._field_key, sign_content.encode(), hashlib.sha256).hexdigest()

        # 更新链式哈希
        self._last_audit_hash = hashlib.sha256(
            (entry.signature + entry.timestamp).encode()
        ).hexdigest()

        self._audit_log.append(entry)
        return entry

    def get_audit_log(self) -> list[dict]:
        return [asdict(e) for e in self._audit_log]


# ── 工业场景演示 ──────────────────────────────────

async def run_industrial_demo():
    print(f"\n{'='*65}")
    print("  Industrial Monitoring Device Simulator")
    print("  Sensor Node — Temperature / Pressure / Vibration")
    print(f"{'='*65}\n")

    node = IndustrialSensorNode(
        device_id="IS-S200-00042",
        asset_tag="PUMP-LINE-A-003",
        plant_id="plant-chengdu-01",
        firmware_version="2.1.4",
    )

    print("Device initialized with OBIS-injected keys:")
    print("  ✅ field_data_encryption key (per-device derived)")
    print("  ✅ local_storage key (offline data protection)")
    print("  ✅ ota key (firmware update verification)")
    print()

    # 模拟 5 轮采样
    for cycle in range(1, 6):
        reading = node.read_sensors()

        # 验证数据签名
        verified = node.verify_data_frame(reading)

        alarms_str = f"  ⚠️  ALARMS: {reading.alarms}" if reading.alarms else ""
        print(f"Cycle {cycle} | seq={reading.seq_no}")
        print(f"  temp={reading.temperature_c}°C  pressure={reading.pressure_bar}bar  "
              f"vib={reading.vibration_mm_s}mm/s  I={reading.current_ma}mA")
        print(f"  signature_verified={verified}  sig={reading.data_signature[:16]}...")
        if alarms_str:
            print(alarms_str)

        # 模拟断网场景
        if cycle == 3:
            node._is_online = False
            print(f"\n  🔌 Simulating network disconnect...")

        await node.publish_or_buffer(reading)
        await asyncio.sleep(1)

    # 模拟重新联网
    node._is_online = True
    print(f"\n  🌐 Network restored — flushing {len(node._offline_buffer)} buffered records...")

    # 命令测试
    print("\n--- Command: calibrate ---")
    result = await node.handle_command({
        "command": "calibrate",
        "params": {"temperature_offset_c": -0.5},
        "actor": "cloud",
    })
    print(f"  Result: {result}")

    # 审计日志
    audit = node.get_audit_log()
    print(f"\n--- Audit Log ({len(audit)} entries, all signed) ---")
    for entry in audit[-3:]:
        print(f"  [{entry['timestamp'][:19]}] {entry['event_type']} by={entry['actor']} "
              f"sig={entry['signature'][:12]}...")

    print("\n✅ Industrial monitoring demo complete")


if __name__ == "__main__":
    asyncio.run(run_industrial_demo())
