# 本地开发环境

## 前置要求

| 工具 | 最低版本 | 安装 |
|------|---------|------|
| Docker Desktop | 24+ | [docker.com](https://docker.com) |
| Node.js | 20+ | [nodejs.org](https://nodejs.org) |
| Python | 3.11+ | [python.org](https://python.org) |
| Git | 任意 | 系统自带 |

---

## 一键启动

```bash
# 1. 进入项目目录
cd iot-demo-project

# 2. 初始化（安装依赖、配置 SoftHSM2、生成 .env、启动基础设施）
./scripts/setup/init.sh

# 3. 启动所有 OBIS 服务
docker compose -f infra/docker/docker-compose.yml up -d

# 4. 运行端到端 Demo
./scripts/demo/run-demo.sh
```

---

## 服务端口一览

| 服务 | 地址 | 说明 |
|------|------|------|
| Product Workspace | http://localhost:3000 | OEM 控制平面 API |
| Vault Service | http://localhost:3001 | PKI/KMS API |
| Factory Service | http://localhost:3002 | 工厂端 API |
| Keycloak | http://localhost:8080 | OIDC 认证（admin/admin）|
| Grafana | http://localhost:3030 | 监控面板（admin/admin）|
| MinIO Console | http://localhost:9001 | 对象存储（obis_minio/obis_minio_dev）|
| MQTT Broker | localhost:1883 / 8883 | 设备通信（1883明文/8883 TLS）|

---

## 运行测试

```bash
# Python 密码学安全测试
python3 tests/unit/vault/test_batch_auth_generator.py

# TypeScript 单元测试
npm run test:unit

# 集成测试（需要 Docker 服务运行中）
npm run test:integration
```

---

## 常见问题

**SoftHSM2 初始化失败？**
```bash
sudo apt-get install softhsm2    # Ubuntu
brew install softhsm             # macOS
```

**端口冲突？**  
编辑 `infra/docker/docker-compose.yml` 修改对应服务端口。

**数据库迁移**
```bash
npx prisma migrate dev --name init
npx prisma generate
```
