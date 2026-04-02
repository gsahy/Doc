"""
场景层单元测试
覆盖智能家居 + 工业监控核心行为
"""

import pytest
import asyncio
import sys
sys.path.insert(0, ".")


class TestSmartHomeDevice:

    def test_plug_telemetry_has_required_fields(self):
        from src.scenarios.smart_home.devices.smart_home_device import (
            SmartHomeDevice, DeviceType
        )
        dev = SmartHomeDevice(
            device_id="test-plug-001",
            device_type=DeviceType.SMART_PLUG,
            cert_path="", key_path="", ca_cert_path="",
        )
        t = dev._generate_plug_telemetry()
        assert t.device_id == "test-plug-001"
        assert isinstance(t.power_w, float)
        assert isinstance(t.relay_state, bool)
        assert t.firmware_version

    def test_relay_off_reduces_power_to_near_zero(self):
        from src.scenarios.smart_home.devices.smart_home_device import (
            SmartHomeDevice, DeviceType
        )
        dev = SmartHomeDevice("test-001", DeviceType.SMART_PLUG, "", "", "")
        dev._relay_state = False
        t = dev._generate_plug_telemetry()
        assert t.power_w < 2.0, "Power should be near standby when relay is off"

    @pytest.mark.asyncio
    async def test_command_set_relay(self):
        from src.scenarios.smart_home.devices.smart_home_device import (
            SmartHomeDevice, DeviceType
        )
        dev = SmartHomeDevice("test-001", DeviceType.SMART_PLUG, "", "", "")
        dev._handle_command({"command": "set_relay", "params": {"state": False}, "requestId": "r1"})
        assert dev._relay_state is False

    @pytest.mark.asyncio
    async def test_thermostat_temperature_bounds(self):
        from src.scenarios.smart_home.devices.smart_home_device import (
            SmartHomeDevice, DeviceType
        )
        dev = SmartHomeDevice("test-002", DeviceType.THERMOSTAT, "", "", "")

        # 有效温度
        dev._handle_command({"command": "set_temperature", "params": {"temperature_c": 24}, "requestId": "r1"})
        assert dev._target_temp == 24.0

        # 超出范围（应拒绝）
        dev._handle_command({"command": "set_temperature", "params": {"temperature_c": 50}, "requestId": "r2"})
        assert dev._target_temp == 24.0, "Out-of-range temperature should be rejected"


class TestIndustrialSensorNode:

    def test_data_signature_integrity(self):
        """OBIS 注入的密钥签名数据帧，签名验证应通过"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")
        reading = node.read_sensors()
        assert node.verify_data_frame(reading), "Data frame signature must verify"

    def test_tampered_data_fails_signature(self):
        """篡改数据后签名验证应失败"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")
        reading = node.read_sensors()

        # 模拟数据篡改
        reading.temperature_c = 999.9   # 攻击者修改温度值
        assert not node.verify_data_frame(reading), "Tampered data must fail signature check"

    def test_audit_log_chain_integrity(self):
        """审计日志条目形成防篡改链"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")

        # 触发多个审计事件
        for _ in range(3):
            node.read_sensors()

        log = node.get_audit_log()
        assert len(log) > 0

        # 每条记录都有签名
        for entry in log:
            assert entry["signature"], "Every audit entry must have a signature"
            assert entry["prev_entry_hash"], "Every audit entry must reference previous hash"

    def test_offline_buffer_accumulates_when_disconnected(self):
        """断网时数据应缓存到本地缓冲区"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        import asyncio
        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")
        node._is_online = False

        reading = node.read_sensors()
        asyncio.get_event_loop().run_until_complete(node.publish_or_buffer(reading))
        assert len(node._offline_buffer) == 1

    def test_alarm_detection(self):
        """高温 / 高压 / 振动应触发告警"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        import unittest.mock as mock

        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")

        with mock.patch("random.uniform", side_effect=[
            95.0,   # temperature: HIGH_TEMPERATURE
            1.5,    # pressure: normal
            5.0,    # vibration: normal
            10.0,   # current
        ]):
            reading = node.read_sensors()
            assert "HIGH_TEMPERATURE" in reading.alarms

    @pytest.mark.asyncio
    async def test_ota_requires_authorization(self):
        """工业设备 OTA 不应自动执行，需要 ota_authorize 命令"""
        from src.scenarios.industrial.devices.industrial_sensor_node import IndustrialSensorNode
        node = IndustrialSensorNode("IS-001", "PUMP-001", "plant-01")

        # 发送 OTA 通知（不含授权）
        node._ota_pending = {"version": "2.2.0", "url": "...", "sha256": "..."}
        assert not node._ota_authorized, "OTA must not auto-apply without authorization"

        # 发送 ota_authorize 命令
        result = await node.handle_command({"command": "ota_authorize", "params": {}, "actor": "cloud"})
        assert result.get("ota_authorized") is True


class TestOtaService:

    @pytest.mark.asyncio
    async def test_smart_home_ota_silent_push(self):
        from src.scenarios.shared.ota.ota_service import OtaService, OtaPackage, OtaScenario
        svc = OtaService(storage_path="/tmp/ota-test")
        pkg = OtaPackage(
            version="1.1.0", product_sku="TEST-SKU",
            scenario=OtaScenario.SMART_HOME,
            firmware_url="http://test/fw.bin", sha256="sha256:abc",
            size_bytes=1024, release_notes="test",
        )
        campaign = await svc.push_smart_home_ota(pkg, ["dev-001", "dev-002"])
        assert campaign.progress_pct == 100.0

    @pytest.mark.asyncio
    async def test_industrial_ota_writes_change_record(self):
        from src.scenarios.shared.ota.ota_service import OtaService, OtaPackage, OtaScenario
        import os, tempfile
        tmpdir = tempfile.mkdtemp()
        svc = OtaService(storage_path=tmpdir)
        pkg = OtaPackage(
            version="2.0.0", product_sku="IND-TEST",
            scenario=OtaScenario.INDUSTRIAL,
            firmware_url="http://test/fw.bin", sha256="sha256:def",
            size_bytes=512, release_notes="industrial test",
        )
        campaign = await svc.schedule_industrial_ota(
            pkg, ["ind-001"],
            "2026-04-01T02:00:00+08:00", "2026-04-01T05:00:00+08:00",
            authorized_by="test-engineer",
        )
        # 验证变更记录已写入
        record_files = list(Path(tmpdir).glob("change-*.json"))
        assert len(record_files) == 1
        record = json.loads(record_files[0].read_text())
        assert record["authorized_by"] == "test-engineer"
        assert record["to_version"] == "2.0.0"


class TestScenarioDifferences:
    """验证两个场景的关键差异被正确实现"""

    def test_smart_home_uses_shared_ota_key(self):
        """智能家居 OTA：产品级共享密钥"""
        from src.scenarios.smart_home.provisioning_profiles.profile import SMART_PLUG_PROFILE
        ota_keys = [k for k in SMART_PLUG_PROFILE.symmetric_keys if k["purpose"] == "ota"]
        assert len(ota_keys) == 1
        assert ota_keys[0]["model"] == "shared_product_key"

    def test_industrial_uses_per_device_ota_key(self):
        """工业监控 OTA：每设备独立派生密钥"""
        from src.scenarios.industrial.provisioning_profiles.profile import INDUSTRIAL_SENSOR_PROFILE
        ota_keys = [k for k in INDUSTRIAL_SENSOR_PROFILE.symmetric_keys if k["purpose"] == "ota"]
        assert len(ota_keys) == 1
        assert ota_keys[0]["model"] == "per_device_derived"

    def test_industrial_has_higher_cert_key_strength(self):
        """工业场景使用 P-384，消费品使用 P-256"""
        from src.scenarios.smart_home.provisioning_profiles.profile import SMART_PLUG_PROFILE
        from src.scenarios.industrial.provisioning_profiles.profile import INDUSTRIAL_SENSOR_PROFILE
        assert SMART_PLUG_PROFILE.device_cert["key_algorithm"] == "ECDSA_P256"
        assert INDUSTRIAL_SENSOR_PROFILE.device_cert["key_algorithm"] == "ECDSA_P384"

    def test_industrial_supports_field_debug_consumer_does_not(self):
        """工业设备支持现场调试，消费品不支持"""
        from src.scenarios.smart_home.provisioning_profiles.profile import SMART_PLUG_PROFILE
        from src.scenarios.industrial.provisioning_profiles.profile import INDUSTRIAL_SENSOR_PROFILE
        smh_debug = SMART_PLUG_PROFILE.security_config["jtag_debug"]["field_service"]
        ind_debug = INDUSTRIAL_SENSOR_PROFILE.security_config["jtag_debug"]["field_service"]
        assert smh_debug == "not_supported"
        assert ind_debug["enabled"] is True

    def test_industrial_has_tamper_detection_consumer_does_not(self):
        """工业设备有物理防拆，消费品没有"""
        from src.scenarios.smart_home.provisioning_profiles.profile import SMART_PLUG_PROFILE
        from src.scenarios.industrial.provisioning_profiles.profile import INDUSTRIAL_SENSOR_PROFILE
        assert "tamper_detection" not in SMART_PLUG_PROFILE.security_config
        assert INDUSTRIAL_SENSOR_PROFILE.security_config["tamper_detection"]["enabled"] is True

    def test_industrial_has_more_symmetric_keys(self):
        """工业设备密钥用途更多（现场数据/SCADA/本地存储/OTA/VPN）"""
        from src.scenarios.smart_home.provisioning_profiles.profile import SMART_PLUG_PROFILE
        from src.scenarios.industrial.provisioning_profiles.profile import INDUSTRIAL_GATEWAY_PROFILE
        assert len(INDUSTRIAL_GATEWAY_PROFILE.symmetric_keys) > len(SMART_PLUG_PROFILE.symmetric_keys)


import json
from pathlib import Path
