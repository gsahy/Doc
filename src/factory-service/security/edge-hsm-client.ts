/**
 * EdgeHSM 客户端 — Factory Service 侧
 * 对应白皮书 Section 4.4.3, 6.2, 6.5, 6.6
 *
 * 与 EdgeHSM USB 设备通信，执行所有密钥操作。
 * Factory Service 永远不持有明文产品密钥。
 */

import { EventEmitter } from "events";

interface DestroyBatchKeysOptions {
  batchId: string;
  trigger:
    | "batch_completion"
    | "batch_expiration"
    | "batch_revocation"
    | "quantity_exhausted"
    | "factory_manager_deletion";
}

interface ImportEncryptedKeysOptions {
  batchId: string;
  innerEncryptedKeys: string; // base64 — 由 GlobalPlatform Secure Channel 保护
}

interface PrepareKeyInjectionOptions {
  batchId: string;
  deviceId: string;
  deviceEcdhPublicKey: string; // base64 DER
}

export class EdgeHsmClient extends EventEmitter {
  private connected = false;
  private mockMode: boolean;

  constructor(private socketPath: string) {
    super();
    this.mockMode = socketPath === "mock" || process.env.NODE_ENV === "test";
    if (!this.mockMode) {
      this._connect();
    } else {
      this.connected = true;
    }
  }

  private _connect() {
    // TODO: 建立与 EdgeHSM USB 设备的安全通信通道
    // 实际实现使用 PKCS#11 over USB 或专有协议
    this.connected = true;
  }

  /**
   * 导入批次内层加密密钥包
   * 对应白皮书 Section 6.2: Path B
   *
   * EdgeHSM 在硬件边界内：
   * 1. 用 GP Secure Channel 密钥解密内层
   * 2. 独立验证 issuance_timestamp（anti-replay，硬件单调计数器）
   * 3. 按 usage_policy 激活密钥
   *
   * Factory Service 不知道解密后的内容。
   */
  async importEncryptedKeys(opts: ImportEncryptedKeysOptions): Promise<void> {
    this._assertConnected();

    if (this.mockMode) {
      console.log(`[EdgeHSM Mock] Keys imported for batch ${opts.batchId}`);
      console.log(`  → Inner layer decryption: inside EdgeHSM hardware boundary`);
      console.log(`  → Anti-replay check: issuance_timestamp verified`);
      console.log(`  → Usage policies activated`);
      return;
    }

    // TODO: 通过 PKCS#11 发送 C_UnwrapKey 命令
    throw new Error("Real EdgeHSM communication not implemented — use mock mode for development");
  }

  /**
   * 签发设备证书
   * 对应白皮书 Section 6.4
   */
  async signDeviceCsr(opts: {
    batchId: string;
    csrPem: string;
    deviceSerialNumber: string;
    attestationSignature?: string;
    chipCertificatePem?: string;
  }): Promise<{ certificatePem: string; thumbprint: string; attestationVerified: boolean }> {
    this._assertConnected();

    if (this.mockMode) {
      const { generateMockCert } = await import("../utils/mock-crypto");
      return generateMockCert(opts.csrPem, opts.deviceSerialNumber);
    }

    // TODO: PKCS#11 C_Sign with CA key
    throw new Error("Not implemented");
  }

  /**
   * 准备对称密钥注入
   * 对应白皮书 Section 6.5
   *
   * EdgeHSM 在硬件边界内：
   * 1. 完成 ECDH 密钥协商
   * 2. 派生会话密钥
   * 3. 用会话密钥加密产品对称密钥
   * 4. 返回加密载荷（Factory Service 和 Programming Station 仅搬运）
   */
  async prepareSymmetricKeyInjection(opts: PrepareKeyInjectionOptions): Promise<{
    encryptedPayload: string; // base64 — 仅设备可解密
  }> {
    this._assertConnected();

    if (this.mockMode) {
      // Mock: 返回随机"加密"载荷
      const crypto = await import("crypto");
      return {
        encryptedPayload: crypto.randomBytes(64).toString("base64"),
      };
    }

    throw new Error("Not implemented");
  }

  /**
   * 销毁批次所有密钥
   * 对应白皮书 Section 6.6: Key Lifecycle Termination
   *
   * 不可逆操作。EdgeHSM 安全擦除：
   * - 产品密钥（CA signing keys + symmetric keys）
   * - 访问认证凭证（Usage Access Authentication Key）
   * - 关联使用策略和授权状态
   *
   * 保留（anti-replay 用）：
   * - issuance_timestamp record
   */
  async destroyBatchKeys(opts: DestroyBatchKeysOptions): Promise<{ keyCount: number }> {
    this._assertConnected();

    if (this.mockMode) {
      console.log(`[EdgeHSM Mock] ⚠️  IRREVERSIBLE: Destroying all keys for batch ${opts.batchId}`);
      console.log(`  → Trigger: ${opts.trigger}`);
      console.log(`  → Product keys: DESTROYED`);
      console.log(`  → Access credentials: DESTROYED`);
      console.log(`  → Issuance timestamp: PRESERVED (anti-replay)`);
      return { keyCount: 2 };
    }

    // TODO: PKCS#11 C_DestroyObject for all batch-scoped key objects
    throw new Error("Not implemented");
  }

  isConnected(): boolean {
    return this.connected;
  }

  private _assertConnected() {
    if (!this.connected) {
      throw new Error("EdgeHSM not connected. Check USB connection.");
    }
  }
}
