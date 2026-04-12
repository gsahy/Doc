/**
 * Module Service — Module 生命周期管理
 *
 * Chip → Module 化改造（PDR-MOD-001/004）
 * 白皮书 §4.3.1：资产以 Module 为粒度组织
 *
 * Module 是产品功能模组的抽象：
 *   - 产品语义层：Module 名称（OEM 定义，如 "Module_A"、"BLE 安全模组"）
 *   - 技术约束层：绑定芯片（Vendor / Series / Part，可变，变更需 audit）
 */

import type { Database } from "../../common/middleware/db.plugin";
import type { AuditLogger } from "../../common/middleware/audit.plugin";
import type { ScriptConflictResult } from "../models/dto";

const MODULE_COLOR_SEQUENCE = ["blue", "green", "orange", "purple", "teal", "red"];

interface CreateModuleInput {
  workspaceId: string;
  name: string;
  description?: string;
  chipVendor?: string;
  chipSeries?: string;
  chipPart?: string;
  colorToken?: string;
  createdBy: string;
}

interface UpdateModuleInput {
  moduleId: string;
  workspaceId: string;
  name?: string;
  description?: string;
  chipVendor?: string;
  chipSeries?: string;
  chipPart?: string;
  updatedBy: string;
}

export class ModuleService {
  constructor(
    private db: Database,
    private audit: AuditLogger
  ) {}

  // ── 创建 Module ──────────────────────────────────────────────

  async create(input: CreateModuleInput) {
    // 校验：Module 名称在该 Workspace 内唯一
    const existing = await this.db.module.findFirst({
      where: { workspaceId: input.workspaceId, name: input.name },
    });
    if (existing) {
      throw new Error(`Module "${input.name}" already exists in this workspace.`);
    }

    // 自动分配排序顺序（BR-S1-04：Tab 按创建时间升序）
    const count = await this.db.module.count({ where: { workspaceId: input.workspaceId } });

    // 自动分配色点（若未指定）
    const colorToken = input.colorToken ?? MODULE_COLOR_SEQUENCE[count % MODULE_COLOR_SEQUENCE.length];

    const module = await this.db.module.create({
      data: {
        workspaceId: input.workspaceId,
        name: input.name,
        description: input.description,
        chipVendor: input.chipVendor,
        chipSeries: input.chipSeries,
        chipPart: input.chipPart,
        colorToken,
        sortOrder: count,   // 按创建顺序排列
        createdBy: input.createdBy,
      },
    });

    await this.audit.record("MODULE_CREATED", {
      moduleId: module.id,
      workspaceId: input.workspaceId,
      moduleName: module.name,
      chipVendor: input.chipVendor,
      chipSeries: input.chipSeries,
      chipPart: input.chipPart,
      actorId: input.createdBy,
    });

    return module;
  }

  // ── 更新 Module（芯片绑定变更产生 audit log，缓解 R3 风险）────

  async update(input: UpdateModuleInput) {
    const module = await this.db.module.findFirst({
      where: { id: input.moduleId, workspaceId: input.workspaceId },
    });
    if (!module) throw new Error("Module not found");

    // 芯片绑定变更检测（R3 缓解措施：变更产生 audit log）
    const chipChanged =
      (input.chipVendor !== undefined && input.chipVendor !== module.chipVendor) ||
      (input.chipSeries !== undefined && input.chipSeries !== module.chipSeries) ||
      (input.chipPart !== undefined && input.chipPart !== module.chipPart);

    const updated = await this.db.module.update({
      where: { id: input.moduleId },
      data: {
        name: input.name ?? module.name,
        description: input.description ?? module.description,
        chipVendor: input.chipVendor ?? module.chipVendor,
        chipSeries: input.chipSeries ?? module.chipSeries,
        chipPart: input.chipPart ?? module.chipPart,
      },
    });

    if (chipChanged) {
      // R3 风险缓解：芯片绑定变更记录前后值，用于审计
      await this.audit.record("MODULE_CHIP_BINDING_CHANGED", {
        moduleId: module.id,
        workspaceId: input.workspaceId,
        moduleName: module.name,
        before: {
          chipVendor: module.chipVendor,
          chipSeries: module.chipSeries,
          chipPart: module.chipPart,
        },
        after: {
          chipVendor: updated.chipVendor,
          chipSeries: updated.chipSeries,
          chipPart: updated.chipPart,
        },
        actorId: input.updatedBy,
      });
    }

    return updated;
  }

  // ── 列出 Workspace 下所有 Module（含聚合统计）────────────────

  async list(workspaceId: string) {
    const modules = await this.db.module.findMany({
      where: { workspaceId },
      orderBy: { sortOrder: "asc" },   // BR-S1-04：Tab 按创建时间升序
    });

    // 聚合各 Module 的版本/批次统计（Overview 卡片用）
    const enriched = await Promise.all(
      modules.map(async (mod: (typeof modules)[number]) => {
        const [activeVersionCount, activeBatchCount] = await Promise.all([
          this.db.productVersion.count({
            where: { moduleId: mod.id, status: "APPROVED" },
          }),
          this.db.productionBatch.count({
            where: {
              productVersion: { moduleId: mod.id },
              status: { in: ["AUTHORIZED", "DELIVERED", "ACTIVE"] },
            },
          }),
        ]);
        return { ...mod, activeVersionCount, activeBatchCount };
      })
    );

    return enriched;
  }

  // ── 多脚本冲突检测（S5 Warning Banner，BR-S5-02）──────────────
  // GET /workspaces/:workspaceId/modules/:moduleId/scripts/active-conflict

  async checkScriptConflict(
    workspaceId: string,
    moduleId: string
  ): Promise<ScriptConflictResult> {
    // 查询该 Module 下所有 Active 状态的 Factory Tooling 脚本
    const activeScripts = await this.db.factoryTooling.findMany({
      where: {
        workspaceId,
        moduleId,
        status: "ACTIVE",
      },
      select: { id: true, name: true, version: true, scriptType: true, activatedAt: true },
    });

    // 按 scriptType 分组，找出有 ≥2 个的类型
    const byType = new Map<string, typeof activeScripts>();
    for (const script of activeScripts) {
      const arr = byType.get(script.scriptType) ?? [];
      arr.push(script);
      byType.set(script.scriptType, arr);
    }

    const conflictingScripts = [...byType.entries()]
      .filter(([, scripts]) => scripts.length >= 2)
      .map(([scriptType, scripts]) => ({
        scriptType,
        scripts: scripts.map((s: (typeof activeScripts)[number]) => ({
          id: s.id,
          name: s.name,
          version: s.version,
          activatedAt: s.activatedAt?.toISOString() ?? "",
        })),
      }));

    return {
      hasConflict: conflictingScripts.length > 0,
      conflictingScripts,
    };
  }
}
