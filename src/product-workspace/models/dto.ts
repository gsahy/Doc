/**
 * Product Workspace 层 DTO & 响应模型
 * 对外 API 响应类型，与 Prisma 生成类型解耦
 *
 * Chip → Module 化改造（PDR-MOD-001/004）：
 * - 新增 ModuleSummary / CreateModuleDto
 * - VersionSummary / CreateVersionDto 增加 moduleId
 * - BatchSummary / CreateBatchDto 通过 productVersionId 隐含 moduleId（无需独立字段）
 */

// ── Module DTO ──────────────────────────────────────────────────

export interface ModuleSummary {
  id: string;
  workspaceId: string;
  name: string;                    // 产品语义名（如 "Module_A"）
  description?: string;
  // 绑定芯片信息（技术约束层）
  chipVendor?: string;             // 如 "Telink" / "Espressif" / "Silicon Labs"
  chipSeries?: string;             // 如 "TLSR 92X" / "EFR32MG2x"
  chipPart?: string;               // 如 "TLSR 9268J" / "EFR32MG24B"
  colorToken: string;              // UI 色点：blue / green / orange
  sortOrder: number;
  createdAt: string;
  // 聚合统计（Overview 卡片用）
  activeVersionCount?: number;
  activeBatchCount?: number;
  authorizedQuantity?: number;
  maxQuantity?: number;
}

export interface CreateModuleDto {
  name: string;                    // 用户填写的 Module 名称（产品语义）
  description?: string;
  // 绑定芯片（可选，来自 Add Module 弹窗中的 Vendor/Series/Part 三级选择）
  chipVendor?: string;
  chipSeries?: string;
  chipPart?: string;
  colorToken?: string;             // 若不传，由后端按顺序分配（blue → green → orange → ...）
}

export interface UpdateModuleDto {
  name?: string;
  description?: string;
  chipVendor?: string;
  chipSeries?: string;
  chipPart?: string;
  // 注意：chipPart 变更需 Product Manager 审批（PDR-MOD-003 缓解 R3 风险）
}

// ── Workspace DTO ───────────────────────────────────────────────

export interface WorkspaceSummary {
  id: string;
  name: string;
  environment: "PRODUCTION" | "TESTING";
  governancePolicy: {
    maxQuantityPerBatch: number;
    batchValidityDays: number;
    versionApprovalMode: "manual" | "auto";
  };
  memberCount: number;
  modules: ModuleSummary[];        // Chip → Module 化：Workspace 含 Module 列表
  activeVersionCount: number;
  activeBatchCount: number;
  createdAt: string;
}

// ── Version DTO ─────────────────────────────────────────────────

export interface VersionSummary {
  id: string;
  workspaceId: string;
  moduleId: string;                // Module 绑定（1:1）
  moduleName: string;              // 冗余展示字段，避免前端二次查询
  moduleColorToken: string;        // 用于列表行色点展示
  versionNumber: string;
  status: string;
  firmwareVersion: string;
  createdBy: string;
  approvedBy?: string;
  approvedAt?: string;
  createdAt: string;
  batchCount?: number;             // 基于此 Version 创建的批次数量
}

export interface CreateVersionDto {
  moduleId: string;                // 必填：先选 Module，Version 1:1 绑定 Module
  versionNumber: string;
  firmwareAssetId: string;
  cryptoAssetIds: string[];
  deviceConfigId: string;
  programmingStationPackageId?: string;
  changeNotes?: string;
  // copyFromVersionId?: string;   // Copy from history Module（同 moduleId 的历史版本）
  copyFromVersionId?: string;
}

// ── Batch DTO ───────────────────────────────────────────────────
// PDR-MOD-004：Batch 通过 productVersionId 隐含 moduleId
// Version 与 Module 1:1 绑定，无需独立 moduleId 字段
// Create Batch 时：选择 Version（含 Module 信息）→ Module 已确定

export interface BatchSummary {
  id: string;
  workspaceId: string;
  productVersionId: string;
  // Module 信息由 productVersion 展开提供（用于 Batch 列表 Module 列展示）
  moduleId: string;
  moduleName: string;
  moduleColorToken: string;
  factoryId: string;
  authorizedQuantity: number;
  provisionedCount: number;
  progressPercent: number;
  validFrom: string;
  validUntil: string;
  status: string;
  productionOrderRef?: string;
  createdAt: string;
}

export interface CreateBatchDto {
  productVersionId: string;        // Version 1:1 绑定 Module，此处无需 moduleId（PDR-MOD-004）
  factoryId: string;
  authorizedQuantity: number;
  validityDays?: number;
  productionOrderRef?: string;
  // 注：后端在创建 Batch 时从 productVersion.moduleId 自动获取 Module 信息
  //     无需前端显式传递 moduleId，避免 Version 与 Module 绑定关系被前端绕过
}

// ── Script Conflict Check DTO（S5 多脚本检测，BR-S5-02）──────────

export interface ScriptConflictResult {
  hasConflict: boolean;
  conflictingScripts: Array<{
    scriptType: string;            // "programming_script" | "attachment_file"
    scripts: Array<{
      id: string;
      name: string;
      version: string;
      activatedAt: string;
    }>;
  }>;
}

export interface CreateWorkspaceDto {
  name: string;
  description?: string;
  environment?: "PRODUCTION" | "TESTING";
  governancePolicy: {
    maxQuantityPerBatch: number;
    batchValidityDays: number;
    versionApprovalMode: "manual" | "auto";
  };
  // 创建 Workspace 时可选择同时创建初始 Module
  initialModules?: CreateModuleDto[];
}
