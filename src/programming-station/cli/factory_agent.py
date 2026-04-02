"""
Factory Service Agent
Programming Station 与 Factory Service 之间的通信客户端
对应白皮书 Table 4-2: Factory Service Agent CLI
"""

import aiohttp
import json
import os
from typing import Optional


class FactoryServiceAgent:
    """
    Programming Station 本地 Agent
    负责与 Factory Service 进行认证通信
    """

    def __init__(self, factory_service_url: str, station_id: str):
        self.base_url = factory_service_url.rstrip("/")
        self.station_id = station_id
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={
                    "X-Station-ID": self.station_id,
                    "Content-Type": "application/json",
                }
            )
        return self._session

    async def get_batch_config(self, batch_id: str) -> Optional[dict]:
        """
        从 Factory Service 获取批次配置
        Programming Station 需认证后才能拉取（Section 4.5）
        """
        session = await self._get_session()
        async with session.get(f"{self.base_url}/api/v1/batches/{batch_id}/config") as resp:
            if resp.status == 404:
                return None
            resp.raise_for_status()
            return await resp.json()

    async def download_firmware(self, batch_id: str, expected_checksum: str) -> str:
        """
        下载固件到本地临时路径
        验证 checksum 确保完整性
        """
        import tempfile, hashlib

        session = await self._get_session()
        async with session.get(f"{self.base_url}/api/v1/batches/{batch_id}/firmware") as resp:
            resp.raise_for_status()
            fw_bytes = await resp.read()

        # 验证 checksum
        actual = "sha256:" + hashlib.sha256(fw_bytes).hexdigest()
        if actual != expected_checksum:
            raise ValueError(f"Firmware checksum mismatch: expected {expected_checksum}, got {actual}")

        # 写入临时文件
        tmp = tempfile.NamedTemporaryFile(suffix=".bin", delete=False)
        tmp.write(fw_bytes)
        tmp.close()
        return tmp.name

    async def sign_device_csr(
        self,
        batch_id: str,
        csr_pem: str,
        device_serial_number: str,
        attestation: Optional[str] = None,
    ) -> dict:
        """
        CSR → Factory Service → EdgeHSM → 证书
        对应白皮书 Section 6.4: CSR generation and submission
        """
        session = await self._get_session()
        payload = {
            "batchId": batch_id,
            "csrPem": csr_pem,
            "deviceSerialNumber": device_serial_number,
        }
        if attestation:
            payload["attestationSignature"] = attestation

        async with session.post(
            f"{self.base_url}/api/v1/certificates/sign",
            data=json.dumps(payload),
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def prepare_symmetric_key_injection(
        self,
        batch_id: str,
        device_id: str,
        device_ecdh_public_key: str,
    ) -> dict:
        """
        触发 EdgeHSM 进行 ECDH 密钥协商 + 对称密钥加密
        返回的 encryptedPayload 由 Programming Station 转发给设备
        Programming Station 不知道明文内容（对应白皮书 Section 6.5）
        """
        session = await self._get_session()
        async with session.post(
            f"{self.base_url}/api/v1/symmetric-keys/prepare-injection",
            data=json.dumps({
                "batchId": batch_id,
                "deviceId": device_id,
                "deviceEcdhPublicKey": device_ecdh_public_key,
            }),
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def submit_device_record(self, record: dict) -> dict:
        """
        提交设备生产记录（Step 6）
        无论配置成功或失败均提交，保证完整审计链
        """
        session = await self._get_session()
        async with session.post(
            f"{self.base_url}/api/v1/records",
            data=json.dumps(record, default=str),
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
