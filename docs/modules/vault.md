# Vault (PKI/KMS) 模块详解

> 平台密码学核心，提供 HSM 托管的密钥管理和 PKI 服务

**白皮书参考**：Section 4.4, 6.1–6.4  
**代码位置**：`src/vault/`  
**服务端口**：`:3001`

---

## 架构：两层密码学执行

```
┌──────────────────────────────────┐
│   Cloud Vault (FIPS 140-3 L3)    │  ← 密钥生成、存储、CA 管理
│   AWS CloudHSM / Thales Luna     │
│   - 密钥永不以明文离开 HSM        │
└────────────────┬─────────────────┘
                 │ 加密授权包（双层）
┌────────────────▼─────────────────┐
│   EdgeHSM (CC EAL 5+)            │  ← 工厂端执行
│   - 授权包内层解密                │
│   - 设备证书签名                  │
│   - 对称密钥注入                  │
│   - 密钥使用策略强制执行           │
└──────────────────────────────────┘
```

---

## PKI 能力

### CA 层级管理

支持三种场景：
1. **OBIS 管理 Root CA**：Vault 内自签名生成
2. **外部 Root CA（委托）**：Vault 生成 Intermediate CA 的 CSR，OEM 用自有 Root 签名后导入
3. **链式 CA**：Root → Intermediate → 设备证书，全层级在 Vault 管理

### 设备证书签发（Section 6.4）

```
设备端生成密钥对（私钥不出芯片）
         ↓
设备生成 CSR（CN = Chip ID）
         ↓
可选：附带硬件 Attestation 签名
         ↓
EdgeHSM 验证 Attestation（可选）
         ↓
EdgeHSM 用授权 CA 密钥签发证书
         ↓
证书返回设备，与私钥配对存储
```

---

## KMS 能力

### 密钥生命周期

| 状态 | 说明 |
|------|------|
| `active` | 正常可用 |
| `suspended` | 暂停使用（可恢复）|
| `revoked` | 永久吊销（不可恢复）|

所有密钥 `extractable = false`，不可从 HSM 导出。

### BYOK 支持

| 模式 | 说明 |
|------|------|
| **Enterprise BYOK** | OEM 在自己设施生成密钥，用 Vault 包装密钥加密后导入 |
| **Cloud-Native BYOK** | 密钥留在客户的 AWS KMS/Azure Key Vault，Vault 通过 API 调用执行操作 |
| **External PKI** | OEM 保留 Root CA 所有权，Vault 运行委托的 Intermediate CA |

---

## 批次授权包（Section 6.2）

每次 Batch 授权时，Vault 生成双层加密包：

```
明文头（routing + 有效期，工厂侧无需解密即可验证）
    └── 外层加密（ECDH ephemeral + factory identity key → AES-256-GCM）
              └── 内层加密（GlobalPlatform Secure Channel，EdgeHSM 边界内解密）
                        └── 产品密钥 + 使用策略 + 访问凭证
```

安全属性：
- 每批次唯一 ECDH 临时密钥 → 批次间密钥完全隔离
- 产品密钥 Factory Service 不可见
- Vault ECDSA 数字签名覆盖整包

---

## 关键代码文件

```
src/vault/
├── main.py                          ← FastAPI 服务入口
├── hsm/
│   └── hsm_client.py                ← PKCS#11 接口（SoftHSM2/CloudHSM）
├── pki/
│   └── pki_routes.py                ← CA 层级 + 设备证书签发
├── kms/
│   └── kms_routes.py                ← 密钥生命周期 + BYOK
└── edge-hsm/
    ├── batch_auth_generator.py      ← 双层加密授权包生成 ✅ 15/15 测试
    ├── batch_auth_routes.py         ← 授权包 API
    └── edge_hsm_routes.py           ← EdgeHSM 注册与激活
```

---

## 开发环境 vs 生产环境

| 环境 | HSM 实现 | 配置 |
|------|---------|------|
| 本地开发 | SoftHSM2 | `HSM_PROVIDER=softhsm` |
| CI/测试 | 内存 Mock | `HSM_PROVIDER=mock` |
| 生产（云） | AWS CloudHSM | `HSM_PROVIDER=cloudhsm` |
| 生产（自建） | Thales Luna / nCipher | 替换 PKCS11_LIB 路径 |
