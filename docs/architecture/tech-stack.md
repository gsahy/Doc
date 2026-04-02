# 技术栈选型说明

## 分层架构与选型依据

本项目围绕 **IoT 核心层** 展开，其他层的选型均服务于设备安全配置这一核心目标。

---

## 1. IoT 核心层（设备通信）

| 技术 | 用途 | 选择理由 |
|------|------|---------|
| **MQTT 5.0** (Mosquitto) | 设备-云端双向通信 | 轻量级、低功耗、广泛支持；适合受限设备 |
| **CoAP** | 受限网络设备通信 | RESTful over UDP，适合 NB-IoT / LoRa 场景 |
| **TLS 1.3** | 传输层安全 | 设备证书双向认证（X.509 v3，对应 OBIS 证书签发）|
| **mTLS** | 设备身份验证 | Programming Station 颁发的设备证书用于 MQTT 连接认证 |

**与 OBIS 的关联：**
设备在 Programming Station 完成配置后，持有由 EdgeHSM 签发的 X.509 证书。该证书作为设备 MQTT 连接的身份凭证，实现从生产到运营的信任链延续。

---

## 2. 后端服务层

| 服务 | 技术 | 说明 |
|------|------|------|
| **Product Workspace API** | Node.js + Fastify | 轻量高性能，适合 REST API |
| **Vault Service** | Python + FastAPI | 密码学操作，丰富的加密库生态 |
| **Factory Service** | Node.js + Fastify | 工厂端部署，低资源占用 |
| **Programming Station CLI** | Python | 脚本化设备编程流程 |

---

## 3. 密码学 / HSM 层

| 环境 | 技术 | 说明 |
|------|------|------|
| **本地开发** | SoftHSM2 + PKCS#11 | 模拟 HSM 行为，无需硬件 |
| **测试/CI** | SoftHSM2 | 自动化密码学测试 |
| **生产 (Cloud)** | AWS CloudHSM | FIPS 140-3 Level 3（对应白皮书要求）|
| **生产 (On-Prem)** | Thales Luna / nCipher | OEM 自托管 HSM |
| **EdgeHSM 模拟** | SoftHSM2 + 自定义策略引擎 | 模拟 CC EAL 5+ 设备行为 |

**关键密码学组件：**
- `node-forge` / `cryptography` (Python) — X.509 证书操作
- `pkcs11js` — HSM PKCS#11 接口
- ECDH (NIST SP 800-56A) — Batch 外层加密密钥协商
- GlobalPlatform Secure Channel — Batch 内层保护（EdgeHSM 边界内解密）
- ECDSA (FIPS 186-5) — 数字签名

---

## 4. 身份认证层

| 技术 | 用途 |
|------|------|
| **Keycloak** | OIDC Provider，企业 SSO 集成 |
| **JWT** | 服务间认证 Token |
| **RBAC** | 对应 OBIS 两级角色模型（Tenant / Workspace）|

OBIS 角色映射：
```
Keycloak Realm Role → OBIS Tenant Role
  - tenant-admin
  - key-manager  
  - product-manager
  - factory-manager

Keycloak Client Role → OBIS Workspace Role
  - resource-manager
  - version-manager
  - batch-manager
  - normal-member
```

---

## 5. 消息队列 / 事件总线

| 技术 | 用途 | 说明 |
|------|------|------|
| **NATS JetStream** | 服务间事件驱动通信 | 轻量级，支持持久化，适合授权事件流 |
| **Redis Pub/Sub** | 实时状态推送 | 编程工作站状态实时更新 |

关键事件流：
```
ProductVersion.Approved → BatchManager 可创建 Batch
BatchAuthorized         → Vault 生成授权包
BatchDelivered          → FactoryService 激活
DeviceProvisioned       → 生产记录生成
BatchExpired/Revoked    → EdgeHSM 密钥销毁
```

---

## 6. 数据存储

| 技术 | 用途 |
|------|------|
| **PostgreSQL** | 主数据库：Workspace、Version、Batch、设备记录 |
| **Redis** | 会话缓存、速率限制、实时状态 |
| **MinIO / S3** | 固件镜像、配置文件、生产记录存储 |
| **Vault (HashiCorp)** | 开发环境 Secret 管理（生产用 HSM 替代）|

---

## 7. 容器 & 编排

| 环境 | 技术 |
|------|------|
| 本地开发 | Docker Compose |
| 生产/云端 | Kubernetes (EKS / 自建) |
| 基础设施即代码 | Terraform (AWS) |

---

## 8. 可观测性

| 技术 | 用途 |
|------|------|
| **Prometheus** | 指标采集 |
| **Grafana** | 可视化 Dashboard |
| **Loki** | 日志聚合 |
| **OpenTelemetry** | 分布式追踪（覆盖完整授权链路）|

审计日志要求（对应白皮书 Section 1.1）：
- 每个安全关键操作写入不可变审计日志
- 从 OEM 授权意图到设备配置结果的端到端可追溯性
- 支持 EU Cyber Resilience Act 合规取证

---

## 选型决策日志

### Q: 为什么选 NATS 而不是 Kafka？

NATS JetStream 更轻量，适合 Demo 场景和工厂侧（内存占用低）。Kafka 更适合大规模日志流处理，在生产环境中可替换。

### Q: EdgeHSM 在 Demo 中如何模拟？

使用 SoftHSM2 + 自定义策略引擎模拟 EdgeHSM 的授权绑定行为：
- 导入密钥时验证 Batch 授权包签名
- 按 usage policy 限制密钥使用次数
- 模拟 anti-replay 单调计数器
- 触发销毁事件时安全清除密钥

### Q: 后续如何接入真实 IoT 场景？

本框架设计为场景无关的安全配置基础设施。具体 IoT 场景（智能家居/工业监控/农业传感器）仅影响：
1. 设备通信协议选择（MQTT vs CoAP vs LwM2M）
2. 对称密钥用途（OTA / 内容保护 / 设备唯一加密）
3. 设备管理平台集成（AWS IoT / Azure IoT Hub / 自建）
