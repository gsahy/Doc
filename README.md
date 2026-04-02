# OBIS — OnBoard IoT Security Platform

> **Centralized Control · Distributed Execution · Authorization-Based Provisioning**  
> Developed by SNOWBALL Technology · Based on Technical White Paper v3.2

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.4-blue)](https://www.typescriptlang.org/)
[![Python](https://img.shields.io/badge/Python-3.11-green)](https://python.org)
[![Security Tests](https://img.shields.io/badge/Security%20Tests-15%2F15%20PASS-brightgreen)](#testing)

---

## 什么是 OBIS？

OBIS 是一个面向 IoT 设备制造的**授权驱动安全平台**，解决 OEM 在全球分布式制造中如何在不暴露密钥的情况下，对所有工厂的密码学操作保持集中控制。

```
OEM 在云端定义授权策略
         ↓
  Vault 生成双层加密授权包
         ↓
Factory Service + EdgeHSM 在工厂本地执行
         ↓
  设备获得唯一身份证书 + 密钥
         ↓
  生产记录上报，Trust Artifact 交接设备管理平台
```

---

## 四大核心模块

| 模块 | 职责 | 文档 |
|------|------|------|
| **Product Workspace** | OEM 数字资产管理、版本审批、批次授权 | [详细说明](docs/modules/product-workspace.md) |
| **Vault (PKI/KMS)** | Cloud HSM、CA 层级、密钥生命周期、授权包生成 | [详细说明](docs/modules/vault.md) |
| **Factory Service** | 工厂端批次执行、EdgeHSM 管理、生产记录 | [详细说明](docs/modules/factory-service.md) |
| **Programming Station** | 设备固件烧录、证书签发、密钥注入 | [详细说明](docs/modules/programming-station.md) |

---

## 文档导航

| 类型 | 链接 |
|------|------|
| 产品概述（非技术）| [docs/product/overview.md](docs/product/overview.md) |
| 用户角色说明 | [docs/product/user-roles.md](docs/product/user-roles.md) |
| 7步工作流 | [docs/product/workflow.md](docs/product/workflow.md) |
| 架构总览 | [docs/architecture/README.md](docs/architecture/README.md) |
| 数据流 & 授权链 | [docs/architecture/data-flow.md](docs/architecture/data-flow.md) |
| 安全模型 | [docs/architecture/security-model.md](docs/architecture/security-model.md) |
| 技术栈选型 | [docs/architecture/tech-stack.md](docs/architecture/tech-stack.md) |
| API 规范 (OpenAPI 3.1) | [docs/api/openapi.yaml](docs/api/openapi.yaml) |
| 部署指南 | [docs/deployment/README.md](docs/deployment/README.md) |
| 本地开发 | [docs/deployment/local-dev.md](docs/deployment/local-dev.md) |
| 贡献指南 | [CONTRIBUTING.md](CONTRIBUTING.md) |

---

## 快速开始

```bash
# 1. 初始化本地环境
./scripts/setup/init.sh

# 2. 启动所有服务
docker compose -f infra/docker/docker-compose.yml up -d

# 3. 运行端到端 Demo（7步设备配置流程）
./scripts/demo/run-demo.sh

# 4. 运行安全测试
python3 tests/unit/vault/test_batch_auth_generator.py
npm run test:unit
```

---

## 安全特性

- 🔐 **双层加密授权包** — 外层工厂绑定（ECDH/NIST SP 800-56A），内层 EdgeHSM 硬件边界（GP Secure Channel）
- 🛡️ **产品密钥永不离开 EdgeHSM** — Factory Service 全程无法接触明文密钥
- 🔄 **强制多方授权链** — Key Manager → Product Manager → Batch Manager，任何单一角色无法独立完成
- ⏱️ **双重反重放保护** — Vault 时间戳（明文头）+ EdgeHSM 硬件单调计数器（不可重置）
- 📋 **防篡改审计链** — 每条操作记录含前一条的 SHA-256 哈希，支持 EU CRA 合规取证

---

## 项目结构

```
iot-demo-project/
├── docs/                    ← 所有文档（产品 + 技术）
│   ├── product/             ← 产品文档
│   ├── modules/             ← 四大模块详解
│   ├── architecture/        ← 技术架构
│   ├── api/                 ← API 规范
│   └── deployment/          ← 部署指南
├── src/                     ← 源代码
│   ├── product-workspace/
│   ├── vault/
│   ├── factory-service/
│   ├── programming-station/
│   ├── scenarios/           ← 智能家居 / 工业监控示例
│   └── common/
├── tests/                   ← 单元 / 集成 / E2E 测试
├── infra/                   ← Docker / K8s / Terraform
├── prisma/                  ← 数据库模型
└── scripts/                 ← 初始化 & Demo 脚本
```

---

## License

MIT License — 仅供演示，不含生产密钥材料。  
© 2026 SNOWBALL Technology
