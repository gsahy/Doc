# Factory Service 模块详解

> 工厂端执行层，负责批次授权管理、EdgeHSM 协调和生产记录

**白皮书参考**：Section 4.5, 6.2, 6.6  
**代码位置**：`src/factory-service/`  
**服务端口**：`:3002`  
**部署位置**：工厂内网服务器（离线可运行）

---

## 核心设计原则

> **Factory Service 永远不接触明文产品密钥**

所有密钥操作在 EdgeHSM 硬件边界内完成。Factory Service 只做授权包的路由和验证，密码学执行全部委托给 EdgeHSM。

---

## 批次授权包处理（双路径）

收到来自 Vault 的加密授权包后，Factory Service 执行双路径处理：

```
接收加密授权包
       │
       ├── 验证 Vault 数字签名
       ├── 检查有效期（明文头）
       ├── 反重放检查
       │
       ▼ 外层解密
       │
       ├── Path A：固件 + 配置 → Protected Sandbox
       │            Programming Station 认证后才能访问
       │
       └── Path B：内层加密密钥包 → EdgeHSM
                    在硬件边界内解密，Factory Service 看不到结果
```

---

## 密钥生命周期终止（Section 6.6）

以下任一事件触发 EdgeHSM **不可逆**密钥销毁：

| 触发事件 | 说明 |
|---------|------|
| 批次完成 | 授权数量全部烧录完成 |
| 批次过期 | 有效期到期 |
| OEM 撤销 | Product Manager 主动撤销 |
| 工厂删除批次 | Factory Manager 手动删除 |

销毁内容：产品密钥 + 访问凭证 + 使用策略  
保留内容：`issuance_timestamp`（后续反重放需要）

---

## 硬件要求

| 规格 | 最低要求 |
|------|---------|
| CPU | 8-core ≥ 2GHz |
| RAM | ≥ 32GB |
| 存储 | ≥ 500GB |
| OS | Ubuntu 24.04+ |
| 接口 | USB Type-A（EdgeHSM 连接）|

---

## Trust Artifact 交接（Step 7）

批次生产完成后，Factory Service 汇总每台设备的记录，生成 Trust Artifact 包：

```json
{
  "deviceIdentities": [
    {
      "deviceSerialNumber": "SN-001",
      "chipId": "CHIP-ABC123",
      "certificateThumbprint": "sha256:...",
      "firmwareVersion": "2.1.0",
      "provisionedAt": "2026-03-24T10:00:00Z"
    }
  ],
  "trustAnchors": ["ca-chain.pem"],
  "metadata": { "batchId": "...", "factoryId": "..." }
}
```

这个包交给设备管理平台后，设备上线时的 mTLS 证书验证才能完成闭环。

---

## 关键代码文件

```
src/factory-service/
├── server.ts                        ← Fastify 服务入口
├── api/
│   └── factory.routes.ts            ← 工厂注册与 EdgeHSM 管理
├── batch/
│   └── batch.routes.ts              ← 批次导入（双路径）+ 密钥销毁
├── records/
│   └── records.routes.ts            ← 设备记录上报 + Trust Artifact
└── security/
    ├── edge-hsm-client.ts           ← TypeScript EdgeHSM 接口
    └── edge_hsm_mock.py             ← Python EdgeHSM 模拟（含完整策略引擎）
```
