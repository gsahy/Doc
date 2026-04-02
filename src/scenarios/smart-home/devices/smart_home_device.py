"""
智能家居设备模拟器
模拟一台经 OBIS 完整配置的智能插座/温控器的运行时行为

通信模型：
  设备 ←→ MQTT Broker（mTLS，使用 OBIS 颁发的设备证书）
         ↓
  AWS IoT Core / 云端设备管理平台

消息格式：标准 JSON Telemetry + 命令响应
"""

import asyncio
import json
import ssl
import os
import time
import random
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional, Callable
from pathlib import Path
from enum import Enum

# pip install paho-mqtt cryptography
try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False

log = logging.getLogger(__name__)


class DeviceType(str, Enum):
    SMART_PLUG    = "smart_plug"
    THERMOSTAT    = "thermostat"
    DOOR_LOCK     = "door_lock"
    CAMERA        = "camera"


@dataclass
class SmartPlugTelemetry:
    device_id: str
    timestamp: str
    power_w: float           # 实时功率（W）
    voltage_v: float         # 电压（V）
    current_a: float         # 电流（A）
    energy_kwh: float        # 累计用电（kWh）
    relay_state: bool        # 继电器状态（on/off）
    temperature_c: float     # 内部温度（过热保护）
    rssi_dbm: int            # Wi-Fi 信号强度
    firmware_version: str


@dataclass
class ThermostatTelemetry:
    device_id: str
    timestamp: str
    current_temp_c: float    # 当前室温
    target_temp_c: float     # 目标温度
    humidity_pct: float      # 湿度
    hvac_mode: str           # heat / cool / fan_only / off
    hvac_running: bool       # HVAC 是否运行
    schedule_active: bool    # 定时计划是否激活
    firmware_version: str


class SmartHomeDevice:
    """
    智能家居设备运行时模拟器

    安全身份来自 OBIS Programming Station 配置阶段：
    - 设备证书 (X.509)：来自 EdgeHSM 签发
    - 设备私钥：在设备 TEE 内生成，不可导出
    - OTA 密钥：共享产品密钥，由 EdgeHSM 注入
    - 云通信密钥：每设备派生密钥，由 EdgeHSM 注入
    """

    TOPIC_TELEMETRY  = "smarthome/{device_id}/telemetry"
    TOPIC_COMMANDS   = "smarthome/{device_id}/commands"
    TOPIC_OTA        = "smarthome/{device_id}/ota"
    TOPIC_STATUS     = "smarthome/{device_id}/status"
    TOPIC_AUDIT      = "smarthome/{device_id}/audit"

    def __init__(
        self,
        device_id: str,
        device_type: DeviceType,
        cert_path: str,         # OBIS 颁发的设备证书路径
        key_path: str,          # 设备私钥路径（TEE 生成）
        ca_cert_path: str,      # 信任锚（OBIS CA 链）
        broker_host: str = "localhost",
        broker_port: int = 8883,  # MQTT over TLS
        firmware_version: str = "1.0.0",
    ):
        self.device_id = device_id
        self.device_type = device_type
        self.cert_path = cert_path
        self.key_path = key_path
        self.ca_cert_path = ca_cert_path
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.firmware_version = firmware_version

        self._client: Optional[mqtt.Client] = None
        self._connected = False
        self._command_handlers: dict[str, Callable] = {}

        # 设备状态（模拟）
        self._relay_state = True
        self._target_temp = 22.0
        self._energy_kwh = 0.0

    def _topic(self, template: str) -> str:
        return template.format(device_id=self.device_id)

    # ── MQTT 连接（mTLS）────────────────────────────

    def connect(self) -> bool:
        """使用 OBIS 颁发的设备证书建立 mTLS 连接"""
        if not MQTT_AVAILABLE:
            log.warning("paho-mqtt not installed, using mock connection")
            self._connected = True
            return True

        # TLS 配置：mTLS（双向证书认证）
        # 设备证书 = OBIS Programming Station 阶段由 EdgeHSM 签发
        # 云端验证设备证书 → 确认设备来自授权批次
        tls_ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        tls_ctx.load_verify_locations(cafile=self.ca_cert_path)
        tls_ctx.load_cert_chain(certfile=self.cert_path, keyfile=self.key_path)
        tls_ctx.check_hostname = True
        tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_3  # 强制 TLS 1.3

        self._client = mqtt.Client(
            client_id=self.device_id,
            protocol=mqtt.MQTTv5,
        )
        self._client.tls_set_context(tls_ctx)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message
        self._client.on_disconnect = self._on_disconnect

        try:
            self._client.connect(self.broker_host, self.broker_port, keepalive=60)
            self._client.loop_start()
            return True
        except Exception as e:
            log.error(f"Connection failed: {e}")
            return False

    def _on_connect(self, client, userdata, flags, rc, props=None):
        if rc == 0:
            self._connected = True
            log.info(f"[{self.device_id}] Connected via mTLS (cert verified by broker)")
            # 上线通告
            self._publish_status("online")
            # 订阅命令 topic
            client.subscribe(self._topic(self.TOPIC_COMMANDS), qos=1)
            client.subscribe(self._topic(self.TOPIC_OTA), qos=1)
        else:
            log.error(f"[{self.device_id}] Connection refused: {rc}")

    def _on_disconnect(self, client, userdata, rc, props=None):
        self._connected = False
        log.warning(f"[{self.device_id}] Disconnected: {rc}")

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            log.warning(f"Invalid JSON on {msg.topic}")
            return

        if msg.topic == self._topic(self.TOPIC_COMMANDS):
            self._handle_command(payload)
        elif msg.topic == self._topic(self.TOPIC_OTA):
            self._handle_ota(payload)

    # ── 遥测数据发布 ──────────────────────────────

    def publish_telemetry(self):
        """发布遥测数据"""
        if self.device_type == DeviceType.SMART_PLUG:
            telemetry = self._generate_plug_telemetry()
        elif self.device_type == DeviceType.THERMOSTAT:
            telemetry = self._generate_thermostat_telemetry()
        else:
            telemetry = {"device_id": self.device_id, "type": self.device_type}

        payload = json.dumps(asdict(telemetry) if hasattr(telemetry, "__dataclass_fields__") else telemetry)

        if self._client and self._connected:
            self._client.publish(
                self._topic(self.TOPIC_TELEMETRY),
                payload,
                qos=1,         # At-least-once（重要遥测数据）
                retain=False,
            )
        else:
            # Mock 模式：打印到控制台
            log.info(f"[TELEMETRY] {payload}")

        return telemetry

    def _generate_plug_telemetry(self) -> SmartPlugTelemetry:
        power = round(random.uniform(50, 2500) if self._relay_state else 0.5, 1)
        self._energy_kwh += power / 3600 / 1000
        return SmartPlugTelemetry(
            device_id=self.device_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            power_w=power,
            voltage_v=round(random.uniform(218, 222), 1),
            current_a=round(power / 220, 3),
            energy_kwh=round(self._energy_kwh, 4),
            relay_state=self._relay_state,
            temperature_c=round(random.uniform(35, 45), 1),
            rssi_dbm=random.randint(-75, -45),
            firmware_version=self.firmware_version,
        )

    def _generate_thermostat_telemetry(self) -> ThermostatTelemetry:
        current_temp = round(random.uniform(18, 28), 1)
        return ThermostatTelemetry(
            device_id=self.device_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            current_temp_c=current_temp,
            target_temp_c=self._target_temp,
            humidity_pct=round(random.uniform(40, 65), 1),
            hvac_mode="heat" if current_temp < self._target_temp else "cool",
            hvac_running=abs(current_temp - self._target_temp) > 0.5,
            schedule_active=True,
            firmware_version=self.firmware_version,
        )

    # ── 命令处理 ──────────────────────────────────

    def _handle_command(self, payload: dict):
        cmd = payload.get("command")
        params = payload.get("params", {})
        req_id = payload.get("requestId", "unknown")

        log.info(f"[{self.device_id}] Command: {cmd} params={params}")

        if cmd == "set_relay" and self.device_type == DeviceType.SMART_PLUG:
            self._relay_state = params.get("state", True)
            self._respond_command(req_id, cmd, {"relay_state": self._relay_state})

        elif cmd == "set_temperature" and self.device_type == DeviceType.THERMOSTAT:
            target = params.get("temperature_c", 22.0)
            if 10.0 <= target <= 30.0:
                self._target_temp = target
                self._respond_command(req_id, cmd, {"target_temp_c": self._target_temp})
            else:
                self._respond_command(req_id, cmd, {"error": "Temperature out of range [10-30]"}, success=False)

        elif cmd == "reboot":
            self._respond_command(req_id, cmd, {"rebooting": True})
            # 模拟重启
            time.sleep(2)
            self._publish_status("online")

        else:
            self._respond_command(req_id, cmd, {"error": f"Unknown command: {cmd}"}, success=False)

    def _respond_command(self, req_id: str, command: str, result: dict, success: bool = True):
        response = {
            "requestId": req_id,
            "command": command,
            "success": success,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **result,
        }
        if self._client:
            self._client.publish(
                self._topic(self.TOPIC_STATUS),
                json.dumps(response),
                qos=1,
            )

    # ── OTA 更新处理 ──────────────────────────────

    def _handle_ota(self, payload: dict):
        """
        OTA 更新处理
        使用 OBIS 注入的 OTA 对称密钥验证固件包签名
        """
        log.info(f"[{self.device_id}] OTA notification received: v{payload.get('version')}")

        # 1. 验证 OTA 包签名（使用 OBIS 注入的 OTA 密钥）
        # 实际设备端：AES-256-GCM 解密 + 验证固件 SHA-256
        ota_url = payload.get("url")
        expected_checksum = payload.get("sha256")
        new_version = payload.get("version")

        if not all([ota_url, expected_checksum, new_version]):
            log.error("Invalid OTA payload")
            return

        # 2. 下载 + 验证（模拟）
        log.info(f"  Downloading firmware from {ota_url}...")
        log.info(f"  Verifying SHA-256: {expected_checksum}")

        # 3. 发布审计记录
        self._publish_audit("OTA_APPLIED", {
            "previous_version": self.firmware_version,
            "new_version": new_version,
            "checksum": expected_checksum,
        })

        self.firmware_version = new_version
        log.info(f"  ✅ OTA applied: {self.firmware_version}")

    def _publish_status(self, status: str):
        msg = {
            "device_id": self.device_id,
            "status": status,
            "firmware_version": self.firmware_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if self._client:
            self._client.publish(self._topic(self.TOPIC_STATUS), json.dumps(msg), qos=1, retain=True)
        else:
            log.info(f"[STATUS] {json.dumps(msg)}")

    def _publish_audit(self, event: str, data: dict):
        """设备端审计事件上报"""
        msg = {
            "device_id": self.device_id,
            "event": event,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if self._client:
            self._client.publish(self._topic(self.TOPIC_AUDIT), json.dumps(msg), qos=2)

    def disconnect(self):
        self._publish_status("offline")
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()


# ── 运行示例 ──────────────────────────────────────

async def run_smart_home_demo(broker_host: str = "localhost", use_mock: bool = True):
    """
    演示：模拟 3 台智能家居设备发送遥测数据

    实际使用：
    - cert_path / key_path 指向 OBIS Programming Station 配置阶段生成的文件
    - 连接 Mosquitto broker（infra/docker/mosquitto/）
    """
    devices = []

    # 模拟路径（实际替换为 OBIS 生成的证书路径）
    CERT_BASE = Path("./certs/devices")

    for i in range(1, 4):
        device_type = [DeviceType.SMART_PLUG, DeviceType.THERMOSTAT, DeviceType.SMART_PLUG][i - 1]
        device_id = f"smarthome-{device_type.value}-{i:04d}"

        dev = SmartHomeDevice(
            device_id=device_id,
            device_type=device_type,
            cert_path=str(CERT_BASE / f"{device_id}.crt"),
            key_path=str(CERT_BASE / f"{device_id}.key"),
            ca_cert_path="./certs/ca-chain.pem",
            broker_host=broker_host,
            broker_port=8883 if not use_mock else 1883,
        )
        devices.append(dev)

        if not use_mock:
            dev.connect()

    print(f"\n{'='*60}")
    print(f"  Smart Home Device Simulator — {len(devices)} devices")
    print(f"{'='*60}\n")

    # 持续发送遥测（每 5 秒）
    for cycle in range(5):
        print(f"\n--- Telemetry Cycle {cycle + 1} ---")
        for dev in devices:
            telemetry = dev.publish_telemetry()
            if hasattr(telemetry, "power_w"):
                print(f"  [{dev.device_id}] power={telemetry.power_w}W relay={telemetry.relay_state}")
            elif hasattr(telemetry, "current_temp_c"):
                print(f"  [{dev.device_id}] temp={telemetry.current_temp_c}°C → {telemetry.target_temp_c}°C hvac={telemetry.hvac_running}")
        await asyncio.sleep(5)

    for dev in devices:
        dev.disconnect()

    print("\n✅ Smart home demo complete")


if __name__ == "__main__":
    asyncio.run(run_smart_home_demo(use_mock=True))
