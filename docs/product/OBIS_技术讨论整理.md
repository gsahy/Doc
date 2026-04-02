# OBIS 技术讨论整理

> 基于 OBIS Technical White Paper v3.2（SNOWBALL Technology，March 2026）的技术问答整理

---

## 目录

1. [OBIS 平台概述](#1-obis-平台概述)
2. [Quick Start Guide — Phase 1：生产准备](#2-quick-start-guide--phase-1生产准备)
3. [Quick Start Guide — Phase 2：版本与批次](#3-quick-start-guide--phase-2版本与批次)
4. [Quick Start Guide — Phase 3：工厂烧录](#4-quick-start-guide--phase-3工厂烧录)
5. [深度技术问答](#5-深度技术问答)
   - [5.1 ECDH 是什么](#51-ecdh-是什么)
   - [5.2 工厂注册完整流程](#52-工厂注册完整流程)
   - [5.3 PubFac 与 Root of Trust 的区别](#53-pubfac-与-root-of-trust-的区别)

---

## 1. OBIS 平台概述

OBIS（OnBoard IoT Security）是 SNOWBALL Technology 开发的**授权驱动型安全控制平面**，核心定位是：

> "不是 PKI 服务，也不是工厂安全系统，而是一个治理产品数字资产如何在设备制造生命周期中被使用的安全控制平面。"

### 核心架构：集中控制 + 分布式执行

| 组件 | 职责 |
|------|------|
| **Product Workspace** | 产品数字资产管理、多方协作、批次授权发起 |
| **Vault** | 云端 HSM 密钥管理 + PKI，生成批次授权包 |
| **EdgeHSM** | 工厂侧硬件安全模块，授权绑定的本地执行 |
| **Factory Service** | 工厂侧批次管理、授权执行、生产记录管理 |
| **Programming Station** | 设备物理连接、烧录与安全 Provisioning 的最后一公里 |

### 解决的核心问题

现有三种模型的结构性缺陷：

| 模型 | 关键限制 |
|------|----------|
| 云端 PKI 服务 | 依赖持续网络连接；集中执行存在吞吐瓶颈；服务中断即全线停产 |
| 工厂部署 PKI | 密钥材料分散到 OEM 不可控环境；多站点策略碎片化；运维复杂 |
| 芯片厂预置 | SKU 爆炸；供应商锁定；无生命周期后续支持 |

OBIS 通过"授权绑定执行"消除上述三个模型的共同根因：**以流程而非技术架构来强制执行信任**。

---

## 2. Quick Start Guide — Phase 1：生产准备

### Step 1：创建产品工作区（Product Workspace）

**操作角色**：Product Manager

- 每个产品对应一个独立 Workspace，跨工作区之间数据完全隔离
- 设置生产治理策略：最大配额、批次有效期、版本审批模式（手动 / 自动）
- **PROD 与 TEST 环境严格隔离**：
  - `PROD`：正式密钥与证书，所有操作不可撤销
  - `TEST`：允许调试试烧，生产凭证不会暴露

> 量产前请在 TEST 环境完整验证烧录流程，再切换至 PROD。

### Step 2：邀请协作成员

**设计原则**：最小权限 + 强制多方授权链，缺少任一环节下游执行将被阻断。

| 角色 | 范围 | 职责 | 关键限制 |
|------|------|------|----------|
| Key Manager | 租户级 | 密钥 & CA 管理 | 不可创建版本或批次，不可导出密钥 |
| Product Manager | 租户级 | 工作区治理 & 版本审批 | 不可独立创建密钥 |
| Resource Manager | 工作区级 | 资产配置（可为外部协作者） | 不可创建或审批版本 |
| Version Manager | 工作区级 | 版本创建与提交 | 不可自我审批，不可创建批次 |
| Batch Manager | 工作区级 | 批次授权（同租户工厂） | 不可越权授权给其他租户工厂 |
| Factory Manager | 租户级 | 工厂配置与管理 | 无法访问产品密钥和 Workspace 内容 |

### Step 3：配置生产资产（Assets）

**操作角色**：Resource Manager

支持多芯片绑定（如 EFR32MG24 + ESP32-S3 同时配置），资产类型包括：

- `Firmware`：固件镜像（含版本标记，CI/CD 可通过 CLI 自动推送签名版本）
- `Chip Config`：芯片安全配置（安全启动、调试锁定策略等）
- `Keys`：对称 & 非对称密钥（由 Key Manager 在 Vault HSM 内生成，不可导出）
- `Certificates`：设备证书模板（CA 层级配置）
- `Factory Data`：工厂数据密钥
- `Matter Config`：DAC 模板等平台特定配置

### Step 4：注册工厂 & 部署 EdgeHSM

**操作角色**：Factory Manager

工厂服务器最低配置要求：

| 项目 | 要求 |
|------|------|
| CPU | 8 核，≥ 2 GHz |
| 内存 | ≥ 32 GB RAM |
| 存储 | ≥ 500 GB |
| 操作系统 | Ubuntu 24.04 或更高版本 |
| 接口 | USB Type-A（用于插入 EdgeHSM） |

安装激活流程（约 2 小时）：

1. 插入 EdgeHSM（USB 加密狗，CC EAL 5+ 认证）
2. 下载并安装 Factory Service 软件包
3. 触发注册激活握手 → OBIS Vault 验证 EdgeHSM 硬件身份
4. Vault 颁发工厂身份证书（`Cert_Fac`），绑定该 Factory Service 实例
5. 初始化防重放时间戳（写入 EdgeHSM 内部单调计数器）
6. 工厂状态变为 Active，可开始接收批次授权包

> EdgeHSM 内所有产品密钥受硬件保护，物理篡改触发自动密钥销毁。Factory Manager 对产品密钥和 Workspace 内容无访问权限。

---

## 3. Quick Start Guide — Phase 2：版本与批次

### Step 1：创建 Product Version（资产快照）

**操作角色**：Version Manager → Product Manager（审批）

- Version 是当前所有资产的**时间点快照**，是批次授权的唯一参考基准
- 修改任意资产必须创建新版本，历史版本完整保留（完整审计历史）
- 同一 Product Version 可派生多个 Batch，分发到不同工厂**并行生产**
- 状态流转：`Draft` → `Pending Approval` → `Approved`

### Step 2：创建生产批次（Production Batch）

**操作角色**：Batch Manager

批次约束不可超越 Product Manager 设置的工作区治理策略：

- 指定目标工厂（只能授权给同租户工厂）
- 设置授权数量上限（如 50,000 台）
- 设置有效期（如 2026-03-30 17:00）
- 可关联 ERP/MES 的 Production Order 编号，实现跨系统可追溯

> **注意**：Factory Service 存储配额满时无法接收新批次，需先清理旧批次。

### Step 3：加密授权包自动下发工厂

**触发方式**：由 Product Workspace 触发 OBIS Vault 自动生成并推送；支持离线手动导入。

#### 批次授权包双层加密结构

```
┌─────────────────────────────────────────────┐
│  明文包头（路由元数据 + 有效期时间戳）          │
│  — Vault 数字签名（ECDSA / FIPS 186-5）     │
├─────────────────────────────────────────────┤
│  外层加密（仅目标工厂可解密）                   │
│  密钥派生：ECDH(PrivEph_batch × PubFac)     │
│  内容：固件、设备配置、产品密钥（仍受内层保护）  │
├─────────────────────────────────────────────┤
│  内层加密（仅 EdgeHSM 硬件边界内可解密）         │
│  协议：GlobalPlatform Secure Channel         │
│  内容：产品密钥明文 + 使用策略 + 访问凭证      │
└─────────────────────────────────────────────┘
```

**两级反重放保护**：

1. Factory Service 验证包头时间戳，拒绝过期或已导入的包
2. EdgeHSM 独立验证内部硬件单调计数器（不可重置或回滚）

Factory Service 全程无法接触明文产品密钥，所有密钥操作在 EdgeHSM 内执行。

---

## 4. Quick Start Guide — Phase 3：工厂烧录

### Step 1：配置编程站（Programming Station）

**操作角色**：Factory Manager

Factory Service 自动下发 Programming Station Software 包，采用分层架构：

| 层级 | 提供方 | 职责 |
|------|--------|------|
| PS Application | OBIS | 编程工程师操作界面，输入批次 ID 启动生产 |
| Factory Service Agent CLI | OBIS | 编程站与 Factory Service 间的认证通信代理 |
| Provisioning Process Control Scripts CLI | OEM | 编排烧录与注入流程的控制脚本 |
| Chip Adaptation CLI | 芯片厂 | 芯片特定编程与 Provisioning 接口 |
| Programmer CLI | 烧录器厂（可选） | J-Link 等硬件编程器驱动 |

### Step 2：设备安全初始化流程

每台设备依次执行以下操作，全程在批次授权范围内自动运行：

1. **固件烧录**：将签名固件烧录到设备
2. **设备密钥对生成**：在设备 TEE / Secure Element 内生成，私钥不可导出
3. **CSR 提交 EdgeHSM**：含设备硬件 Attestation 签名（设备携带预置证明密钥时）
4. **设备证书签发**：EdgeHSM 用中间 CA 签名密钥签发设备证书
5. **对称密钥注入**：ECDH 端到端加密通道，Factory Service 和编程站仅作中继
6. **安全启动 / 安全调试使能**：按芯片配置策略锁定安全特性

**对称密钥注入支持两种模型**：

- **Per-device derived key**：每台设备唯一，主密钥不出 EdgeHSM，适合设备唯一凭证场景
- **Shared product key**：全产品共用同一密钥，适合 OTA 加密等场景

### Step 3：生产记录上报

每台设备烧录完成后，Factory Service 自动生成生产记录并提交 OBIS 云端，记录内容包括：

- Device SN、Firmware Version（含签名状态）
- Production Batch ID、证书状态
- Factory 名称、Provisioning 时间戳

支持与 MES / ERP 系统对接（REST API 或文件导出），通过 Production Order 编号实现跨系统追溯。

### Step 4：信任资产移交 & 密钥生命周期终止

**移交内容**：设备证书链、信任锚材料、每台设备生产记录

**密钥销毁触发条件**（任一条件满足即触发）：

1. 批次配额耗尽（usage count limit 达到）
2. 有效期到期（batch validity period elapsed）
3. Product Manager 主动撤销（revoke）
4. Factory Manager 从 Factory Service 删除批次

EdgeHSM 销毁范围：证书签名密钥、对称密钥、访问凭证、使用策略及授权状态。Issuance Timestamp 保留用于防重放。

> 密钥销毁后不可恢复。如需继续生产需由 Batch Manager 重新创建批次，经 Product Manager 审批后再次下发授权包。

---

## 5. 深度技术问答

### 5.1 ECDH 是什么

**ECDH（Elliptic-Curve Diffie-Hellman）** 是一种密钥协商协议，允许双方在不直接传递密钥的情况下，各自独立推导出同一个共享加密密钥。

#### 在 OBIS 批次下发中的具体运用

```
OBIS Vault                              Factory Service
─────────────────                       ─────────────────
生成临时密钥对：                         持有工厂身份证书密钥对：
  PrivEph（每批次唯一）                    PrivFac（注册时生成，存于 TEE）
  PubEph（随包头明文附送）                  PubFac（写入 Cert_Fac，公开）

计算：PrivEph × PubFac = SharedKey      计算：PrivFac × PubEph = SharedKey
                                           ↑ 椭圆曲线数学保证结果相同

用 SharedKey 加密批次外层 ──────────────→ 用 SharedKey 解密批次外层
```

**为什么每批次要生成新的临时密钥对（PrivEph / PubEph）**：

即使某一批次的 SharedKey 泄露，其他批次因使用不同的临时密钥对，SharedKey 也完全不同，互不影响。白皮书原文：

> "each batch is protected by a unique encryption key"（Section 6.2）

**白皮书依据**（Section 6.2）：

> "The encryption key is derived via ECDH using the per-batch ephemeral private key and the target factory's identity public key (from the factory identity certificate), ensuring each batch is protected by a unique encryption key."

---

### 5.2 工厂注册完整流程

工厂注册横跨三个独立阶段，涉及三个不同环境：

#### 阶段 A：Secure Element 芯片制造（芯片厂）

1. 芯片厂制造 CC EAL 5+ 认证 Secure Element 芯片
2. 向芯片内注入初始安全通道密钥 `InitSCKey`（仅芯片厂和 OBIS 持有）
3. 芯片出货，此时仅携带 `InitSCKey`，无任何 OBIS 身份或产品密钥
4. 芯片连同 `InitSCKey` 移交 OBIS 安全预置环境

#### 阶段 B：EdgeHSM 预个人化（OBIS 安全预置环境）

5. **替换安全通道密钥**：`InitSCKey` → OBIS 控制的 `SCKey`
   > 此后只有 OBIS Vault 能与该 EdgeHSM 建立认证通信

6. **颁发 EdgeHSM 身份证书**：由 OBIS Vault 签发，含公钥 `PubHSM`，私钥 `PrivHSM` 永久绑定硬件，不可导出

7. **注入硬件绑定密钥**：
   - 专属安全通道密钥（每台 EdgeHSM 唯一）：用于后续产品密钥导入时的内层安全通道
   - 管理访问认证密钥：用于授权密钥生命周期管理操作

8. 预个人化完成的 EdgeHSM 出货 → 运抵 OEM 指定工厂

#### 阶段 C：工厂部署激活

9. 工厂 IT 将 EdgeHSM 插入工厂服务器，安装 Factory Service
10. **Factory Service 向 OBIS Vault 提交 EdgeHSM 身份证书**，触发激活握手
11. **Vault 验证 EdgeHSM 身份**：核对证书 + 硬件认证握手（篡改或伪造设备此步失败）
12. **颁发工厂身份证书（`Cert_Fac`）**：
    - Factory Service 生成密钥对（`PrivFac` / `PubFac`）
    - `PrivFac` 存入 TEE / HSM / Factory Service 受保护环境
    - OBIS Vault 签发 `Cert_Fac`（含 `PubFac`），绑定该工厂标识
13. **初始化防重放时间戳**：写入 EdgeHSM 内部硬件单调计数器（不可重置或回滚）
14. 激活完成，工厂状态变为 Active，可接收 Production Batch

#### 三张证书一览

| 颁发时间 | 颁发者 | 颁给 | 用途 |
|----------|--------|------|------|
| 芯片制造时 | 芯片厂 | Secure Element 芯片硬件 | 初始安全通道，仅用于预个人化替换 |
| 预个人化时 | OBIS Vault | EdgeHSM 硬件实例 | 证明"这颗芯片是真实的 OBIS EdgeHSM" |
| 工厂激活时 | OBIS Vault | Factory Service 实例 | 证明"这台服务器是已授权工厂"，**Phase 2 ECDH 里使用的公钥 `PubFac` 就在这里** |

**为什么需要两级证书（EdgeHSM 身份 + 工厂身份）**？

白皮书 Section 6.1 原文：

> "The separation of EdgeHSM identity certificate (pre-personalization) and factory identity certificate (activation) ensures that cryptographic operations require mutual verification between two independent entities, providing multi-factor protection for production key material."

简言之：单独偷一块 EdgeHSM 硬件不够用，还需要有已激活的 Factory Service 实例匹配；单独入侵一台服务器也不够，还需要通过 Vault 的 EdgeHSM 硬件身份验证。

---

### 5.3 PubFac 与 Root of Trust 的区别

**结论**：`PubFac` 不是 Root of Trust。两者解决的是完全不同的问题，在信任链中处于不同位置，互不替代。

#### 核心区别

| | PubFac | Root of Trust（Root CA） |
|---|--------|--------------------------|
| **性质** | 工厂通信身份凭证 | PKI 信任链顶端，自签名 |
| **解决的问题** | 授权包怎么安全送到工厂 | 设备出厂后能否被验明身份 |
| **颁发时间** | 工厂激活时 | 系统建立时（离线保存） |
| **有效期** | 受批次和工厂生命周期约束 | 长期，由 OEM 控制 |
| **参与设备证书链** | 否 | 是（链的起点） |
| **使用场景** | Phase 2 ECDH 批次加密密钥派生 | 设备上线后云端 / DM 平台身份验证 |

#### 信任链全景

```
Root CA（Root of Trust）
└── Vault Intermediate CA（FIPS 140-3 L3 HSM）
    └── EdgeHSM 中间 CA（批次授权时导入，批次结束销毁）
        └── 设备身份证书 Cert_Device（工厂烧录时签发）
            └── 设备上线后的身份认证（云端 / 设备管理平台验证）

工厂身份证书 Cert_Fac（含 PubFac）← 完全平行的另一条保护通路
└── Phase 2 ECDH 批次加密密钥派生（仅用于保护授权包传输）
```

`PubFac` 在设备证书链中完全不出现。它的唯一作用是"把批次授权包安全锁定给指定工厂"，与设备本身的可信身份建立无关。

#### 白皮书依据（Section 6.1 & 6.2）

Section 6.3 描述 Root CA 角色：

> "Manufacturing trust is anchored at the OEM-controlled cloud level. Regardless of how many factories participate in production, the CA hierarchy and its associated trust chain remain centrally governed."

Section 6.2 描述 PubFac 角色：

> "The encryption key is derived via ECDH using the per-batch ephemeral private key and the **target factory's identity public key** (from the factory identity certificate)."

两个引用描述的是信任体系中完全不同的层面，互不干涉。

---

## 附录：关键术语速查

| 术语 | 全称 | 含义 |
|------|------|------|
| ECDH | Elliptic-Curve Diffie-Hellman | 椭圆曲线 Diffie-Hellman 密钥协商协议 |
| CSR | Certificate Signing Request | 证书签名请求，含设备公钥和身份信息 |
| TEE | Trusted Execution Environment | 可信执行环境，用于安全存储私钥 |
| EdgeHSM | — | OBIS 专用工厂侧硬件安全模块（CC EAL 5+） |
| PubFac | — | 工厂身份证书中的公钥，用于 ECDH 批次加密密钥派生 |
| PrivEph | — | 每批次临时生成的 ECDH 临时私钥 |
| Root of Trust | — | PKI 信任链顶端，OEM 或平台持有的 Root CA |
| GlobalPlatform SC | GlobalPlatform Secure Channel | 用于产品密钥内层保护的标准安全通道协议 |
| InitSCKey | — | 芯片厂在制造时注入 Secure Element 的初始安全通道密钥 |
| Cert_Fac | — | OBIS Vault 在工厂激活时颁发给 Factory Service 的工厂身份证书 |

---

*整理时间：2026-04-02*
*来源文档：OBIS Technical White Paper v3.2，SNOWBALL Technology，March 2026*
