/**
 * Vault Service 客户端
 * Product Workspace 通过此客户端与 Vault Service 通信
 */

import type { BatchAuthorizationPackage } from "../models";

interface GenerateBatchAuthPackageInput {
  batchId: string;
  factoryId: string;
  factoryIdentityPublicKeyPem: string;
  firmwareUrl: string;
  firmwareChecksum: string;
  productKeyIds: string[];
  deviceConfigs: Record<string, unknown>;
  authorizedQuantity: number;
  validUntil: Date;
}

export class VaultClient {
  constructor(private baseUrl: string) {}

  private async post(path: string, body: unknown): Promise<unknown> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.text();
      throw new Error(`Vault API error ${res.status}: ${err}`);
    }
    return res.json();
  }

  async generateBatchAuthPackage(input: GenerateBatchAuthPackageInput): Promise<{ id: string }> {
    const result = await this.post("/api/v1/batch-auth/generate", input) as any;
    return { id: result.packageId };
  }

  async revokeBatch(batchId: string): Promise<void> {
    await this.post(`/api/v1/batch-auth/${batchId}/revoke`, {});
  }

  async verifyKeyGrant(keyId: string, workspaceId: string): Promise<boolean> {
    try {
      const result = await this.post("/api/v1/kms/grants/verify", { keyId, workspaceId }) as any;
      return result.granted === true;
    } catch {
      return false;
    }
  }
}
