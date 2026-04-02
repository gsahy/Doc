/**
 * OBIS 核心数据模型
 * 对应白皮书 Section 4–5 的概念模型
 */

// ─────────────────────────────────────────
// 租户 & 角色模型 (Section 5)
// ─────────────────────────────────────────

export enum TenantRole {
  TENANT_ADMIN = "tenant-admin",
  KEY_MANAGER = "key-manager",
  PRODUCT_MANAGER = "product-manager",
  FACTORY_MANAGER = "factory-manager",
  NORMAL_USER = "normal-user",
}

export enum WorkspaceRole {
  RESOURCE_MANAGER = "resource-manager",
  VERSION_MANAGER = "version-manager",
  BATCH_MANAGER = "batch-manager",
  NORMAL_MEMBER = "normal-member",
}

export interface Tenant {
  id: string;
  name: string;
  createdAt: Date;
}

export interface User {
  id: string;
  tenantId: string;
  email: string;
  tenantRole: TenantRole;
}

// ─────────────────────────────────────────
// 产品工作空间 (Section 4.3)
// ─────────────────────────────────────────

export enum WorkspaceEnvironment {
  PRODUCTION = "production",
  TESTING = "testing",
}

export interface ProductWorkspace {
  id: string;
  tenantId: string;
  name: string;
  description?: string;
  environment: WorkspaceEnvironment;
  governancePolicy: ProductionGovernancePolicy;
  createdBy: string; // Product Manager user ID
  createdAt: Date;
  updatedAt: Date;
}

export interface ProductionGovernancePolicy {
  maxQuantityPerBatch: number;         // 每批次最大设备数量
  batchValidityDays: number;           // 批次授权有效期（天）
  versionApprovalMode: "manual" | "auto"; // 版本审批模式
  allowedFactoryIds?: string[];        // 可授权的工厂白名单
}

// ─────────────────────────────────────────
// 数字资产 (Section 4.3.1)
// ─────────────────────────────────────────

export interface FirmwareAsset {
  id: string;
  workspaceId: string;
  name: string;
  version: string;
  checksum: string;       // SHA-256
  storageUrl: string;     // S3/MinIO 路径
  uploadedBy: string;
  uploadedAt: Date;
}

export interface CryptoAsset {
  id: string;
  workspaceId: string;
  keyId: string;           // Vault HSM 内的密钥引用（不含实际密钥材料）
  keyType: "asymmetric" | "symmetric";
  purpose: "device-identity" | "ota" | "content-protection" | "secure-debug";
  grantedByKeyManagerId: string;
  grantedAt: Date;
}

export interface DeviceConfig {
  id: string;
  workspaceId: string;
  name: string;
  chipFamily: string;
  secureBootEnabled: boolean;
  secureDebugConfig: Record<string, unknown>;
  customFields: Record<string, unknown>;
}

// ─────────────────────────────────────────
// 产品版本 (Section 4.3.2)
// ─────────────────────────────────────────

export enum VersionStatus {
  DRAFT = "draft",
  PENDING_APPROVAL = "pending-approval",
  APPROVED = "approved",
  REJECTED = "rejected",
  DEPRECATED = "deprecated",
}

export interface ProductVersion {
  id: string;
  workspaceId: string;
  versionNumber: string;
  status: VersionStatus;
  firmwareAssetId: string;
  cryptoAssetIds: string[];
  deviceConfigId: string;
  programmingStationPackageId: string;
  createdBy: string;       // Version Manager
  submittedAt?: Date;
  approvedBy?: string;     // Product Manager
  approvedAt?: Date;
  rejectionReason?: string;
  createdAt: Date;
}

// ─────────────────────────────────────────
// 生产批次 (Section 3, Step 3)
// ─────────────────────────────────────────

export enum BatchStatus {
  CREATED = "created",
  AUTHORIZED = "authorized",
  DELIVERED = "delivered",
  ACTIVE = "active",
  COMPLETED = "completed",
  EXPIRED = "expired",
  REVOKED = "revoked",
}

export interface ProductionBatch {
  id: string;
  workspaceId: string;
  productVersionId: string;
  factoryId: string;
  authorizedQuantity: number;
  provisionedCount: number;         // 已配置设备数
  validFrom: Date;
  validUntil: Date;
  status: BatchStatus;
  productionOrderRef?: string;      // 关联 ERP/MES 工单号
  createdBy: string;                // Batch Manager
  createdAt: Date;
  authorizationPackageId?: string;  // Vault 生成的授权包 ID
  revokedBy?: string;
  revokedAt?: Date;
  revokeReason?: string;
}

// ─────────────────────────────────────────
// 批次授权包 (Section 6.2)
// ─────────────────────────────────────────

export interface BatchAuthorizationPackage {
  id: string;
  batchId: string;
  factoryId: string;
  edgeHsmId: string;

  // 明文头（用于早期验证，无需解密）
  header: {
    packageVersion: string;
    targetFactoryId: string;
    edgeHsmId: string;
    batchId: string;
    issuedAt: Date;
    validUntil: Date;
    ephemeralPublicKey: string;  // ECDH 临时公钥 (base64)
  };

  // 外层加密载荷（工厂 Identity Key 解密）
  // 内层载荷（EdgeHSM 边界内解密）
  encryptedPayload: string;     // base64

  // Vault 数字签名
  vaultSignature: string;
  signedAt: Date;
}

// ─────────────────────────────────────────
// 设备生产记录 (Section 3, Step 6)
// ─────────────────────────────────────────

export interface DeviceProductionRecord {
  id: string;
  batchId: string;
  workspaceId: string;
  deviceSerialNumber: string;
  chipId: string;
  firmwareVersion: string;
  firmwareChecksum: string;
  deviceCertificateThumbprint: string;  // 不含私钥
  provisionedKeyIds: string[];          // 注入的密钥引用（无材料）
  factory: {
    id: string;
    name: string;
    programmingStationId: string;
  };
  timestamps: {
    provisioningStarted: Date;
    provisioningCompleted: Date;
  };
  outcome: "success" | "failed";
  failureReason?: string;
}

// ─────────────────────────────────────────
// 工厂 & EdgeHSM (Section 4.4.3, 6.1)
// ─────────────────────────────────────────

export interface Factory {
  id: string;
  tenantId: string;
  name: string;
  location: string;
  registeredBy: string;  // Factory Manager
  factoryIdentityCertificate?: string;  // 激活后颁发
  isActivated: boolean;
  activatedAt?: Date;
}

export enum EdgeHsmStatus {
  PRE_PERSONALIZED = "pre-personalized",
  ACTIVE = "active",
  LOCKED = "locked",
  DECOMMISSIONED = "decommissioned",
}

export interface EdgeHsm {
  id: string;
  factoryId: string;
  serialNumber: string;
  firmwareVersion: string;
  certificationLevel: "CC_EAL5_PLUS";
  identityCertificate: string;
  status: EdgeHsmStatus;
  activatedAt?: Date;
  lastSeenAt?: Date;
}
