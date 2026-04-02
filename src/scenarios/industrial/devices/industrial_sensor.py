"""
工业边缘设备模拟
功能：本地传感器数据采集 → 边缘分析 → MQTT 上报

关键安全特性（所有密钥由 OBIS 配置阶段注入）：
- 设备证书：云端 mTLS 认证
- OTA 密钥：固件更新完整性验证
- 内容保护密钥：本地数据加密存储
"""

import asyncio
import json
import time
import logging
import random
from dataclasses import dataclass, field, asdict
from typing import Optional

from ...shared.mqtt.device_mqtt_client import ObisDeviceClient, MqttConfig
from ...shared.ota.ota_service import OtaUpdateService

log = logging.getLogger(__name__)


@dataclass
class SensorReading:
    temperature: float      # °C
    pressure: float         # kPa
    vibration: float        # mm/s RMS
    power_consumption: float  # kW
    timestamp: float = field(default_factory=time.time)
    sequence: int = 0


@dataclass
class DeviceState:
    device_id: str
    firmware_version: str
    uptime_seconds: int = 0
    total_readings: int = 0
    alerts_triggered: int = 0


class IndustrialSensorDevice:
    """
    工业传感器设备模拟
    完整演示从 OBIS 配置到运营的全生命周期
    """

    # 告警阈值
    ALERT_THRESHOLDS = {
        "temperature": 85.0,    # °C
        "vibration": 10.0,      # mm/s RMS — 超过可能预示轴承故障
        "pressure": 150.0,      # kPa
    }

    def __init__(
        self,
        device_id: str,
        firmware_version: str,
        # 以下密钥均由 OBIS Programming Station 配置阶段注入
        mqtt_config: MqttConfig,
        ota_public_key_pem: str,
    ):
        self.state = DeviceState(device_id=device_id, firmware_version=firmware_version)
        self.mqtt = ObisDeviceClient(device_id, mqtt_config)
        self.ota = OtaUpdateService(device_id, ota_public_key_pem, firmware_version)
        self._reading_seq = 0

    async def run(self):
        """设备主循环"""
        log.info(f"[{self.state.device_id}] Starting (fw: {self.state.firmware_version})")

        # 并行运行：MQTT 连接 + 传感器采集循环
        await asyncio.gather(
            self.mqtt.connect(),
            self._sensor_loop(),
            self._uptime_loop(),
        )

    async def _sensor_loop(self):
        """传感器采集 & 上报（5 秒间隔）"""
        while True:
            reading = self._read_sensors()
            self.state.total_readings += 1

            # 边缘分析：检测异常
            alerts = self._detect_anomalies(reading)
            if alerts:
                self.state.alerts_triggered += len(alerts)
                await self._publish_alert(alerts, reading)

            # 上报遥测（MQTT mTLS，设备证书由 OBIS 颁发）
            await self.mqtt.publish_telemetry({
                **asdict(reading),
                "deviceState": asdict(self.state),
                "alerts": alerts,
            })

            await asyncio.sleep(5)

    def _read_sensors(self) -> SensorReading:
        """读取传感器（此处模拟）"""
        self._reading_seq += 1
        # 模拟正常工作数据，偶尔产生异常值
        anomaly = random.random() < 0.03  # 3% 概率触发异常
        return SensorReading(
            temperature=72.0 + random.gauss(0, 2) + (20 if anomaly else 0),
            pressure=101.3 + random.gauss(0, 0.5),
            vibration=2.5 + random.gauss(0, 0.3) + (8 if anomaly else 0),
            power_consumption=4.2 + random.gauss(0, 0.1),
            sequence=self._reading_seq,
        )

    def _detect_anomalies(self, reading: SensorReading) -> list[dict]:
        alerts = []
        if reading.temperature > self.ALERT_THRESHOLDS["temperature"]:
            alerts.append({
                "type": "OVER_TEMPERATURE",
                "value": reading.temperature,
                "threshold": self.ALERT_THRESHOLDS["temperature"],
                "severity": "WARNING",
            })
        if reading.vibration > self.ALERT_THRESHOLDS["vibration"]:
            alerts.append({
                "type": "HIGH_VIBRATION",
                "value": reading.vibration,
                "threshold": self.ALERT_THRESHOLDS["vibration"],
                "severity": "CRITICAL",
                "recommendation": "Inspect bearing immediately",
            })
        return alerts

    async def _publish_alert(self, alerts: list[dict], reading: SensorReading):
        log.warning(f"[{self.state.device_id}] Alerts: {[a['type'] for a in alerts]}")
        await self.mqtt.publish_telemetry({
            "event": "ALERT",
            "alerts": alerts,
            "reading": asdict(reading),
        })

    async def _uptime_loop(self):
        while True:
            await asyncio.sleep(1)
            self.state.uptime_seconds += 1


# ── Demo 入口 ─────────────────────────────────────

async def demo():
    """运行工业传感器设备 Demo"""
    import os

    # 在真实设备上，这些证书路径指向 Programming Station 注入到设备安全存储的材料
    config = MqttConfig(
        broker_host=os.getenv("MQTT_BROKER_HOST", "localhost"),
        broker_port=int(os.getenv("MQTT_BROKER_PORT", "1883")),
        device_cert_path=os.getenv("DEVICE_CERT_PATH", ""),
        device_key_path=os.getenv("DEVICE_KEY_PATH", ""),
        ca_cert_path=os.getenv("CA_CERT_PATH", ""),
    )

    # OTA 公钥由 Programming Station 配置阶段注入（此处使用环境变量模拟）
    ota_pub_key = os.getenv("OTA_PUBLIC_KEY_PEM", _DEMO_OTA_KEY)

    device = IndustrialSensorDevice(
        device_id="ics-sensor-demo-001",
        firmware_version="2.1.0",
        mqtt_config=config,
        ota_public_key_pem=ota_pub_key,
    )

    print("Starting Industrial Sensor Device Demo...")
    print("  Device ID: ics-sensor-demo-001")
    print("  MQTT: mTLS with OBIS-issued device certificate")
    print("  OTA:  Signature verification with injected OTA key")
    print()
    await device.run()


# Demo 用占位公钥（仅测试）
_DEMO_OTA_KEY = """-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==
-----END PUBLIC KEY-----"""

if __name__ == "__main__":
    asyncio.run(demo())
