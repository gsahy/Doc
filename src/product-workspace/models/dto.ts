/**
 * Product Workspace 层 DTO & 响应模型
 * 对外 API 响应类型，与 Prisma 生成类型解耦
 */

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
  activeVersionCount: number;
  activeBatchCount: number;
  createdAt: string;
}

export interface VersionSummary {
  id: string;
  versionNumber: string;
  status: string;
  firmwareVersion: string;
  createdBy: string;
  approvedBy?: string;
  approvedAt?: string;
  createdAt: string;
}

export interface BatchSummary {
  id: string;
  productVersionId: string;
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

export interface CreateWorkspaceDto {
  name: string;
  description?: string;
  environment?: "PRODUCTION" | "TESTING";
  governancePolicy: {
    maxQuantityPerBatch: number;
    batchValidityDays: number;
    versionApprovalMode: "manual" | "auto";
  };
}

export interface CreateVersionDto {
  versionNumber: string;
  firmwareAssetId: string;
  cryptoAssetIds: string[];
  deviceConfigId: string;
  programmingStationPackageId?: string;
  changeNotes?: string;
}

export interface CreateBatchDto {
  productVersionId: string;
  factoryId: string;
  authorizedQuantity: number;
  validityDays?: number;
  productionOrderRef?: string;
}
