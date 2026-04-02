# 部署指南

对应白皮书 Section 8：Deployment Models

---

## 部署模型概览

OBIS 支持三种 **Product Workspace & Vault** 部署模型，以及两种 **Factory Service** 部署模型，可根据数据驻留要求、密钥所有权偏好、生产规模和工厂网络条件灵活组合。

| 维度 | PW+Vault SaaS | PW+Vault On-Prem | PW+Vault Hybrid | Factory SaaS | Factory On-Prem |
|------|:---:|:---:|:---:|:---:|:---:|
| 基础设施 | SNOWBALL | OEM | 混合 | SNOWBALL | OEM/工厂 |
| 密钥控制 | OEM 管理，SNOWBALL 托管 | OEM 管理+托管 | OEM 管理+托管 HSM | SNOWBALL | OEM/工厂 |
| 数据驻留 | AWS Cloud | OEM 自定义 | OEM 自定义 | AWS Cloud | 工厂现场 |
| 外部连接（生产时） | 不需要 | 不需要 | 需要 | **需要持续连接** | 不需要 |
| 适用场景 | 快速上线 | 严格合规 | SaaS+自有密钥 | 开发/试产 | **量产** |

> **注意：** Factory Service SaaS 仅适用于开发验证和小批量试产，量产必须使用 On-Prem。

---

## 1. 本地开发环境（Docker Compose）

适用于：功能开发、单元测试、集成测试

```bash
# 克隆项目
git clone https://github.com/gsahy/iot-demo-project.git
cd iot-demo-project

# 一键初始化
./scripts/setup/init.sh

# 启动全部服务
docker compose -f infra/docker/docker-compose.yml up -d

# 验证服务状态
curl http://localhost:3000/health   # Product Workspace
curl http://localhost:3001/health   # Vault Service
curl http://localhost:3002/health   # Factory Service
```

**服务访问：**
- Product Workspace API: http://localhost:3000
- Vault Service API:     http://localhost:3001
- Factory Service API:   http://localhost:3002
- Keycloak Admin:        http://localhost:8080 (admin/admin)
- Grafana Dashboard:     http://localhost:3030 (admin/admin)
- MinIO Console:         http://localhost:9001

---

## 2. Factory Service On-Premises（量产）

对应白皮书 Section 8.3

### 最低硬件要求

| 项目 | 要求 |
|------|------|
| CPU | 8 核，≥ 2 GHz |
| 内存 | ≥ 32 GB RAM |
| 存储 | ≥ 500 GB |
| 操作系统 | Ubuntu 24.04 LTS |
| USB | Type-A 端口（EdgeHSM 连接） |
| 网络 | 工厂内网（生产不需要外网；OBIS 更新需要访问 updates.snowballtech.com）|

### 安装步骤

```bash
# Step 1: 服务器基础配置
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y docker.io docker-compose-v2 ufw

# Step 2: 防火墙配置（仅开放工厂内网端口）
sudo ufw allow from 192.168.0.0/16 to any port 3002  # Factory Service API
sudo ufw allow from 192.168.0.0/16 to any port 5432  # PostgreSQL（内部）
sudo ufw enable

# Step 3: 插入 EdgeHSM USB Dongle
lsusb  # 确认 EdgeHSM 被识别
ls /dev/ttyUSB*  # 确认 USB 设备节点

# Step 4: 下载 Factory Service 安装包
curl -O https://updates.snowballtech.com/factory-service/install.sh
chmod +x install.sh

# Step 5: 安装（通常 2 小时内完成）
sudo ./install.sh \
  --factory-id "factory-shenzhen-01" \
  --obis-cloud-url "https://api.snowballtech.com" \
  --edge-hsm-serial "SN-12345678"

# Step 6: 工厂激活（需要与 OBIS 云端通信一次）
obis-factory activate --factory-id factory-shenzhen-01

# Step 7: 验证
curl http://localhost:3002/health
```

### 零停机更新

OBIS Factory Service 支持滚动更新，生产不中断：

```bash
# SNOWBALL 推送更新后，执行：
obis-factory update --rolling

# 更新流程：
# 1. 下载新版本
# 2. 启动新实例（并行运行）
# 3. 健康检查通过后切换流量
# 4. 旧实例优雅关闭
# 5. 如有问题，自动回滚
```

---

## 3. Kubernetes 生产部署（云端 PW+Vault）

### 前置要求

- Kubernetes 1.28+
- AWS EKS / 自建 K8s
- AWS CloudHSM（FIPS 140-3 Level 3）或等效 HSM

### 部署

```bash
# 安装 Helm Chart
helm repo add obis https://charts.snowballtech.com
helm repo update

# 配置 values
cp infra/k8s/values.example.yaml infra/k8s/values.yaml
# 编辑 values.yaml：配置 HSM 连接、数据库、域名等

# 部署
helm install obis obis/obis-platform \
  -f infra/k8s/values.yaml \
  --namespace obis \
  --create-namespace

# 验证
kubectl get pods -n obis
kubectl get svc -n obis
```

### 关键 K8s 配置

```yaml
# infra/k8s/values.yaml（示例）
vault:
  hsm:
    provider: cloudhsm          # 生产：AWS CloudHSM
    clusterArn: arn:aws:cloudhsm:...
  replicaCount: 3               # 高可用
  resources:
    requests:
      memory: "2Gi"
      cpu: "1000m"

productWorkspace:
  replicaCount: 2
  ingress:
    host: obis.yourdomain.com
    tls: true

database:
  postgresql:
    primary:
      persistence:
        size: 100Gi
    readReplicas:
      replicaCount: 2
```

---

## 4. Terraform（AWS 基础设施）

```bash
cd infra/terraform

# 初始化
terraform init

# 预览变更
terraform plan -var-file=environments/prod.tfvars

# 部署
terraform apply -var-file=environments/prod.tfvars
```

**创建的资源：**
- AWS CloudHSM Cluster (FIPS 140-3 Level 3)
- EKS Cluster
- RDS PostgreSQL (Multi-AZ)
- ElastiCache Redis
- S3 (固件存储，服务器端加密)
- ACM 证书
- Route53 DNS

---

## 5. 部署验证清单

```bash
# 运行完整验证套件
./scripts/setup/verify-deployment.sh

# 检查项：
# ✅ Product Workspace API 可访问
# ✅ Vault Service HSM 连接正常
# ✅ Factory Service EdgeHSM 已激活
# ✅ Keycloak OIDC 端点可访问
# ✅ 数据库连接正常
# ✅ 审计日志写入正常
# ✅ 端到端 Demo 流程通过
```

---

## 安全加固清单（生产前必做）

- [ ] 修改所有默认密码（数据库、Redis、Keycloak、MinIO）
- [ ] 配置 TLS（所有服务间通信）
- [ ] HSM PIN 替换为强随机值
- [ ] 配置网络隔离（Factory Service 仅工厂内网可访问）
- [ ] 启用审计日志持久化（不可删除存储）
- [ ] 配置备份策略（数据库、HSM 密钥备份）
- [ ] 设置监控告警（Prometheus + PagerDuty）
- [ ] 完成 EU CRA 合规文档准备（见 `docs/compliance/`）
