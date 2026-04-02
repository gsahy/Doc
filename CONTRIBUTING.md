# Contributing & Development Guide

## 将代码推送到 GitHub

```bash
# 方式 1: 克隆后复制（推荐）
git clone https://github.com/gsahy/iot-demo-project.git
cd iot-demo-project
# 将生成的文件复制进来，然后：
git add -A
git push origin main

# 方式 2: 直接设置 remote 推送
cd /path/to/iot-demo-project
git remote add origin https://github.com/gsahy/iot-demo-project.git
git branch -M main
git push -u origin main
```

---

## 开发规范

### 分支命名

```
feat/<component>/<description>   # 新功能
fix/<component>/<description>    # Bug 修复
docs/<description>               # 文档
test/<description>               # 测试
```

示例：
- `feat/vault/byok-aws-kms`
- `feat/scenarios/agricultural-sensor`
- `fix/factory-service/anti-replay-counter`

### Commit 格式

```
<type>(<scope>): <short description>

类型: feat | fix | docs | test | refactor | security
范围: vault | product-workspace | factory-service | programming-station | scenarios | common
```

### 安全相关变更必须包含

1. 威胁建模更新（对应白皮书 Section 9）
2. 测试用例覆盖新的安全属性
3. 审计日志记录（所有密码学操作）

---

## 下一步开发建议

### 优先级 1：让 Demo 真正能跑起来

```bash
# 补充 Prisma migration
npx prisma migrate dev --name init

# 补充 Keycloak realm 配置
# infra/docker/keycloak/realm-export.json

# 补充 Mosquitto TLS 证书生成脚本
# scripts/setup/gen-mosquitto-certs.sh
```

### 优先级 2：IoT 核心层补全

根据之前讨论，选择具体 IoT 场景后补充：

| 场景 | 需要补充 |
|------|---------|
| 智能家居 | BLE/Zigbee 本地协议实现、Matter 协议支持 |
| 工业监控 | OPC-UA asyncua 集成、Modbus pymodbus 实现 |
| 农业传感器 | LoRaWAN 网关、NB-IoT CoAP 客户端 |

### 优先级 3：设备管理平台集成（Section 7.3）

```python
# src/factory-service/cloud/trust_artifact_handoff.py
# 支持：AWS IoT Core | Azure IoT Hub | 自建平台
```

### 优先级 4：真实 HSM 集成

```bash
# 替换 SoftHSM2 → AWS CloudHSM
# src/vault/hsm/cloudhsm_client.py
# 
# 替换 EdgeHSM mock → 真实 CC EAL 5+ 设备
# src/factory-service/security/edge_hsm_real.py
```

---

## 测试运行

```bash
# Python 密码学单元测试（无外部依赖）
python3 -m pytest tests/unit/vault/ -v

# TypeScript 单元测试
npm run test:unit

# 集成测试（需要 Docker 环境）
docker compose -f infra/docker/docker-compose.yml up -d
npm run test:integration

# 安全属性验证（已内置，随时可运行）
python3 tests/unit/vault/test_batch_auth_generator.py
```

---

## 白皮书 → 代码映射

| 白皮书章节 | 对应代码位置 |
|-----------|-------------|
| Section 3: 7步流程 | `scripts/demo/run-demo.sh` |
| Section 4.3: Product Workspace | `src/product-workspace/` |
| Section 4.4: Vault + EdgeHSM | `src/vault/` |
| Section 4.5: Factory Service | `src/factory-service/` |
| Section 4.6: Programming Station | `src/programming-station/` |
| Section 5: 治理模型/角色 | `src/common/auth/` |
| Section 6.1: EdgeHSM Bootstrap | `src/vault/edge-hsm/edge_hsm_routes.py` |
| Section 6.2: 双层加密授权包 | `src/vault/edge-hsm/batch_auth_generator.py` |
| Section 6.3: CA 层级 | `src/vault/pki/pki_routes.py` |
| Section 6.4: 设备证书签发 | `src/factory-service/security/edge_hsm_mock.py` |
| Section 6.5: 对称密钥注入 | `src/factory-service/security/edge_hsm_mock.py` |
| Section 6.6: 密钥销毁 | `src/factory-service/batch/batch.routes.ts` |
| Section 7.1: CI/CD 集成 | `.github/workflows/ci.yml` |
| Section 7.3: 设备管理平台 | `src/factory-service/records/records.routes.ts` |
| Section 8: 部署模型 | `infra/` + `docs/deployment/` |
| Section 9: 安全分析 | `tests/unit/vault/` |
