# 安全模型

对应白皮书 Section 9 — Security Analysis

---

## 威胁场景与缓解措施

| ID | 威胁场景 | OBIS 缓解手段 | 代码位置 |
|----|---------|-------------|---------|
| T1 | **工厂操作员提取密钥** | 产品密钥仅存在于 EdgeHSM 硬件边界，Factory Service 和 Programming Station 传递的均为加密载荷 | `src/factory-service/security/` |
| T2 | **工厂网络拦截** | 双层加密：外层工厂专属密钥，内层 EdgeHSM 硬件绑定，设备通道使用 ECDH 临时会话密钥 | `src/vault/edge-hsm/` |
| T3 | **重放攻击** | Vault 时间戳（明文头早期检测）+ EdgeHSM 硬件单调计数器（不可重置）| `src/factory-service/batch/` |
| T4 | **伪造/克隆 EdgeHSM** | 每台 EdgeHSM 唯一身份证书，Vault 激活时验证；批次包密码学绑定到具体工厂 identity | `src/vault/edge-hsm/edge_hsm_routes.py` |
| T5 | **云端基础设施入侵** | 所有密钥在 FIPS 140-3 Level 3 HSM 内，云端管理员权限不等于密钥访问权 | `src/vault/hsm/` |
| T6 | **平台运营商内部威胁** | 租户密钥不可从 HSM 提取，平台管理员无法访问任何租户的密钥材料 | Vault HSM 设计 |
| T7 | **EdgeHSM 供应链篡改** | 出厂注入的安全通道密钥仅 OBIS 持有，被篡改设备无法完成激活验证 | Section 6.1 |
| T8 | **单一角色账号泄露** | 强制多方授权链，密钥创建/产品治理/版本审批/批次授权需要不同角色，单一账号泄露不够完成攻击 | `src/common/auth/` |

---

## 密码学原语

| 组件 | 算法/标准 | 认证 |
|------|---------|------|
| Cloud HSM | 密钥生成、存储、签名 | FIPS 140-3 Level 3 |
| EdgeHSM 安全元件 | 密钥存储与执行 | CC EAL 5+ |
| 批次外层加密 | ECDH 密钥协商 + AES-256-GCM | NIST SP 800-56A |
| 批次内层保护 | GlobalPlatform 安全通道 | GP Card Specification |
| 数字签名 | ECDSA P-256 | FIPS 186-5 |
| 设备证书 | X.509 v3 | RFC 5280 |
| 设备通信 TLS | TLS 1.3 + mTLS | RFC 8446 |

---

## 审计合规

每个安全关键操作产生**防篡改审计记录**：

```typescript
// 链式哈希结构
{
  id: "...",
  action: "BATCH_CREATED",
  actorId: "...",
  timestamp: "2026-03-24T10:00:00Z",
  data: { batchId: "...", factoryId: "...", quantity: 1000 },
  previousHash: "sha256:上一条记录的哈希",
  hash: "sha256:本条记录内容的哈希"
}
```

支持的合规框架：
- **EU Cyber Resilience Act (CRA)** — 端到端可追溯，从 OEM 授权意图到设备级结果
- **ISO/IEC 27001** — 密钥管理和访问控制审计
- **IEC 62443** — 工业设备安全配置记录

---

## 安全测试结果（15/15 PASS）

```
[ Package Structure ]         5/5  ← header/payload/signature 完整性
[ Key Isolation ]             2/2  ← 产品密钥不出现在任何可见层
[ Per-Batch ECDH Uniqueness ] 3/3  ← 每批次唯一临时密钥，批次间隔离
[ Anti-Replay Timestamp ]     3/3  ← 时区感知，防过期检测
[ Factory Binding ]           2/2  ← 密文绑定具体工厂
```

运行方式：
```bash
python3 tests/unit/vault/test_batch_auth_generator.py
```
