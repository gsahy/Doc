# Product Workspace 模块详解

> OEM 侧控制平面，负责数字资产管理、多方协作和生产授权

**白皮书参考**：Section 4.3  
**代码位置**：`src/product-workspace/`  
**服务端口**：`:3000`

---

## 核心概念

### Product Workspace

每个产品对应一个独立的 Workspace，严格隔离：
- 不同 Workspace 之间没有交叉可见性（即使同属一个租户）
- 访问必须由 Product Manager 显式创建或邀请

### Product Version

所有数字资产的版本快照（固件 + 密钥引用 + 设备配置），是批次授权的唯一基础：
- 每次修改必须创建新版本
- 版本历史不可删除（完整审计）
- 必须经 Product Manager 审批才能用于生产

### Production Batch

基于已审批版本向特定工厂发起的授权：
- 硬性约束：数量/有效期不超过 Workspace 的 Governance Policy
- Batch Manager 只能授权给自己 tenant 的工厂
- Product Manager 可随时撤销，触发 EdgeHSM 密钥销毁

---

## Governance Policy（治理策略）

Product Manager 在 Workspace 级别定义，对所有批次强制生效：

| 参数 | 说明 | 典型值 |
|------|------|-------|
| `maxQuantityPerBatch` | 单批次最大设备数量 | 1000 ~ 50000 |
| `batchValidityDays` | 批次授权有效期 | 7 ~ 90 天 |
| `versionApprovalMode` | 版本审批模式 | `manual`（手动）/ `auto`（自动记录）|

修改 Policy 不影响已存在的批次，仅对后续批次生效。

---

## API 接口

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| `POST` | `/workspaces` | Product Manager | 创建工作空间 |
| `GET` | `/workspaces` | 任意成员 | 列出可访问的工作空间 |
| `POST` | `/workspaces/:id/assets/firmware` | Resource Manager | 上传固件 |
| `POST` | `/workspaces/:id/assets/crypto` | Resource Manager | 添加密钥引用 |
| `POST` | `/workspaces/:id/versions` | Version Manager | 创建版本 |
| `POST` | `/workspaces/:id/versions/:vid/approve` | Product Manager | 审批版本 |
| `POST` | `/workspaces/:id/batches` | Batch Manager | 创建批次授权 |
| `POST` | `/workspaces/:id/batches/:bid/revoke` | Product Manager | 撤销批次 |

完整规范见 [openapi.yaml](../api/openapi.yaml)

---

## 关键代码文件

```
src/product-workspace/
├── server.ts                    ← Fastify 服务入口
├── api/
│   ├── workspace.routes.ts      ← Workspace CRUD
│   ├── asset.routes.ts          ← 固件/密钥/配置管理
│   ├── version.routes.ts        ← 版本创建与审批
│   ├── batch.routes.ts          ← 批次授权与撤销
│   └── member.routes.ts         ← 成员与协作者管理
└── services/
    ├── workspace.service.ts     ← 业务逻辑 + Governance Policy 强制执行
    ├── version.service.ts       ← 版本生命周期
    ├── asset.service.ts         ← 资产上传与存储
    └── batch.service.ts         ← 批次创建 + 触发 Vault 授权包生成
```
