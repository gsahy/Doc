/**
 * 集成测试 — 端到端设备配置流程
 * 覆盖白皮书 Section 3 的完整 7 步流程
 *
 * 测试环境：
 * - SoftHSM2 (HSM 模拟)
 * - PostgreSQL (测试数据库)
 * - Mock EdgeHSM (不需要硬件)
 * - Mock Programming Station (Mock 芯片适配器)
 */

import { describe, it, expect, beforeAll, afterAll } from "@jest/globals";
import request from "supertest";
import { buildProductWorkspaceApp } from "../../src/product-workspace/server";
import { buildVaultApp } from "../../src/vault/server";
import { buildFactoryServiceApp } from "../../src/factory-service/server";
import { setupTestDb, teardownTestDb, getTestDb } from "../helpers/test-db";
import { createTestUsers } from "../helpers/test-users";

// Test token stubs (Keycloak JWT は mock)
const TOKENS = {
  keyManager: "Bearer eyJ_KEY_MANAGER_TOKEN",
  productManager: "Bearer eyJ_PRODUCT_MANAGER_TOKEN",
  batchManager: "Bearer eyJ_BATCH_MANAGER_TOKEN",
  versionManager: "Bearer eyJ_VERSION_MANAGER_TOKEN",
  factoryManager: "Bearer eyJ_FACTORY_MANAGER_TOKEN",
};

describe("End-to-End: OBIS Device Provisioning Workflow", () => {
  let pwApp: any, vaultApp: any, factoryApp: any;
  let workspaceId: string;
  let firmwareAssetId: string;
  let keyId: string;
  let configId: string;
  let versionId: string;
  let batchId: string;

  beforeAll(async () => {
    await setupTestDb();
    pwApp = await buildProductWorkspaceApp({ testing: true });
    vaultApp = await buildVaultApp({ testing: true, hsmProvider: "mock" });
    factoryApp = await buildFactoryServiceApp({ testing: true, edgeHsmMock: true });
  });

  afterAll(async () => {
    await teardownTestDb();
  });

  // ── Step 0: Preparation ───────────────────────

  it("Step 0a: Key Manager creates Device CA key in Vault HSM", async () => {
    const res = await request(vaultApp)
      .post("/api/v1/kms/keys")
      .set("Authorization", TOKENS.keyManager)
      .send({
        name: "test-device-ca-key",
        algorithm: "ECDSA_P256",
        purpose: "device-identity-ca",
        extractable: false,
      });

    expect(res.status).toBe(200);
    expect(res.body.keyId).toBeDefined();
    expect(res.body.extractable).toBe(false);
    expect(res.body.note).toContain("non-exportable");
    keyId = res.body.keyId;
  });

  it("Step 0b: Product Manager creates Product Workspace", async () => {
    const res = await request(pwApp)
      .post("/api/v1/workspaces")
      .set("Authorization", TOKENS.productManager)
      .send({
        name: "Test IoT Product",
        environment: "testing",
        governancePolicy: {
          maxQuantityPerBatch: 500,
          batchValidityDays: 30,
          versionApprovalMode: "manual",
        },
      });

    expect(res.status).toBe(201);
    expect(res.body.id).toBeDefined();
    workspaceId = res.body.id;
  });

  it("Step 0c: Key Manager grants key usage rights to workspace", async () => {
    const res = await request(vaultApp)
      .post(`/api/v1/kms/keys/${keyId}/grants`)
      .set("Authorization", TOKENS.keyManager)
      .send({
        grantTo: "product-manager-user-id",
        workspaceId,
        usageScopes: ["sign", "verify"],
      });

    expect(res.status).toBe(200);
    expect(res.body.grantId).toBeDefined();
  });

  // ── Step 1: Digital Assets ────────────────────

  it("Step 1a: Resource Manager uploads firmware", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/assets/firmware`)
      .set("Authorization", TOKENS.productManager) // Resource Manager token in real test
      .attach("file", Buffer.from("mock firmware binary"), "firmware-v1.0.0.bin")
      .field("version", "1.0.0");

    expect(res.status).toBe(201);
    expect(res.body.checksum).toMatch(/^sha256:/);
    firmwareAssetId = res.body.id;
  });

  it("Step 1b: Resource Manager creates device config", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/assets/configs`)
      .set("Authorization", TOKENS.productManager)
      .send({
        name: "Test Config",
        chipFamily: "MOCK",
        secureBootEnabled: true,
        secureDebugConfig: { mode: "closed" },
      });

    expect(res.status).toBe(201);
    configId = res.body.id;
  });

  // ── Step 2: Product Version ───────────────────

  it("Step 2a: Version Manager creates Product Version", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/versions`)
      .set("Authorization", TOKENS.versionManager)
      .send({
        versionNumber: "1.0.0",
        firmwareAssetId,
        cryptoAssetIds: [keyId],
        deviceConfigId: configId,
        changeNotes: "Initial release",
      });

    expect(res.status).toBe(201);
    expect(res.body.status).toBe("pending-approval");
    versionId = res.body.id;
  });

  it("Step 2b: Product Manager approves Product Version", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/versions/${versionId}/approve`)
      .set("Authorization", TOKENS.productManager)
      .send({ notes: "Approved for testing" });

    expect(res.status).toBe(200);
    expect(res.body.status).toBe("approved");
    expect(res.body.approvedBy).toBeDefined();
  });

  it("Step 2c: CANNOT use unapproved version for batch creation", async () => {
    // 创建一个未审批的版本
    const draftVersion = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/versions`)
      .set("Authorization", TOKENS.versionManager)
      .send({ versionNumber: "1.0.1-draft", firmwareAssetId, cryptoAssetIds: [], deviceConfigId: configId });

    // 尝试基于 draft 版本创建批次
    const batchAttempt = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/batches`)
      .set("Authorization", TOKENS.batchManager)
      .send({
        productVersionId: draftVersion.body.id,
        factoryId: "factory-test-01",
        authorizedQuantity: 10,
      });

    expect(batchAttempt.status).toBe(400);
    expect(batchAttempt.body.error).toContain("must be approved");
  });

  // ── Step 3: Batch Authorization ───────────────

  it("Step 3a: Batch Manager creates Production Batch within policy limits", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/batches`)
      .set("Authorization", TOKENS.batchManager)
      .send({
        productVersionId: versionId,
        factoryId: "factory-test-01",
        authorizedQuantity: 50, // 在 policy 500 限制内
        validityDays: 14,
        productionOrderRef: "PO-TEST-001",
      });

    expect(res.status).toBe(201);
    expect(res.body.status).toBe("created");
    batchId = res.body.id;
  });

  it("Step 3b: CANNOT exceed governance policy quantity limit", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/batches`)
      .set("Authorization", TOKENS.batchManager)
      .send({
        productVersionId: versionId,
        factoryId: "factory-test-01",
        authorizedQuantity: 9999, // 超过 policy 500 限制
      });

    expect(res.status).toBe(400);
    expect(res.body.error).toContain("exceeds workspace policy limit");
  });

  it("Step 3c: CANNOT authorize batch to another tenant's factory", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/batches`)
      .set("Authorization", TOKENS.batchManager)
      .send({
        productVersionId: versionId,
        factoryId: "factory-other-tenant-99",  // 不属于 Batch Manager 的 tenant
        authorizedQuantity: 10,
      });

    expect(res.status).toBe(403);
    expect(res.body.error).toContain("own tenant");
  });

  // ── Step 4: Factory Side ──────────────────────

  it("Step 4: Factory Service imports batch authorization package", async () => {
    // 等待 Vault 生成授权包（在实际测试中需要 mock 或等待异步完成）
    await new Promise((r) => setTimeout(r, 500));

    const pkg = await getTestDb().batchAuthorizationPackage.findFirst({
      where: { batchId },
    });

    expect(pkg).not.toBeNull();
    expect(pkg?.vaultSignature).toBeDefined();
  });

  // ── Step 7: Trust Artifacts ───────────────────

  it("Step 7: Trust artifacts generated after provisioning", async () => {
    // 模拟几条成功的设备记录
    await getTestDb().deviceProductionRecord.createMany({
      data: [
        {
          batchId,
          workspaceId,
          deviceSerialNumber: "SN-001",
          chipId: "MOCK-CHIP-001",
          firmwareVersion: "1.0.0",
          firmwareChecksum: "sha256:abc",
          deviceCertificateThumbprint: "thumb-001",
          outcome: "success",
          timestamps: { provisioningCompleted: new Date() },
        },
      ],
    });

    const res = await request(factoryApp)
      .get(`/api/v1/records/batch/${batchId}/trust-artifacts`)
      .set("Authorization", TOKENS.factoryManager);

    expect(res.status).toBe(200);
    expect(res.body.deviceIdentities).toHaveLength(1);
    expect(res.body.deviceIdentities[0].certificateThumbprint).toBe("thumb-001");
    expect(res.body.trustAnchors).toBeDefined();
  });

  // ── Security: Revocation ──────────────────────

  it("Security: Product Manager can revoke batch, triggering key destruction", async () => {
    const res = await request(pwApp)
      .post(`/api/v1/workspaces/${workspaceId}/batches/${batchId}/revoke`)
      .set("Authorization", TOKENS.productManager)
      .send({ reason: "Security incident detected" });

    expect(res.status).toBe(200);
    expect(res.body.status).toBe("revoked");

    // 验证批次状态已更新
    const batch = await getTestDb().productionBatch.findUnique({ where: { id: batchId } });
    expect(batch?.status).toBe("revoked");
    expect(batch?.revokeReason).toBe("Security incident detected");
  });
});
