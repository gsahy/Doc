# OBIS API 文档

## 概览

OBIS 平台提供三个独立服务的 REST API，均遵循 OpenAPI 3.0 规范。

| 服务 | 基础 URL | 说明 |
|------|---------|------|
| Product Workspace | `http://localhost:3000/api/v1` | OEM 控制平面：资产管理、版本、批次 |
| Vault Service | `http://localhost:3001/api/v1` | 密码学基础设施：PKI、KMS、授权包 |
| Factory Service | `http://localhost:3002/api/v1` | 工厂端：批次执行、设备记录 |

交互式文档（Swagger UI）在开发模式下可访问：
- `http://localhost:3000/docs`
- `http://localhost:3001/docs`
- `http://localhost:3002/docs`

---

## 认证

所有 API 使用 Bearer Token（Keycloak 颁发的 JWT）：

```
Authorization: Bearer <jwt_token>
```

### 获取 Token（开发环境）

```bash
curl -X POST http://localhost:8080/realms/obis/protocol/openid-connect/token \
  -d "client_id=obis-cli" \
  -d "username=key-manager@obis.local" \
  -d "password=dev123" \
  -d "grant_type=password"
```

---

## Product Workspace API

### 工作空间

| 方法 | 路径 | 角色 | 说明 |
|------|------|------|------|
| `POST` | `/workspaces` | Product Manager | 创建工作空间 |
| `GET` | `/workspaces` | 已认证用户 | 列出我的工作空间 |
| `GET` | `/workspaces/:id` | 成员 | 获取详情 |
| `PATCH` | `/workspaces/:id/policy` | Product Manager | 更新治理策略 |

### 数字资产

| 方法 | 路径 | 角色 | 说明 |
|------|------|------|------|
| `POST` | `/workspaces/:id/assets/firmware` | Resource Manager | 上传固件 |
| `GET` | `/workspaces/:id/assets/firmware` | 成员 | 列出固件 |
| `POST` | `/workspaces/:id/assets/crypto` | Resource Manager | 添加密钥引用 |
| `POST` | `/workspaces/:id/assets/configs` | Resource Manager | 创建设备配置 |

### 版本管理

| 方法 | 路径 | 角色 | 说明 |
|------|------|------|------|
| `POST` | `/workspaces/:id/versions` | Version Manager | 创建版本 |
| `GET` | `/workspaces/:id/versions` | 成员 | 列出版本历史 |
| `POST` | `/workspaces/:id/versions/:vid/approve` | Product Manager | 审批版本 |
| `POST` | `/workspaces/:id/versions/:vid/reject` | Product Manager | 拒绝版本 |

### 生产批次

| 方法 | 路径 | 角色 | 说明 |
|------|------|------|------|
| `POST` | `/workspaces/:id/batches` | Batch Manager | 创建批次授权 |
| `GET` | `/workspaces/:id/batches` | 成员 | 列出批次（含进度）|
| `POST` | `/workspaces/:id/batches/:bid/revoke` | Product Manager | 撤销批次 |
| `GET` | `/workspaces/:id/batches/:bid/records` | 成员 | 设备生产记录 |

### 示例：创建生产批次

```bash
curl -X POST http://localhost:3000/api/v1/workspaces/ws-001/batches \
  -H "Authorization: Bearer $BATCH_MANAGER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "productVersionId": "ver-abc123",
    "factoryId": "factory-shenzhen-01",
    "authorizedQuantity": 500,
    "validityDays": 30,
    "productionOrderRef": "PO-2026-0042"
  }'
```

---

## Vault Service API

### KMS（密钥管理）

| 方法 | 路径 | 角色 | 说明 |
|------|------|------|------|
| `POST` | `/kms/keys` | Key Manager | 在 HSM 内生成密钥 |
| `GET` | `/kms/keys` | Key Manager | 列出密钥（仅元数据）|
| `POST` | `/kms/keys/:id/grants` | Key Manager | 授予 workspace 使用权 |
| `DELETE` | `/kms/keys/:id/grants/:gid` | Key Manager | 撤销使用权 |
| `PATCH` | `/kms/keys/:id/state` | Key Manager | 变更密钥状态 |
| `POST` | `/kms/keys/byok/import` | Key Manager | Enterprise BYOK 导入 |

### PKI

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/pki/cas` | 创建 CA（Root 或 Intermediate）|
| `GET` | `/pki/cas` | 列出 CA 层级 |
| `GET` | `/pki/cas/:id/chain` | 获取证书链 PEM |
| `POST` | `/pki/certificates/sign` | 签发设备证书（EdgeHSM 执行）|
| `POST` | `/pki/certificates/revoke` | 吊销证书 |
| `GET` | `/pki/cas/:id/crl` | 获取 CRL |

### 批次授权

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/batch-auth/generate` | 生成双层加密授权包 |
| `POST` | `/batch-auth/:id/revoke` | 撤销批次（触发密钥销毁）|

---

## Factory Service API

### 批次管理

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/batches/import` | 导入批次授权包（在线/离线）|
| `POST` | `/batches/:id/allocate` | 分配批次给 Programming Station |
| `DELETE` | `/batches/:id` | 终止批次（销毁 EdgeHSM 密钥）|

### 设备配置

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/certificates/sign` | CSR → EdgeHSM 签发证书 |
| `POST` | `/symmetric-keys/prepare-injection` | EdgeHSM ECDH 密钥协商 |

### 设备记录

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/records` | 提交设备生产记录 |
| `GET` | `/records/batch/:id` | 获取批次设备记录 |
| `GET` | `/records/batch/:id/trust-artifacts` | 获取 Trust Artifact 包 |
| `POST` | `/records/batch/:id/handoff` | 交接给设备管理平台 |

---

## 错误响应格式

```json
{
  "error": "Insufficient role",
  "required": "product-manager",
  "current": "normal-user",
  "requestId": "req-uuid-here"
}
```

## HTTP 状态码

| 状态码 | 含义 |
|--------|------|
| `200` | 成功 |
| `201` | 创建成功 |
| `204` | 删除成功 |
| `400` | 请求参数错误 |
| `401` | 未认证 |
| `403` | 权限不足（角色不满足）|
| `404` | 资源不存在 |
| `409` | 状态冲突（如批次已过期）|
| `500` | 服务器内部错误 |
