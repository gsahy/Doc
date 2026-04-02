"""
工业边缘网关模拟器
Purdue 模型第 1/2 层 — 现场设备 ↔ SCADA 桥接

功能：
- Modbus RTU/TCP 采集下游传感器数据
- 本地边缘计算（异常检测 / 数据聚合）
- 协议转换：Modbus → MQTT（上行）/ MQTT → Modbus（下行指令）
- OPC-UA 服务器（供 SCADA/DCS 访问）
- 断网自治运行（本地控制逻辑不依赖云端）
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional
from collections import deque

log = logging.getLogger(__name__)


@dataclass
class EdgeAnalyticsResult:
    """边缘计算分析结果"""
    gateway_id: str
    plant_id: str
    timestamp: str
    window_seconds: int          # 聚合窗口
    device_count: int
    aggregates: dict             # 统计聚合值（均值/最大/最小/标准差）
    anomalies: list[dict]        # 检测到的异常
    health_score: float          # 设备群整体健康分（0-100）


class IndustrialEdgeGateway:
    """
    工业边缘网关

    安全模型（OBIS 配置）：
    - 网关自身有设备证书 → MQTT mTLS
    - VPN 隧道密钥 → 加密上行链路
    - 下游设备数据验证（验证传感器签名）
    - 本地控制逻辑在云端断联时继续运行
    """

    def __init__(
        self,
        gateway_id: str,
        plant_id: str,
        firmware_version: str = "3.0.0",
        telemetry_window: int = 60,   # 聚合窗口（秒）
    ):
        self.gateway_id = gateway_id
        self.plant_id = plant_id
        self.firmware_version = firmware_version
        self.telemetry_window = telemetry_window

        # 下游设备注册表
        self._downstream_devices: dict = {}
        # 数据缓冲窗口
        self._data_window: deque = deque(maxlen=1000)
        # 本地控制规则（离线时执行）
        self._local_rules: list[dict] = []
        # 连接状态
        self._cloud_connected = True

    # ── 下游设备管理 ──────────────────────────────

    def register_device(self, device_id: str, asset_tag: str, field_data_key: bytes):
        """注册下游传感器节点（含验证密钥）"""
        self._downstream_devices[device_id] = {
            "asset_tag": asset_tag,
            "field_data_key": field_data_key,
            "last_seen": None,
            "status": "unknown",
        }
        log.info(f"Registered downstream device: {device_id} ({asset_tag})")

    # ── 数据聚合与边缘计算 ────────────────────────

    def ingest_sensor_reading(self, reading: dict) -> bool:
        """
        接收并验证传感器读数
        验证 OBIS 注入密钥的签名，确保数据完整性
        """
        device_id = reading.get("device_id")
        device_info = self._downstream_devices.get(device_id)

        if not device_info:
            log.warning(f"Unknown device: {device_id}")
            return False

        # 验证数据帧签名（OBIS field_data_encryption 密钥）
        if not self._verify_sensor_signature(reading, device_info["field_data_key"]):
            log.error(f"Signature verification FAILED for {device_id} — possible tampering!")
            return False

        # 更新设备状态
        device_info["last_seen"] = datetime.now(timezone.utc).isoformat()
        device_info["status"] = "online"

        # 加入聚合窗口
        self._data_window.append(reading)

        # 本地控制逻辑检查（不依赖云端）
        self._evaluate_local_rules(reading)

        return True

    def _verify_sensor_signature(self, reading: dict, key: bytes) -> bool:
        """验证传感器数据签名"""
        import hmac, hashlib
        signature = reading.get("data_signature", "")
        payload = json.dumps(
            {k: v for k, v in reading.items() if k != "data_signature"},
            sort_keys=True
        )
        expected = hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def compute_analytics(self) -> EdgeAnalyticsResult:
        """计算聚合分析（边缘侧，减少上行带宽）"""
        readings = list(self._data_window)
        if not readings:
            return EdgeAnalyticsResult(
                gateway_id=self.gateway_id,
                plant_id=self.plant_id,
                timestamp=datetime.now(timezone.utc).isoformat(),
                window_seconds=self.telemetry_window,
                device_count=0,
                aggregates={},
                anomalies=[],
                health_score=100.0,
            )

        temps = [r.get("temperature_c", 0) for r in readings if "temperature_c" in r]
        pressures = [r.get("pressure_bar", 0) for r in readings if "pressure_bar" in r]
        vibrations = [r.get("vibration_mm_s", 0) for r in readings if "vibration_mm_s" in r]

        anomalies = []
        # 检测振动异常（滚动均值 + 标准差）
        if vibrations:
            avg_vib = sum(vibrations) / len(vibrations)
            if avg_vib > 8.0:
                anomalies.append({
                    "type": "HIGH_VIBRATION",
                    "metric": "vibration_mm_s",
                    "avg": round(avg_vib, 2),
                    "threshold": 8.0,
                    "severity": "high" if avg_vib > 10 else "medium",
                })

        # 设备健康分（简单模型）
        alarm_count = sum(len(r.get("alarms", [])) for r in readings)
        health_score = max(0.0, 100.0 - alarm_count * 10)

        return EdgeAnalyticsResult(
            gateway_id=self.gateway_id,
            plant_id=self.plant_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            window_seconds=self.telemetry_window,
            device_count=len(set(r.get("device_id") for r in readings)),
            aggregates={
                "temperature_c": {
                    "avg": round(sum(temps) / len(temps), 2) if temps else 0,
                    "max": round(max(temps), 2) if temps else 0,
                    "min": round(min(temps), 2) if temps else 0,
                },
                "pressure_bar": {
                    "avg": round(sum(pressures) / len(pressures), 2) if pressures else 0,
                    "max": round(max(pressures), 2) if pressures else 0,
                },
                "vibration_mm_s": {
                    "avg": round(sum(vibrations) / len(vibrations), 2) if vibrations else 0,
                    "max": round(max(vibrations), 2) if vibrations else 0,
                },
            },
            anomalies=anomalies,
            health_score=round(health_score, 1),
        )

    # ── 本地控制（离线自治）──────────────────────

    def add_local_rule(self, rule: dict):
        """
        添加本地控制规则（断网时仍可执行）
        确保工业生产不依赖云端连接（白皮书 Section 1.1: High Availability）
        """
        self._local_rules.append(rule)

    def _evaluate_local_rules(self, reading: dict):
        """评估本地控制规则"""
        for rule in self._local_rules:
            metric = rule.get("metric")
            value = reading.get(metric)
            if value is None:
                continue

            threshold = rule.get("threshold")
            op = rule.get("operator", ">")

            triggered = (
                (op == ">" and value > threshold) or
                (op == "<" and value < threshold) or
                (op == ">=" and value >= threshold) or
                (op == "<=" and value <= threshold)
            )

            if triggered:
                action = rule.get("action")
                log.warning(
                    f"[LocalRule] {rule['name']} triggered: "
                    f"{metric}={value} {op} {threshold} → {action}"
                )
                # 实际：发送 Modbus 写命令给执行器

    # ── 设备状态监控 ──────────────────────────────

    def get_device_status_report(self) -> dict:
        now = datetime.now(timezone.utc)
        statuses = []
        for dev_id, info in self._downstream_devices.items():
            last_seen = info.get("last_seen")
            stale = False
            if last_seen:
                delta = (now - datetime.fromisoformat(last_seen)).total_seconds()
                stale = delta > 30
            statuses.append({
                "device_id": dev_id,
                "asset_tag": info["asset_tag"],
                "status": "stale" if stale else info["status"],
                "last_seen": last_seen,
            })

        online = sum(1 for s in statuses if s["status"] == "online")
        return {
            "gateway_id": self.gateway_id,
            "plant_id": self.plant_id,
            "cloud_connected": self._cloud_connected,
            "total_devices": len(statuses),
            "online_devices": online,
            "devices": statuses,
            "timestamp": now.isoformat(),
        }


# ── 演示 ──────────────────────────────────────────

async def run_edge_gateway_demo():
    print(f"\n{'='*65}")
    print("  Industrial Edge Gateway Demo")
    print("  Downstream: 3 sensor nodes  →  Edge Analytics  →  SCADA")
    print(f"{'='*65}\n")

    import os
    gw = IndustrialEdgeGateway(
        gateway_id="GW-CHENGDU-01-LINE-A",
        plant_id="plant-chengdu-01",
    )

    # 注册下游传感器（密钥来自 OBIS 配置）
    for i in range(1, 4):
        gw.register_device(
            device_id=f"IS-S200-{i:05d}",
            asset_tag=f"PUMP-LINE-A-{i:03d}",
            field_data_key=os.urandom(32),
        )

    # 添加本地控制规则（离线自治）
    gw.add_local_rule({
        "name": "Emergency High Pressure Shutdown",
        "metric": "pressure_bar",
        "operator": ">",
        "threshold": 9.0,
        "action": "send_modbus_write:coil:pump_emergency_stop:1",
    })

    # 模拟数据采集（使用 Mock 签名绕过验证）
    from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode

    nodes = [
        IndustrialSensorNode(f"IS-S200-{i:05d}", f"PUMP-LINE-A-{i:03d}", "plant-chengdu-01")
        for i in range(1, 4)
    ]

    # 注册节点密钥到网关（实际通过 OBIS Trust Artifact 交接）
    for i, node in enumerate(nodes, 1):
        gw._downstream_devices[node.device_id]["field_data_key"] = node._field_key

    for cycle in range(3):
        print(f"\n--- Edge Cycle {cycle + 1} ---")
        for node in nodes:
            reading = node.read_sensors()
            ok = gw.ingest_sensor_reading(asdict(reading))
            status = "✅" if ok else "❌ SIG FAIL"
            print(f"  {node.device_id}: temp={reading.temperature_c}°C  {status}")

        analytics = gw.compute_analytics()
        print(f"\n  📊 Edge Analytics (window={analytics.window_seconds}s):")
        print(f"     devices={analytics.device_count}  health={analytics.health_score}")
        print(f"     temp_avg={analytics.aggregates.get('temperature_c', {}).get('avg')}°C")
        if analytics.anomalies:
            for a in analytics.anomalies:
                print(f"     ⚠️  {a['type']}: {a['metric']}={a['avg']} (threshold={a['threshold']})")

        await asyncio.sleep(1)

    print("\n  📋 Device Status Report:")
    report = gw.get_device_status_report()
    print(f"     online={report['online_devices']}/{report['total_devices']}")
    print("\n✅ Edge gateway demo complete")


if __name__ == "__main__":
    from dataclasses import asdict
    asyncio.run(run_edge_gateway_demo())
