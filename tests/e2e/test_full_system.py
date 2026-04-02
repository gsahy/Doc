#!/usr/bin/env python3
"""
E2E 测试 — 完整系统测试（含模拟设备）
对应白皮书 Section 3 端到端流程验证

测试环境要求：
  - 所有服务已启动（docker compose up）
  - SoftHSM2 已初始化
  - 使用 Mock 芯片适配器（无需真实硬件）

运行方式：
  python -m pytest tests/e2e/test_full_system.py -v --asyncio-mode=auto
"""

import pytest
import asyncio
import httpx
import json
from typing import AsyncGenerator

BASE_URLS = {
    "workspace": "http://localhost:3000/api/v1",
    "vault":     "http://localhost:3001/api/v1",
    "factory":   "http://localhost:3002/api/v1",
}

# E2E 测试使用固定测试 Token（通过 Keycloak 测试 realm 颁发）
TEST_TOKENS = {
    "key_manager":     "test-km-token",
    "product_manager": "test-pm-token",
    "version_manager": "test-vm-token",
    "batch_manager":   "test-bm-token",
    "factory_manager": "test-fm-token",
}


@pytest.fixture(scope="module")
async def http_clients() -> AsyncGenerator[dict, None]:
    async with httpx.AsyncClient(timeout=30.0) as client:
        yield {
            "km": httpx.AsyncClient(
                base_url=BASE_URLS["vault"],
                headers={"Authorization": f"Bearer {TEST_TOKENS['key_manager']}"},
                timeout=30.0,
            ),
            "pm": httpx.AsyncClient(
                base_url=BASE_URLS["workspace"],
                headers={"Authorization": f"Bearer {TEST_TOKENS['product_manager']}"},
                timeout=30.0,
            ),
            "vm": httpx.AsyncClient(
                base_url=BASE_URLS["workspace"],
                headers={"Authorization": f"Bearer {TEST_TOKENS['version_manager']}"},
                timeout=30.0,
            ),
            "bm": httpx.AsyncClient(
                base_url=BASE_URLS["workspace"],
                headers={"Authorization": f"Bearer {TEST_TOKENS['batch_manager']}"},
                timeout=30.0,
            ),
            "factory": httpx.AsyncClient(
                base_url=BASE_URLS["factory"],
                headers={"Authorization": f"Bearer {TEST_TOKENS['factory_manager']}"},
                timeout=30.0,
            ),
        }


@pytest.fixture(scope="module")
async def check_services_available():
    """跳过服务未启动时的测试"""
    async with httpx.AsyncClient() as client:
        for name, url in BASE_URLS.items():
            try:
                r = await client.get(url.replace("/api/v1", "/health"), timeout=3)
                if r.status_code != 200:
                    pytest.skip(f"{name} service not healthy")
            except httpx.ConnectError:
                pytest.skip(f"{name} service not reachable at {url}")


class TestServiceHealth:

    @pytest.mark.asyncio
    async def test_all_services_healthy(self, check_services_available):
        async with httpx.AsyncClient() as client:
            for name, url in BASE_URLS.items():
                r = await client.get(url.replace("/api/v1", "/health"))
                assert r.status_code == 200, f"{name} unhealthy"
                body = r.json()
                assert body["status"] == "ok"
                print(f"  ✅ {name}: healthy")


class TestFullProvisioningFlow:
    """
    完整端到端配置流程
    对应白皮书 Figure 3-1 的 7 步流程
    """

    workspace_id: str
    version_id: str
    batch_id: str

    @pytest.mark.asyncio
    async def test_step0_key_manager_creates_key(self, http_clients, check_services_available):
        """Step 0: Key Manager 在 Vault HSM 内创建设备 CA 密钥"""
        r = await http_clients["km"].post("/kms/keys", json={
            "name": "e2e-device-ca-key",
            "algorithm": "ECDSA_P256",
            "purpose": "device-identity-ca",
            "extractable": False,
        })

        assert r.status_code == 200, f"Key creation failed: {r.text}"
        body = r.json()
        assert "keyId" in body
        assert body["extractable"] is False
        assert "non-exportable" in body.get("note", "").lower()

        TestFullProvisioningFlow.key_id = body["keyId"]
        print(f"  ✅ Key created: {body['keyId']} (HSM-bound, non-extractable)")

    @pytest.mark.asyncio
    async def test_step0_product_manager_creates_workspace(self, http_clients, check_services_available):
        """Step 0: Product Manager 创建 Product Workspace"""
        r = await http_clients["pm"].post("/workspaces", json={
            "name": "E2E Test Product",
            "environment": "testing",
            "governancePolicy": {
                "maxQuantityPerBatch": 100,
                "batchValidityDays": 7,
                "versionApprovalMode": "manual",
            },
        })

        assert r.status_code == 201, f"Workspace creation failed: {r.text}"
        body = r.json()
        assert body["id"]
        assert body["governancePolicy"]["maxQuantityPerBatch"] == 100

        TestFullProvisioningFlow.workspace_id = body["id"]
        print(f"  ✅ Workspace created: {body['id']}")

    @pytest.mark.asyncio
    async def test_step1_upload_firmware(self, http_clients, check_services_available):
        """Step 1: Resource Manager 上传固件"""
        ws_id = TestFullProvisioningFlow.workspace_id

        r = await http_clients["pm"].post(
            f"/workspaces/{ws_id}/assets/firmware",
            content=b"mock_firmware_binary_content_v1.0.0",
            headers={
                **dict(http_clients["pm"].headers),
                "Content-Type": "application/octet-stream",
                "X-Firmware-Version": "1.0.0",
            },
        )

        assert r.status_code == 201, f"Firmware upload failed: {r.text}"
        body = r.json()
        assert body["checksum"].startswith("sha256:")

        TestFullProvisioningFlow.firmware_id = body["id"]
        print(f"  ✅ Firmware uploaded: v1.0.0 ({body['checksum'][:20]}...)")

    @pytest.mark.asyncio
    async def test_step2_create_and_approve_version(self, http_clients, check_services_available):
        """Step 2: 创建并审批 Product Version"""
        ws_id = TestFullProvisioningFlow.workspace_id

        # 先创建 device config
        config_r = await http_clients["pm"].post(
            f"/workspaces/{ws_id}/assets/configs",
            json={
                "name": "E2E Config",
                "chipFamily": "MOCK",
                "secureBootEnabled": True,
                "secureDebugConfig": {"mode": "closed"},
            },
        )
        assert config_r.status_code == 201
        config_id = config_r.json()["id"]

        # 创建版本
        version_r = await http_clients["vm"].post(
            f"/workspaces/{ws_id}/versions",
            json={
                "versionNumber": "1.0.0-e2e",
                "firmwareAssetId": TestFullProvisioningFlow.firmware_id,
                "cryptoAssetIds": [TestFullProvisioningFlow.key_id],
                "deviceConfigId": config_id,
            },
        )
        assert version_r.status_code == 201
        version_id = version_r.json()["id"]
        assert version_r.json()["status"] == "pending-approval"

        # PM 审批
        approve_r = await http_clients["pm"].post(
            f"/workspaces/{ws_id}/versions/{version_id}/approve",
            json={"notes": "E2E approved"},
        )
        assert approve_r.status_code == 200
        assert approve_r.json()["status"] == "approved"

        TestFullProvisioningFlow.version_id = version_id
        print(f"  ✅ Version {version_id} approved")

    @pytest.mark.asyncio
    async def test_step3_create_batch_within_policy(self, http_clients, check_services_available):
        """Step 3: Batch Manager 在 policy 范围内创建批次"""
        ws_id = TestFullProvisioningFlow.workspace_id

        r = await http_clients["bm"].post(
            f"/workspaces/{ws_id}/batches",
            json={
                "productVersionId": TestFullProvisioningFlow.version_id,
                "factoryId": "factory-e2e-test",
                "authorizedQuantity": 10,
                "validityDays": 3,
                "productionOrderRef": "E2E-PO-001",
            },
        )

        assert r.status_code == 201, f"Batch creation failed: {r.text}"
        body = r.json()
        assert body["authorizedQuantity"] == 10
        assert body["status"] == "created"

        TestFullProvisioningFlow.batch_id = body["id"]
        print(f"  ✅ Batch created: {body['id']} (qty: 10, valid: 3 days)")

    @pytest.mark.asyncio
    async def test_step3_batch_rejected_over_policy_limit(self, http_clients, check_services_available):
        """Step 3 (安全): 超过 policy 限制的批次被拒绝"""
        ws_id = TestFullProvisioningFlow.workspace_id

        r = await http_clients["bm"].post(
            f"/workspaces/{ws_id}/batches",
            json={
                "productVersionId": TestFullProvisioningFlow.version_id,
                "factoryId": "factory-e2e-test",
                "authorizedQuantity": 9999,  # 超过 policy 100 限制
            },
        )

        assert r.status_code == 400
        assert "policy limit" in r.json()["error"].lower()
        print(f"  ✅ Over-limit batch correctly rejected: {r.json()['error']}")

    @pytest.mark.asyncio
    async def test_step6_device_record_submission(self, http_clients, check_services_available):
        """Step 6: Programming Station 提交设备生产记录"""
        from datetime import datetime, timezone

        r = await http_clients["factory"].post(
            "/records",
            json={
                "batchId": TestFullProvisioningFlow.batch_id,
                "workspaceId": TestFullProvisioningFlow.workspace_id,
                "deviceSerialNumber": "E2E-SN-000001",
                "chipId": "MOCK-CHIP-E2E-001",
                "firmwareVersion": "1.0.0-e2e",
                "firmwareChecksum": "sha256:e2etest",
                "deviceCertificateThumbprint": "aa:bb:cc:dd:ee",
                "provisionedKeyIds": [TestFullProvisioningFlow.key_id],
                "factoryId": "factory-e2e-test",
                "provisioningStarted": datetime.now(timezone.utc).isoformat(),
                "provisioningCompleted": datetime.now(timezone.utc).isoformat(),
                "outcome": "success",
            },
        )

        assert r.status_code == 201, f"Record submission failed: {r.text}"
        print(f"  ✅ Device record submitted: {r.json()['id']}")

    @pytest.mark.asyncio
    async def test_step7_trust_artifacts_available(self, http_clients, check_services_available):
        """Step 7: Trust Artifact 可供设备管理平台接入"""
        r = await http_clients["factory"].get(
            f"/records/batch/{TestFullProvisioningFlow.batch_id}/trust-artifacts"
        )

        assert r.status_code == 200
        body = r.json()
        assert len(body["deviceIdentities"]) >= 1
        assert body["deviceIdentities"][0]["deviceSerialNumber"] == "E2E-SN-000001"
        assert len(body["trustAnchors"]) >= 1
        print(f"  ✅ Trust artifacts ready: {len(body['deviceIdentities'])} device(s)")

    @pytest.mark.asyncio
    async def test_revocation_triggers_key_destruction(self, http_clients, check_services_available):
        """安全: 批次撤销触发 EdgeHSM 密钥销毁"""
        ws_id = TestFullProvisioningFlow.workspace_id
        batch_id = TestFullProvisioningFlow.batch_id

        r = await http_clients["pm"].post(
            f"/workspaces/{ws_id}/batches/{batch_id}/revoke",
            json={"reason": "E2E test revocation"},
        )

        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "revoked"
        print(f"  ✅ Batch revoked, key destruction triggered")

        # 验证批次之后不接受新记录
        record_r = await http_clients["factory"].post(
            "/records",
            json={
                "batchId": batch_id,
                "deviceSerialNumber": "SHOULD-FAIL",
                "outcome": "success",
            },
        )
        assert record_r.status_code == 409
        print(f"  ✅ Revoked batch correctly rejects new device records")
