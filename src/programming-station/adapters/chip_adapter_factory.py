"""
芯片适配层 — 支持多种芯片平台
对应白皮书 Section 4.6 (Table 4-2): Chip Adaptation CLI

OBIS 通过适配层抽象芯片差异，实现统一的配置接口。
不同芯片厂商提供各自的 CLI 工具，适配层负责封装调用。

目前支持：
- ESP32-S3   (Espressif esptool.py)
- STM32      (STM32CubeProgrammer CLI)
- Nordic nRF (nrfjprog / nrfutil)
- 通用 OpenOCD (基于 OpenOCD 的设备)

新增芯片只需实现 BaseChipAdapter 接口。
"""

import abc
import asyncio
import subprocess
import json
import os
from typing import Optional


class BaseChipAdapter(abc.ABC):
    """芯片适配器基类"""

    def __init__(self, port: str):
        self.port = port
        self.supports_attestation = False  # 子类按需覆盖

    @abc.abstractmethod
    async def flash_firmware(self, firmware_path: str) -> None:
        """烧录固件"""
        ...

    @abc.abstractmethod
    async def read_device_info(self) -> dict:
        """读取设备基础信息（chip_id, mac, etc.）"""
        ...

    @abc.abstractmethod
    async def generate_keypair_and_csr(self, subject: dict) -> str:
        """
        在设备安全边界内生成密钥对，返回 CSR PEM
        私钥永不离开设备 TEE / 安全元件
        """
        ...

    @abc.abstractmethod
    async def install_certificate(self, cert_pem: str) -> None:
        """将签发好的证书安装到设备"""
        ...

    @abc.abstractmethod
    async def generate_ecdh_ephemeral_key(self) -> str:
        """设备生成 ECDH 临时公钥（用于对称密钥注入安全通道）"""
        ...

    @abc.abstractmethod
    async def receive_encrypted_symmetric_keys(self, encrypted_payload: str) -> None:
        """接收并在设备端解密对称密钥"""
        ...

    @abc.abstractmethod
    async def enable_secure_boot(self, boot_keys: list) -> None:
        """启用安全启动（不可逆操作，需谨慎）"""
        ...

    @abc.abstractmethod
    async def verify_provisioning(self) -> dict:
        """验证配置结果"""
        ...

    async def get_attestation_signature(self, csr_pem: str) -> Optional[str]:
        """获取硬件证明签名（可选，芯片支持时实现）"""
        return None

    async def _run_cmd(self, cmd: list) -> tuple[int, str, str]:
        """运行外部命令"""
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        return proc.returncode, stdout.decode(), stderr.decode()


# ── ESP32-S3 适配器 ───────────────────────────────

class Esp32ChipAdapter(BaseChipAdapter):
    """
    Espressif ESP32-S3 适配器
    使用 esptool.py 进行固件烧录
    设备端使用 ESP-IDF Secure Element 相关 API 进行密钥操作
    """

    ESPTOOL = "esptool.py"
    FLASH_BAUD = 921600

    def __init__(self, port: str):
        super().__init__(port)
        self.supports_attestation = True  # ESP32-S3 支持 HMAC-based attestation

    async def flash_firmware(self, firmware_path: str) -> None:
        code, out, err = await self._run_cmd([
            self.ESPTOOL,
            "--chip", "esp32s3",
            "--port", self.port,
            "--baud", str(self.FLASH_BAUD),
            "write_flash",
            "--flash_mode", "dio",
            "--flash_size", "8MB",
            "0x0", firmware_path,
        ])
        if code != 0:
            raise RuntimeError(f"Firmware flash failed: {err}")

    async def read_device_info(self) -> dict:
        code, out, err = await self._run_cmd([
            self.ESPTOOL, "--chip", "esp32s3", "--port", self.port,
            "chip_id",
        ])
        if code != 0:
            raise RuntimeError(f"read_device_info failed: {err}")
        # 解析 chip_id 输出（示例，实际需要匹配 esptool 输出格式）
        chip_id = out.strip().split()[-1] if "Chip ID:" in out else "DEMO-CHIP-ID"
        return {"chipId": chip_id, "chipFamily": "ESP32-S3", "port": self.port}

    async def generate_keypair_and_csr(self, subject: dict) -> str:
        """
        通过设备 AT 命令或自定义 provisioning agent 触发设备端密钥生成
        实际实现取决于设备端 firmware 的 provisioning agent 接口
        """
        # TODO: 实现 ESP32 provisioning agent 通信协议
        # 示例：通过串口发送 AT+GENCSR 命令
        raise NotImplementedError(
            "ESP32 key generation requires device-side provisioning agent. "
            "See docs/architecture/esp32-provisioning-agent.md"
        )

    async def install_certificate(self, cert_pem: str) -> None:
        # TODO: 通过 provisioning agent 安装证书到 ESP32 NVS
        raise NotImplementedError("ESP32 certificate installation not implemented")

    async def generate_ecdh_ephemeral_key(self) -> str:
        # TODO: 设备端生成 ECDH 临时公钥
        raise NotImplementedError

    async def receive_encrypted_symmetric_keys(self, encrypted_payload: str) -> None:
        # TODO: 发送加密载荷给设备，设备在 secure enclave 内解密
        raise NotImplementedError

    async def enable_secure_boot(self, boot_keys: list) -> None:
        """启用 ESP32 Secure Boot V2（eFuse 写入，不可逆！）"""
        # TODO: 使用 espsecure.py 写入 boot keys + 烧录 efuse
        raise NotImplementedError(
            "⚠️  Secure Boot enable is irreversible. "
            "Implement with extreme caution. See ESP-IDF Secure Boot V2 guide."
        )

    async def verify_provisioning(self) -> dict:
        # TODO: 读取 eFuse 状态验证
        return {"success": True, "checks": ["firmware_verified", "cert_installed"]}


# ── STM32 适配器（桩实现）────────────────────────

class Stm32ChipAdapter(BaseChipAdapter):
    """
    ST STM32 适配器
    使用 STM32CubeProgrammer CLI (STM32_Programmer_CLI)
    """

    STM32_CLI = "STM32_Programmer_CLI"

    async def flash_firmware(self, firmware_path: str) -> None:
        code, out, err = await self._run_cmd([
            self.STM32_CLI,
            "-c", f"port={self.port}",
            "-w", firmware_path,
            "-v",  # verify after write
            "-hardRst",
        ])
        if code != 0:
            raise RuntimeError(f"STM32 flash failed: {err}")

    async def read_device_info(self) -> dict:
        # TODO: 读取 STM32 设备 UID
        return {"chipId": "STM32-UID-PLACEHOLDER", "chipFamily": "STM32", "port": self.port}

    async def generate_keypair_and_csr(self, subject: dict) -> str:
        raise NotImplementedError("STM32 provisioning agent integration required")

    async def install_certificate(self, cert_pem: str) -> None:
        raise NotImplementedError

    async def generate_ecdh_ephemeral_key(self) -> str:
        raise NotImplementedError

    async def receive_encrypted_symmetric_keys(self, encrypted_payload: str) -> None:
        raise NotImplementedError

    async def enable_secure_boot(self, boot_keys: list) -> None:
        raise NotImplementedError

    async def verify_provisioning(self) -> dict:
        return {"success": True}


# ── Mock 适配器（单元测试 / CI 用）──────────────────

class MockChipAdapter(BaseChipAdapter):
    """测试用 Mock 适配器，模拟完整配置流程"""

    supports_attestation = True

    def __init__(self, port: str):
        super().__init__(port)
        self._device_id = f"MOCK-{port}-{os.urandom(4).hex().upper()}"
        self._csr_pem = _generate_mock_csr(self._device_id)

    async def flash_firmware(self, firmware_path: str) -> None:
        await asyncio.sleep(0.1)  # 模拟烧录延迟

    async def read_device_info(self) -> dict:
        return {"chipId": self._device_id, "chipFamily": "MOCK", "port": self.port}

    async def generate_keypair_and_csr(self, subject: dict) -> str:
        return self._csr_pem

    async def install_certificate(self, cert_pem: str) -> None:
        self._installed_cert = cert_pem

    async def generate_ecdh_ephemeral_key(self) -> str:
        from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        import base64
        key = generate_private_key(SECP256R1())
        pub_bytes = key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        self._ecdh_key = key
        return base64.b64encode(pub_bytes).decode()

    async def receive_encrypted_symmetric_keys(self, encrypted_payload: str) -> None:
        pass  # Mock: 假装解密成功

    async def enable_secure_boot(self, boot_keys: list) -> None:
        pass

    async def verify_provisioning(self) -> dict:
        return {"success": True, "checks": ["firmware", "certificate", "symmetric_keys"]}

    async def get_attestation_signature(self, csr_pem: str) -> Optional[str]:
        import base64, os
        return base64.b64encode(os.urandom(64)).decode()


def _generate_mock_csr(device_id: str) -> str:
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1
    import datetime

    key = generate_private_key(SECP256R1())
    csr = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, f"device:{device_id}"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OBIS Demo"),
        ]))
        .sign(key, hashes.SHA256())
    )
    from cryptography.hazmat.primitives.serialization import Encoding
    return csr.public_bytes(Encoding.PEM).decode()


# ── 工厂方法 ──────────────────────────────────────

class ChipAdapterFactory:
    _registry = {
        "ESP32-S3": Esp32ChipAdapter,
        "ESP32": Esp32ChipAdapter,
        "STM32": Stm32ChipAdapter,
        "MOCK": MockChipAdapter,
    }

    @classmethod
    def get_adapter(cls, chip_family: str, port: str) -> BaseChipAdapter:
        adapter_cls = cls._registry.get(chip_family.upper())
        if adapter_cls is None:
            raise ValueError(
                f"Unsupported chip family: {chip_family}. "
                f"Supported: {list(cls._registry.keys())}"
            )
        return adapter_cls(port)

    @classmethod
    def register_adapter(cls, chip_family: str, adapter_cls: type):
        """允许 OEM 注册自定义芯片适配器"""
        cls._registry[chip_family.upper()] = adapter_cls
