"""
共享 OTA 更新服务
对应白皮书 Section 6.5 — OTA 密钥用途

智能家居 vs 工业监控的 OTA 策略差异：
┌──────────────┬──────────────────────────────┬───────────────────────────────┐
│              │ 智能家居                      │ 工业监控                      │
├──────────────┼──────────────────────────────┼───────────────────────────────┤
│ 触发方式     │ 后台静默推送                  │ 维护窗口内，需人工授权         │
│ OTA 密钥     │ 共享产品密钥（同产品共用）     │ 每设备独立密钥（更高安全级别） │
│ 回滚         │ 设备端自动回滚               │ 双 Bank 安全回滚 + 现场确认    │
│ 失败处理     │ 自动回滚，后台重试            │ 停止 campaign，告警，人工介入  │
│ 合规         │ EU CRA                       │ IEC 62443 + 变更管理流程       │
└──────────────┴──────────────────────────────┴───────────────────────────────┘
"""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Optional


class OtaScenario(str, Enum):
    SMART_HOME = "smart_home"
    INDUSTRIAL = "industrial"


@dataclass
class OtaPackage:
    version: str
    product_sku: str
    scenario: OtaScenario
    firmware_url: str
    sha256: str
    size_bytes: int
    release_notes: str
    mandatory: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class OtaCampaign:
    campaign_id: str
    package: OtaPackage
    target_device_ids: list
    scenario: OtaScenario
    maintenance_window_start: Optional[str] = None
    maintenance_window_end: Optional[str] = None
    pending: list = field(default_factory=list)
    in_progress: list = field(default_factory=list)
    completed: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def progress_pct(self) -> float:
        total = len(self.target_device_ids)
        return round(len(self.completed) / total * 100, 1) if total else 0.0


class OtaService:
    def __init__(self, storage_path: str = "./ota-packages"):
        self._storage = Path(storage_path)
        self._storage.mkdir(exist_ok=True)
        self._campaigns: dict = {}
        self._packages: dict = {}

    def register_package(self, pkg: OtaPackage) -> str:
        key = f"{pkg.product_sku}:{pkg.version}"
        self._packages[key] = pkg
        print(f"[OTA] Package registered: {pkg.product_sku} v{pkg.version} ({pkg.scenario})")
        return key

    async def push_smart_home_ota(self, package: OtaPackage, device_ids: list) -> OtaCampaign:
        """
        智能家居 OTA：后台静默推送
        设备用共享 OTA 密钥（OBIS 注入）验证固件包完整性
        """
        campaign_id = f"smh-ota-{int(time.time())}"
        campaign = OtaCampaign(
            campaign_id=campaign_id,
            package=package,
            target_device_ids=device_ids,
            scenario=OtaScenario.SMART_HOME,
            pending=list(device_ids),
        )
        self._campaigns[campaign_id] = campaign

        for device_id in device_ids:
            # MQTT publish to smarthome/{device_id}/ota
            print(f"    → OTA v{package.version} notified: {device_id}")

        # 模拟设备静默应用
        await asyncio.sleep(0.2)
        campaign.completed = list(device_ids)
        campaign.pending = []
        print(f"[OTA] Smart Home campaign {campaign_id}: {len(device_ids)} devices updated")
        return campaign

    async def schedule_industrial_ota(
        self,
        package: OtaPackage,
        device_ids: list,
        maintenance_window_start: str,
        maintenance_window_end: str,
        authorized_by: str,
    ) -> OtaCampaign:
        """
        工业 OTA：维护窗口计划
        每设备使用独立 OTA 密钥（OBIS 注入），不自动应用，等待人工授权
        """
        campaign_id = f"ind-ota-{int(time.time())}"
        campaign = OtaCampaign(
            campaign_id=campaign_id,
            package=package,
            target_device_ids=device_ids,
            scenario=OtaScenario.INDUSTRIAL,
            maintenance_window_start=maintenance_window_start,
            maintenance_window_end=maintenance_window_end,
            pending=list(device_ids),
        )
        self._campaigns[campaign_id] = campaign

        # 写入变更管理记录（IEC 62443 合规要求）
        record = {
            "change_id": campaign_id,
            "type": "firmware_update",
            "product_sku": package.product_sku,
            "to_version": package.version,
            "affected_devices": len(device_ids),
            "authorized_by": authorized_by,
            "window": f"{maintenance_window_start} → {maintenance_window_end}",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        (self._storage / f"change-{campaign_id}.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False)
        )

        print(
            f"[OTA] Industrial campaign {campaign_id}: {len(device_ids)} devices scheduled\n"
            f"      Window: {maintenance_window_start} → {maintenance_window_end}\n"
            f"      Change record written ✓"
        )
        return campaign

    async def execute_industrial_ota_in_window(self, campaign_id: str):
        """逐台执行工业 OTA，一台失败则停止"""
        campaign = self._campaigns.get(campaign_id)
        if not campaign:
            raise ValueError(f"Campaign not found: {campaign_id}")

        print(f"\n[OTA] Executing industrial campaign {campaign_id}...")
        for device_id in list(campaign.pending):
            campaign.pending.remove(device_id)
            campaign.in_progress.append(device_id)
            print(f"  Updating {device_id}...")

            await asyncio.sleep(0.3)  # 模拟 OTA 过程
            success = True  # 模拟成功

            campaign.in_progress.remove(device_id)
            if success:
                campaign.completed.append(device_id)
                print(f"  ✅ {device_id} → v{campaign.package.version}")
            else:
                campaign.failed.append(device_id)
                print(f"  ❌ {device_id}: FAILED — stopping campaign (industrial safety)")
                break

    def get_campaign_status(self, campaign_id: str) -> Optional[dict]:
        c = self._campaigns.get(campaign_id)
        if not c:
            return None
        return {
            "campaign_id": campaign_id,
            "scenario": c.scenario,
            "version": c.package.version,
            "progress_pct": c.progress_pct,
            "completed": len(c.completed),
            "failed": len(c.failed),
            "pending": len(c.pending),
        }


async def run_ota_demo():
    svc = OtaService()

    smh_pkg = OtaPackage(
        version="1.2.0", product_sku="SP-16A-EU-V2",
        scenario=OtaScenario.SMART_HOME,
        firmware_url="https://ota.example.com/SP-16A/1.2.0.bin",
        sha256="sha256:" + "a" * 64, size_bytes=512*1024,
        release_notes="安全补丁 + 功率计量精度优化", mandatory=True,
    )
    ind_pkg = OtaPackage(
        version="2.2.0", product_sku="IS-S200-RS485",
        scenario=OtaScenario.INDUSTRIAL,
        firmware_url="https://ota.example.com/IS-S200/2.2.0.bin",
        sha256="sha256:" + "b" * 64, size_bytes=256*1024,
        release_notes="振动检测算法优化 + IEC 62443 审计增强",
    )
    svc.register_package(smh_pkg)
    svc.register_package(ind_pkg)

    print("\n=== Smart Home OTA (silent push) ===")
    c1 = await svc.push_smart_home_ota(smh_pkg, [f"smarthome-smart_plug-{i:04d}" for i in range(1, 6)])
    print(f"Progress: {c1.progress_pct}% ({len(c1.completed)}/{len(c1.target_device_ids)})")

    print("\n=== Industrial OTA (maintenance window) ===")
    c2 = await svc.schedule_industrial_ota(
        ind_pkg, [f"IS-S200-{i:05d}" for i in range(1, 4)],
        "2026-04-01T02:00:00+08:00", "2026-04-01T05:00:00+08:00",
        authorized_by="ops-engineer-001",
    )
    await svc.execute_industrial_ota_in_window(c2.campaign_id)
    print(f"Final: {svc.get_campaign_status(c2.campaign_id)}")


if __name__ == "__main__":
    asyncio.run(run_ota_demo())
