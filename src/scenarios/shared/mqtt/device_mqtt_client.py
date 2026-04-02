"""
共享 MQTT 客户端
对应白皮书 Section 7.3 — 设备管理平台集成

设备在 Programming Station 完成配置后，持有：
  - X.509 设备证书（由 EdgeHSM 签发）
  - 对应私钥（在设备 TEE / 安全元件内，不可导出）

这两个材料用于 MQTT mTLS 双向认证：
  - Broker 验证设备证书 → 设备身份
  - 设备验证 Broker 证书 → 防中间人攻击

这条信任链完整地从生产（OBIS）延续到运营（MQTT Broker）。
"""

import asyncio
import ssl
import json
import logging
from typing import Callable, Optional, Any
from dataclasses import dataclass, field
from pathlib import Path

import asyncio_mqtt as aiomqtt

log = logging.getLogger(__name__)


@dataclass
class MqttConfig:
    broker_host: str
    broker_port: int = 8883                 # 默认 TLS 端口
    # 设备证书（Programming Station 配置阶段注入）
    device_cert_path: str = ""              # X.509 设备证书 PEM
    device_key_path: str = ""               # 设备私钥（存在设备安全存储中）
    # 信任锚（来自 OBIS Trust Artifact 交接）
    ca_cert_path: str = ""                  # Root / Intermediate CA 证书
    keepalive: int = 60
    reconnect_interval: float = 5.0
    qos: int = 1


@dataclass
class DeviceTopics:
    """标准化设备主题命名约定"""
    device_id: str

    @property
    def telemetry(self) -> str:
        return f"devices/{self.device_id}/telemetry"

    @property
    def commands(self) -> str:
        return f"devices/{self.device_id}/commands"

    @property
    def ota_update(self) -> str:
        return f"devices/{self.device_id}/ota/update"

    @property
    def ota_status(self) -> str:
        return f"devices/{self.device_id}/ota/status"

    @property
    def status(self) -> str:
        return f"devices/{self.device_id}/status"

    @property
    def shadow_get(self) -> str:
        return f"devices/{self.device_id}/shadow/get"

    @property
    def shadow_update(self) -> str:
        return f"devices/{self.device_id}/shadow/update"


class ObisDeviceClient:
    """
    OBIS 设备 MQTT 客户端
    使用 Programming Station 配置阶段颁发的设备证书进行 mTLS 认证
    """

    def __init__(self, device_id: str, config: MqttConfig):
        self.device_id = device_id
        self.config = config
        self.topics = DeviceTopics(device_id)
        self._client: Optional[aiomqtt.Client] = None
        self._handlers: dict[str, list[Callable]] = {}
        self._connected = False

    def _build_tls_context(self) -> ssl.SSLContext:
        """
        构建 mTLS 上下文
        - 设备证书：由 EdgeHSM 在配置阶段签发（Section 6.4）
        - CA 证书：来自 OBIS Trust Artifact 交接（Section 3 Step 7）
        """
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.check_hostname = True
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3  # 强制 TLS 1.3

        if self.config.ca_cert_path:
            ctx.load_verify_locations(cafile=self.config.ca_cert_path)

        if self.config.device_cert_path and self.config.device_key_path:
            # 设备证书 + 私钥（私钥通常通过 PKCS#11 / TEE 接口访问）
            ctx.load_cert_chain(
                certfile=self.config.device_cert_path,
                keyfile=self.config.device_key_path,
            )

        return ctx

    async def connect(self):
        """连接 MQTT Broker（带自动重连）"""
        tls_ctx = self._build_tls_context()

        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self.config.broker_host,
                    port=self.config.broker_port,
                    tls_context=tls_ctx,
                    keepalive=self.config.keepalive,
                    # MQTT 5.0: 设备 ID 作为 Client ID
                    client_id=f"obis-device-{self.device_id}",
                ) as client:
                    self._client = client
                    self._connected = True
                    log.info(f"Device {self.device_id} connected to broker (mTLS)")

                    # 订阅命令 & OTA 主题
                    await client.subscribe(self.topics.commands, qos=self.config.qos)
                    await client.subscribe(self.topics.ota_update, qos=self.config.qos)
                    await client.subscribe(self.topics.shadow_get, qos=self.config.qos)

                    # 发布上线状态
                    await self.publish_status("online")

                    # 消息循环
                    async for msg in client.messages:
                        await self._dispatch(str(msg.topic), msg.payload)

            except aiomqtt.MqttError as e:
                self._connected = False
                log.warning(f"MQTT disconnected: {e}. Reconnecting in {self.config.reconnect_interval}s...")
                await asyncio.sleep(self.config.reconnect_interval)

    async def publish_telemetry(self, data: dict):
        """发布遥测数据"""
        if not self._client:
            raise RuntimeError("Not connected")
        payload = json.dumps({
            "deviceId": self.device_id,
            "timestamp": asyncio.get_event_loop().time(),
            **data,
        })
        await self._client.publish(self.topics.telemetry, payload, qos=self.config.qos)

    async def publish_status(self, status: str, details: dict = {}):
        await self._client.publish(
            self.topics.status,
            json.dumps({"deviceId": self.device_id, "status": status, **details}),
            qos=1,
            retain=True,  # 保留消息，供后续订阅者获知设备状态
        )

    def on_command(self, handler: Callable[[dict], Any]):
        """注册命令处理器"""
        self._handlers.setdefault(self.topics.commands, []).append(handler)

    def on_ota_update(self, handler: Callable[[dict], Any]):
        """注册 OTA 更新处理器"""
        self._handlers.setdefault(self.topics.ota_update, []).append(handler)

    async def _dispatch(self, topic: str, payload: bytes):
        handlers = self._handlers.get(topic, [])
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            log.error(f"Invalid JSON on topic {topic}")
            return
        for handler in handlers:
            try:
                await handler(data) if asyncio.iscoroutinefunction(handler) else handler(data)
            except Exception as e:
                log.error(f"Handler error on {topic}: {e}")


# ── Mosquitto 配置辅助 ──────────────────────────

MOSQUITTO_CONFIG_TEMPLATE = """
# OBIS Demo — Mosquitto mTLS 配置
listener 8883
protocol mqtt

# TLS 配置
cafile /mosquitto/certs/ca-chain.pem        # OBIS Trust Anchor
certfile /mosquitto/certs/broker.crt
keyfile /mosquitto/certs/broker.key

# 强制双向认证（设备必须提供证书）
require_certificate true
use_identity_as_username true               # 用证书 CN 作为 MQTT username

# TLS 版本限制
tls_version tlsv1.3

# 明文端口（仅本地开发）
listener 1883
allow_anonymous false

# 持久化
persistence true
persistence_location /mosquitto/data/

# 日志
log_dest file /mosquitto/log/mosquitto.log
log_type all
"""
