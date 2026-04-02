# 架构设计文档

## 概览

本文档描述 OBIS IoT Demo 项目的整体架构设计，对应白皮书 Section 4–6 的核心内容。

## 目录

- [tech-stack.md](./tech-stack.md) — 技术栈选型与依据
- [data-flow.md](./data-flow.md) — 数据流与授权链路
- [security-model.md](./security-model.md) — 安全模型与威胁分析
- [deployment.md](./deployment.md) — 部署模型对比

## 核心设计决策

### 1. 授权包双层加密

```
外层 (ECDH + Factory Identity Key)
  └── 内层 (GlobalPlatform Secure Channel, EdgeHSM 边界内解密)
       └── 产品密钥 + 使用策略 + 访问凭证
```

### 2. 多方授权链（不可绕过）

```
Key Manager 创建密钥
    ↓ 授予使用权
Product Manager 创建 Workspace & 审批 Version
    ↓ 
Version Manager 提交 Product Version
    ↓ PM 审批
Batch Manager 创建 Production Batch
    ↓
Factory Manager 在工厂侧执行
```

任何一步缺少上游授权，下游执行完全阻断。

### 3. 密钥生命周期强制终止

Batch 结束时（完成/过期/撤销），EdgeHSM 自动不可逆销毁所有关联密钥。
