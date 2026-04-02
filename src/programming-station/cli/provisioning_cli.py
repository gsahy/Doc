#!/usr/bin/env python3
"""
OBIS Programming Station CLI
对应白皮书 Section 4.6, 6.4, 6.5

职责：
- 与 Factory Service Agent 通信，获取批次授权和配置
- 编排设备配置流程（固件烧录 / 证书签发 / 密钥注入）
- 通过芯片适配层支持多种芯片（ESP32 / STM32 / Nordic nRF 等）
- 提交设备生产记录

分层架构（对应白皮书 Table 4-2）：
  Programming Station Application (此文件)
    └── Factory Service Agent CLI     (factory_agent.py)
    └── Provisioning Process Control  (由 OEM 提供的 .py 脚本)
    └── Chip Adaptation CLI           (chip_adapters/)
    └── Programmer CLI                (J-Link / OpenOCD 等)
"""

import asyncio
import json
import sys
import argparse
import hashlib
import logging
from pathlib import Path
from typing import Optional

from .factory_agent import FactoryServiceAgent
from ..adapters.chip_adapter_factory import ChipAdapterFactory
from ...common.crypto.session_crypto import SessionCrypto

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("programming-station")


class ProgrammingStation:
    """
    设备配置编排器
    对应白皮书 Section 6.4–6.5 的完整流程
    """

    def __init__(self, factory_service_url: str, station_id: str):
        self.agent = FactoryServiceAgent(factory_service_url, station_id)
        self.crypto = SessionCrypto()

    async def provision_device(self, batch_id: str, device_port: str) -> dict:
        """
        单台设备完整配置流程（对应白皮书 Step 5）

        Returns:
            dict: 设备生产记录
        """
        log.info(f"Starting provisioning for device on port {device_port}, batch {batch_id}")

        # 1. 从 Factory Service 获取批次配置
        batch_config = await self.agent.get_batch_config(batch_id)
        if not batch_config:
            raise RuntimeError(f"Batch {batch_id} not found or not active")

        chip_family = batch_config["deviceConfig"]["chipFamily"]
        adapter = ChipAdapterFactory.get_adapter(chip_family, device_port)

        record = {
            "batchId": batch_id,
            "devicePort": device_port,
            "startedAt": asyncio.get_event_loop().time(),
            "steps": [],
        }

        try:
            # ── Step 5a: 固件烧录 ─────────────────────────
            log.info("Step 5a: Flashing firmware...")
            fw_path = await self.agent.download_firmware(batch_id, batch_config["firmwareChecksum"])
            await adapter.flash_firmware(fw_path)

            record["steps"].append({
                "step": "firmware_flash",
                "firmwareVersion": batch_config["firmwareVersion"],
                "checksum": batch_config["firmwareChecksum"],
                "status": "ok",
            })
            log.info(f"  ✓ Firmware flashed: {batch_config['firmwareVersion']}")

            # ── Step 5b: 获取设备基础信息 ─────────────────
            device_info = await adapter.read_device_info()
            chip_id = device_info["chipId"]
            log.info(f"  ✓ Device chip ID: {chip_id}")

            # ── Step 5c: 设备端生成密钥对 + CSR（Section 6.4）
            log.info("Step 5c: On-device key pair generation and CSR...")
            csr_pem = await adapter.generate_keypair_and_csr(
                subject={
                    "CN": f"device:{chip_id}",
                    "O": batch_config["tenantName"],
                    "serialNumber": chip_id,
                }
            )
            # 私钥在设备 TEE/安全元件内生成，不可导出
            # CSR 只含公钥 + 身份信息

            # ── Step 5d: CSR → Factory Service → EdgeHSM → 证书 ─
            log.info("Step 5d: Certificate issuance via EdgeHSM...")
            cert_response = await self.agent.sign_device_csr(
                batch_id=batch_id,
                csr_pem=csr_pem,
                device_serial_number=chip_id,
                # 如果设备支持硬件证明，附加 attestation
                attestation=await adapter.get_attestation_signature(csr_pem)
                if adapter.supports_attestation
                else None,
            )

            await adapter.install_certificate(cert_response["certificatePem"])
            record["steps"].append({
                "step": "certificate_issuance",
                "certThumbprint": cert_response["thumbprint"],
                "attestationVerified": cert_response.get("attestationVerified", False),
                "status": "ok",
            })
            log.info(f"  ✓ Device certificate installed (thumbprint: {cert_response['thumbprint'][:16]}...)")

            # ── Step 5e: 对称密钥注入（Section 6.5）────────
            if batch_config.get("symmetricKeys"):
                log.info("Step 5e: Symmetric key injection via ECDH secure channel...")
                await self._inject_symmetric_keys(adapter, batch_id, chip_id, batch_config)
                record["steps"].append({
                    "step": "symmetric_key_injection",
                    "keyPurposes": [k["purpose"] for k in batch_config["symmetricKeys"]],
                    "status": "ok",
                })
                log.info("  ✓ Symmetric keys injected via ECDH secure channel")

            # ── Step 5f: 安全启动 & 调试配置 ─────────────
            if batch_config["deviceConfig"].get("secureBootEnabled"):
                log.info("Step 5f: Enabling secure boot...")
                await adapter.enable_secure_boot(
                    boot_keys=batch_config["deviceConfig"].get("bootKeys", [])
                )
                record["steps"].append({"step": "secure_boot_enable", "status": "ok"})
                log.info("  ✓ Secure boot enabled")

            # ── Step 5g: 最终验证 ─────────────────────────
            log.info("Step 5g: Final device verification...")
            verification = await adapter.verify_provisioning()
            if not verification["success"]:
                raise RuntimeError(f"Device verification failed: {verification['errors']}")

            record["outcome"] = "success"
            record["deviceSerialNumber"] = chip_id
            record["certThumbprint"] = cert_response["thumbprint"]
            record["firmwareVersion"] = batch_config["firmwareVersion"]
            log.info(f"✅ Device {chip_id} provisioned successfully")

        except Exception as e:
            log.error(f"❌ Provisioning failed: {e}")
            record["outcome"] = "failed"
            record["failureReason"] = str(e)
            raise

        finally:
            # ── Step 6: 提交生产记录（无论成功/失败均提交）
            await self.agent.submit_device_record(record)
            log.info(f"  ✓ Device record submitted")

        return record

    async def _inject_symmetric_keys(
        self, adapter, batch_id: str, device_id: str, batch_config: dict
    ):
        """
        对称密钥安全注入（对应白皮书 Section 6.5）

        流程：
        1. 设备生成 ECDH 临时密钥对
        2. EdgeHSM 与设备完成 ECDH 密钥协商，派生会话密钥
        3. EdgeHSM 用会话密钥加密对称密钥
        4. 加密载荷通过 Programming Station 传递（Programming Station 看不到明文）
        5. 设备在安全边界内解密，获得对称密钥
        """
        # 设备生成 ECDH 临时公钥
        device_ecdh_public_key = await adapter.generate_ecdh_ephemeral_key()

        # Factory Service Agent 转发给 EdgeHSM 执行密钥协商 + 加密
        encrypted_keys = await self.agent.prepare_symmetric_key_injection(
            batch_id=batch_id,
            device_id=device_id,
            device_ecdh_public_key=device_ecdh_public_key,
            # EdgeHSM 生成加密载荷，Programming Station 只是搬运
        )

        # 将加密载荷发给设备解密（Programming Station 不知道明文）
        await adapter.receive_encrypted_symmetric_keys(encrypted_keys["encryptedPayload"])

    async def run_batch(self, batch_id: str, device_ports: list[str]):
        """批量配置多台设备"""
        log.info(f"Starting batch {batch_id} for {len(device_ports)} devices")
        results = []

        for port in device_ports:
            try:
                record = await self.provision_device(batch_id, port)
                results.append({"port": port, "outcome": record["outcome"]})
            except Exception as e:
                results.append({"port": port, "outcome": "failed", "error": str(e)})

        success = sum(1 for r in results if r["outcome"] == "success")
        log.info(f"Batch complete: {success}/{len(device_ports)} devices provisioned successfully")
        return results


# ── CLI 入口 ──────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="OBIS Programming Station CLI")
    parser.add_argument("--factory-service", default="http://localhost:3002", help="Factory Service URL")
    parser.add_argument("--station-id", required=True, help="Programming Station ID")
    parser.add_argument("--batch-id", required=True, help="Production Batch ID")
    parser.add_argument("--ports", nargs="+", required=True, help="Device USB ports")
    args = parser.parse_args()

    station = ProgrammingStation(args.factory_service, args.station_id)
    results = await station.run_batch(args.batch_id, args.ports)

    print(json.dumps(results, indent=2))
    failed = sum(1 for r in results if r["outcome"] != "success")
    sys.exit(1 if failed > 0 else 0)


if __name__ == "__main__":
    asyncio.run(main())
