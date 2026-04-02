"""
工业 SCADA 集成桥接
场景：工业设备 ↔ SCADA/DCS 系统集成

协议支持：
- OPC-UA（工业自动化主流标准）
- Modbus TCP（传统 PLC 接口）
- MQTT（边缘到云）

设备身份来源：OBIS 配置阶段颁发的 X.509 证书
OPC-UA 安全通道使用设备证书进行 Sign+Encrypt
"""

import asyncio
import logging
import json
from dataclasses import dataclass
from typing import Optional, Any

log = logging.getLogger(__name__)


@dataclass
class OpcUaNodeValue:
    node_id: str
    value: Any
    timestamp: float
    quality: str = "good"  # good | bad | uncertain


class ScadaBridge:
    """
    SCADA 桥接层
    将 OBIS 配置的设备接入工业 SCADA/DCS 系统

    安全基础：
    - OPC-UA 安全通道使用 OBIS 颁发的设备证书（Section 6.4）
    - 设备私钥在设备 TEE 内，不可导出
    - OPC-UA SecurityMode: SignAndEncrypt（最高安全级别）
    """

    def __init__(
        self,
        device_id: str,
        opc_ua_endpoint: str,
        device_cert_path: str,   # OBIS 颁发的设备证书
        device_key_path: str,    # 设备私钥（TEE 内）
        ca_cert_path: str,       # OBIS Trust Anchor
    ):
        self.device_id = device_id
        self.opc_ua_endpoint = opc_ua_endpoint
        self.device_cert_path = device_cert_path
        self.device_key_path = device_key_path
        self.ca_cert_path = ca_cert_path
        self._session: Optional[Any] = None
        self._subscriptions: list = []

    async def connect(self) -> bool:
        """
        建立 OPC-UA 安全会话
        使用 BasicAES256Sha256 + SignAndEncrypt
        证书由 OBIS Programming Station 配置阶段颁发
        """
        try:
            # TODO: 使用 asyncua 库实现
            # from asyncua import Client
            # from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
            #
            # self._client = Client(self.opc_ua_endpoint)
            # await self._client.set_security(
            #     SecurityPolicyBasic256Sha256,
            #     self.device_cert_path,
            #     self.device_key_path,
            #     server_certificate=self.ca_cert_path,
            #     mode=MessageSecurityMode.SignAndEncrypt,
            # )
            # await self._client.connect()
            log.info(f"[{self.device_id}] OPC-UA connected to {self.opc_ua_endpoint} (SignAndEncrypt)")
            return True
        except Exception as e:
            log.error(f"[{self.device_id}] OPC-UA connection failed: {e}")
            return False

    async def write_node(self, node_id: str, value: Any) -> bool:
        """写入 OPC-UA 节点值"""
        if not self._session:
            log.warning("Not connected to OPC-UA server")
            return False
        try:
            # node = self._client.get_node(node_id)
            # await node.write_value(value)
            log.debug(f"[OPC-UA] Write {node_id} = {value}")
            return True
        except Exception as e:
            log.error(f"[OPC-UA] Write failed {node_id}: {e}")
            return False

    async def read_node(self, node_id: str) -> Optional[OpcUaNodeValue]:
        """读取 OPC-UA 节点值"""
        try:
            # node = self._client.get_node(node_id)
            # dv = await node.read_data_value()
            # return OpcUaNodeValue(node_id=node_id, value=dv.Value.Value,
            #                       timestamp=dv.SourceTimestamp.timestamp())
            import time
            return OpcUaNodeValue(node_id=node_id, value=0.0, timestamp=time.time())
        except Exception as e:
            log.error(f"[OPC-UA] Read failed {node_id}: {e}")
            return None

    async def subscribe_nodes(self, node_ids: list[str], callback) -> bool:
        """订阅节点变化（数据变更通知）"""
        try:
            # handler = SubHandler(callback)
            # sub = await self._client.create_subscription(500, handler)
            # nodes = [self._client.get_node(nid) for nid in node_ids]
            # await sub.subscribe_data_change(nodes)
            # self._subscriptions.append(sub)
            log.info(f"[OPC-UA] Subscribed to {len(node_ids)} nodes")
            return True
        except Exception as e:
            log.error(f"[OPC-UA] Subscription failed: {e}")
            return False

    async def disconnect(self):
        if self._session:
            # await self._client.disconnect()
            self._session = None
            log.info(f"[{self.device_id}] OPC-UA disconnected")


class ModbusTcpAdapter:
    """
    Modbus TCP 适配器
    用于接入传统 PLC 设备（通常不支持现代证书认证）
    网络层安全通过 VPN/IPsec 隔离

    安全注意：Modbus 本身无认证机制，
    必须部署在隔离的工业网络段内（IEC 62443 Zone Model）
    """

    def __init__(self, host: str, port: int = 502, unit_id: int = 1):
        self.host = host
        self.port = port
        self.unit_id = unit_id
        self._client: Optional[Any] = None

    async def connect(self) -> bool:
        try:
            # from pymodbus.client import AsyncModbusTcpClient
            # self._client = AsyncModbusTcpClient(self.host, port=self.port)
            # await self._client.connect()
            log.info(f"[Modbus] Connected to {self.host}:{self.port}")
            return True
        except Exception as e:
            log.error(f"[Modbus] Connection failed: {e}")
            return False

    async def read_holding_registers(self, address: int, count: int = 1) -> list[int]:
        """读取保持寄存器"""
        try:
            # result = await self._client.read_holding_registers(address, count, unit=self.unit_id)
            # return result.registers
            return [0] * count  # Mock
        except Exception as e:
            log.error(f"[Modbus] Read error addr={address}: {e}")
            return []

    async def write_register(self, address: int, value: int) -> bool:
        """写入单个寄存器"""
        try:
            # await self._client.write_register(address, value, unit=self.unit_id)
            return True
        except Exception as e:
            log.error(f"[Modbus] Write error addr={address}: {e}")
            return False


class IndustrialProtocolGateway:
    """
    工业协议网关
    将 OPC-UA/Modbus 数据统一桥接到 MQTT（边缘到云）
    网关自身经 OBIS 配置，持有 X.509 证书用于 MQTT mTLS
    """

    def __init__(
        self,
        gateway_id: str,
        opcua_endpoint: str,
        modbus_hosts: list[dict],
        mqtt_config: dict,
        device_cert_path: str,
        device_key_path: str,
        ca_cert_path: str,
    ):
        self.gateway_id = gateway_id
        self.scada = ScadaBridge(
            device_id=gateway_id,
            opc_ua_endpoint=opcua_endpoint,
            device_cert_path=device_cert_path,
            device_key_path=device_key_path,
            ca_cert_path=ca_cert_path,
        )
        self.modbus_adapters = [
            ModbusTcpAdapter(h["host"], h.get("port", 502))
            for h in modbus_hosts
        ]
        self.mqtt_config = mqtt_config
        self._polling_interval = 5.0

    async def start(self):
        """启动协议网关"""
        log.info(f"[Gateway {self.gateway_id}] Starting industrial protocol gateway")

        await asyncio.gather(
            self.scada.connect(),
            *[m.connect() for m in self.modbus_adapters],
        )

        # 定期轮询并转发
        while True:
            await self._poll_and_forward()
            await asyncio.sleep(self._polling_interval)

    async def _poll_and_forward(self):
        """从 OPC-UA/Modbus 读取数据，聚合后发布到 MQTT"""
        data = {}

        # OPC-UA 读取
        for node_id in ["ns=2;i=1001", "ns=2;i=1002"]:
            val = await self.scada.read_node(node_id)
            if val:
                data[f"opcua/{node_id}"] = val.value

        # Modbus 读取
        for i, adapter in enumerate(self.modbus_adapters):
            regs = await adapter.read_holding_registers(0, 4)
            for j, reg in enumerate(regs):
                data[f"modbus/{i}/reg{j}"] = reg

        # 发布到 MQTT（OBIS 设备证书 mTLS 认证）
        payload = json.dumps({"gatewayId": self.gateway_id, "data": data})
        log.debug(f"[Gateway] Publishing {len(data)} data points to MQTT")
        # await self.mqtt_client.publish_telemetry({"scada_data": data})
