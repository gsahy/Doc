# OBIS Product Workspace — OTA Package 模块
## Product Requirements Document（含 Mender 集成方案）

**文档版本**: v1.1  
**产品**: OBIS (OnBoard IoT Security) — Product Workspace / Overview Tab  
**模块**: OTA Package + Push to Mender  
**状态**: Draft  
**作者**: SNOWBALL Technology  
**日期**: 2026-04  
**集成方案**: 对接第三方 OTA 平台 Mender，OBIS 负责打包与推送，Mender 负责设备侧分发与执行  
**变更记录**: v1.1 — 新增 Phased Rollout 专项对接方案（§5.3 Step 2、§6.5、§6.8）；修正 phases API 结构；补充相关 BR/AC

---

## 目录

1. [背景与目标](#1-背景与目标)
2. [功能定位与范围边界](#2-功能定位与范围边界)
3. [用户角色](#3-用户角色)
4. [页面结构与入口](#4-页面结构与入口)
5. [功能定义](#5-功能定义)
   - 5.1 OTA Package 列表（Overview Section）
   - 5.2 Create OTA Package（创建 OTA 包 Drawer）
   - 5.3 Push to Mender（Mender 推送 Drawer — 三步流程）
6. [与 Mender 的集成方案（落地实施）](#6-与-mender-的集成方案落地实施)
   - 6.1 集成架构概述
   - 6.2 认证与连接
   - 6.3 Artifact 上传
   - 6.4 Device Group 同步
   - 6.5 Deployment Campaign 创建（All at once / Phased）
   - 6.6 推送状态追踪
   - 6.7 API 端点汇总
   - 6.8 Phased Rollout 专项实现
7. [数据模型](#7-数据模型)
8. [业务规则（BR）](#8-业务规则br)
9. [验收标准（AC）](#9-验收标准ac)

---

## 1. 背景与目标

### 1.1 问题背景

OBIS 管控设备制造过程中的密钥、证书与固件注入，但已量产设备的后续安全更新（OTA）目前缺乏与 OBIS 资产体系的直接关联。OEM 需要在 OBIS 之外单独管理 OTA 资产与推送操作，导致：

- OTA 包中的固件、密钥、证书版本与 OBIS 产品版本脱节，追溯困难
- OTA 推送操作需要在 Mender 平台单独操作，增加工序
- 缺乏从 OEM 侧对 OTA Campaign 全链路的可见性与控制

### 1.2 目标

- 在 OBIS Product Workspace 内提供 **OTA Package 管理能力**：基于已有 Product Version 的资产（Firmware、Key、Certificate）构建 OTA 包，作为可溯源的 OTA 部署单元
- 通过 **Push to Mender** 集成，将 OTA 包直接推送至 Mender OTA 平台，触发 Deployment Campaign，实现从 OBIS 到 Mender 的端到端 OTA 工作流闭环
- OBIS 不承担设备侧 OTA 执行逻辑，Mender 负责设备端的分发、重试与状态上报

### 1.3 产品原则

- **OBIS 是 OTA 的控制面，Mender 是执行面**：OBIS 打包、签名、授权；Mender 分发、执行、上报
- **不替换 Mender**：OBIS 通过 Mender Open API 集成，不改变用户在 Mender 侧的操作习惯
- **资产可溯源**：每个 OTA Package 必须关联至特定 Product Version，确保密钥/证书/固件版本一致性可审计

---

## 2. 功能定位与范围边界

### OBIS 负责

| 能力 | 说明 |
|------|------|
| OTA Package 创建 | 从 Product Version 资产中选取 Firmware、Key、Certificate 打包 |
| 包签名与 Hash 校验 | 使用 Vault 对 OTA 包进行签名，生成 SHA-256 Hash |
| Mender 连接配置 | 存储 Mender Server URL、Personal Access Token、Tenant ID |
| Artifact 上传 | 调用 Mender API 上传 OTA Artifact |
| Device Group 拉取 | 从 Mender Inventory API 获取设备分组 |
| Deployment Campaign 创建 | 调用 Mender API 创建 Deployment，指定目标分组和策略 |
| 推送状态追踪 | 实时显示各步骤执行状态（Pending / Running / Done / Failed） |

### Mender 负责

| 能力 | 说明 |
|------|------|
| 设备侧 OTA 执行 | Mender Client 拉取 Artifact 并执行升级 |
| 设备状态上报 | 设备成功/失败状态回传 Mender Dashboard |
| Rollback 机制 | 设备升级失败时的自动回滚 |
| 设备管理与分组维护 | 设备注册、分组、属性管理 |

---

## 3. 用户角色

| 角色 | OTA 相关权限 |
|------|-------------|
| **Product Manager** | 创建 OTA Package；配置并执行 Push to Mender；撤销/删除 OTA Package |
| **Resource Manager** | 查看 OTA Package 列表及详情；不可触发 Push to Mender |
| **Version Manager** | 只读 |
| **Batch Manager** | 只读 |
| **Normal Member** | 只读 |

> **说明**：Push to Mender 是高权限操作（直接影响线上设备），仅 Product Manager 可执行。

---

## 4. 页面结构与入口

### 4.1 OTA Package 在 Overview Tab 的位置

Overview Tab 采用纵向 Section 布局，OTA Package 是第三个 Section，位于 Batch Management Section 下方：

```
Overview Tab
├── Resource Overview       ← Asset 资源摘要卡片
├── Production-Ready Version ← 版本列表
├── Batch Management        ← 批次列表
└── OTA Package  ●          ← 本模块
```

### 4.2 Section Header

```
┌────────────────────────────────────────────────────────────┐
│  OTA Package                    [Create OTA Package 按钮]   │
│  Factory production authorizations derived from...          │
└────────────────────────────────────────────────────────────┘
```

- `Create OTA Package`：紫色渐变按钮（`#6D28D9 → #7C3AED`），点击打开 Create OTA Package Drawer
- Section 标题及副标题说明 OTA 包的来源与用途

### 4.3 两个核心 Drawer 入口

| Drawer | 触发方式 | 使用者 |
|--------|----------|--------|
| **Create OTA Package Drawer** | 点击 `Create OTA Package` 按钮 | Product Manager / Resource Manager |
| **Push to Mender Drawer** | 在 OTA Package 列表 ⋯ 菜单选 `Push to Mender`，或包列表行内直接触发 | Product Manager |

---

## 5. 功能定义

### 5.1 OTA Package 列表

OTA Package Section 内嵌一张汇总表格，展示当前产品的所有 OTA 包：

#### 表格列定义

| 列名 | 说明 |
|------|------|
| **Package Name** | 包名（可点击，跳转至包详情） |
| **Version** | 关联的 Product Version（如 `V3.2.1`），带 Stable 标签 |
| **Included Assets** | 包含的资产类型 Pills：`Firmware`（蓝）/ `Key`（红）/ `Certificate`（绿） |
| **Hash** | 包体 SHA-256 Hash 截断显示，带复制图标 ⧉ |
| **Status** | `In use`（使用中，蓝色）/ `Draft`（草稿）/ `Deprecated`（已废弃） |
| **Used By** | 被多少个 Mender Deployment 引用（数字） |
| **操作** | ⋯ 菜单：View Detail / Push to Mender / Delete |

表格底部有 `View More ›` 链接，展开完整包列表（分页）。

#### 空状态

当产品尚无任何 OTA Package 时，显示空状态组件：
- 图示：包裹/云上传图标
- 标题：`No OTA Packages yet`
- 副标题：`Create an OTA package from your approved product version to start deploying updates to your devices.`
- CTA：`Create OTA Package` 按钮

---

### 5.2 Create OTA Package Drawer

**位置**：页面右侧滑出 Drawer（宽度 520px）  
**标题**：`Create OTA Package`  
**副标题**：`Bundle firmware, keys and certificates into an OTA deployment package`

#### 5.2.1 表单字段

**基本信息**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| Package Name | Text Input | ✅ | 包名，建议格式如 `Security Update Pack v3.2.1` |
| Version | Text Input | ✅ | 版本号，如 `v3.2.1` |

**Included Assets（资产选择）**

以 Checkbox 列表展示可纳入 OTA 包的资产类型，每项显示具体文件名与大小：

| 资产类型 | 必填性 | 示例 | 标签色 |
|----------|--------|------|--------|
| **Firmware** | Required | `smartwatch_matter_app_v3.2.1.bin · 1.24 MB` | 蓝色 |
| **OTA Signing Key** | Key | `KEY-OTA-001 · ECC P384` | 红色 |
| **Device Certificate** | Certificate | `DAC-2026-03A · Expires 2036-01-01` | 绿色 |
| **Device Config** | Optional | `factory_config_v1.json · 4.2 KB` | 绿色 |

> Firmware 为必选，其余可按需勾选。

**高级配置**

| 字段 | 类型 | 说明 |
|------|------|------|
| Target Chip | Select | 选择目标芯片（EFR32MG24 / ESP32-S3 等，来源于该产品的 Chip Config） |
| Compatible From Version | Text Input | 指定兼容的最低设备固件版本（如 `v2.0.0+`） |
| Release Notes | Textarea | 描述本次 OTA 变更内容 |

**Deploy to Mender 快速推送开关**

表单底部有一个紫色卡片区域，包含 Toggle Switch：
- 标题：`Deploy to Mender`
- 副标题：`Push directly to Mender OTA campaigns after creation`
- 开启时：创建 OTA Package 完成后，**自动打开 Push to Mender Drawer** 继续完成推送配置
- 关闭时（默认）：仅在 OBIS 内创建包记录，不触发 Mender 推送

#### 5.2.2 Drawer Footer 操作

| 按钮 | 行为 |
|------|------|
| `Cancel` | 关闭 Drawer，不保存 |
| `Create OTA Package` | 验证表单 → 调用 Vault 签名 → 创建包记录 → 若 Toggle 开启则进入 Mender 推送流程 |

> **Create OTA Package 按钮** 在 Package Name 和 Version 均有值、至少选中一项资产前保持 `disabled`（透明度 0.4，`cursor: not-allowed`）。

#### 5.2.3 创建成功后

- OTA Package 记录写入 OBIS 数据库，状态为 `Draft`（若未推送）或 `In use`（若推送成功）
- OTA Package 列表自动刷新，新建包出现在列表顶部
- Toast 提示：`OTA Package "xxx" created successfully.`

---

### 5.3 Push to Mender Drawer（三步流程）

**位置**：页面右侧全高 Drawer（宽度 580px）  
**标题区**：`Push to Mender` + `OTA Deployment` 蓝紫色 Badge  
**三步 Tab 导航**：`1 Connect Mender → 2 Deployment Config → 3 Push & Deploy`

---

#### STEP 1：Connect Mender（连接 Mender）

**目的**：配置 Mender 服务器连接信息，验证 Token 有效性。

**卡片 1 — Mender Server Connection**

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| Mender Server URL | Text Input | `https://hosted.mender.io` | 支持自托管实例 URL |
| Personal Access Token | Password Input | — | Mender Settings 页面生成；附外链 ↗ |
| Tenant ID | Text Input | — | Hosted Mender 专属，自托管可留空 |

**Token 验证**：
- 点击 `Test Connection` 按钮 → OBIS 后端代理调用 Mender Auth API
- 状态显示区（`token-status`）：
  - `idle`：灰色圆点 + "Enter token and click Test Connection"
  - `testing`：蓝色 Spinner + "Connecting to Mender..."
  - `success`：绿色 ✓ + "Connected · Tenant: [Tenant Name]"
  - `error`：红色 ✗ + 具体错误信息

**卡片 2 — OTA Package to Push**

展示当前待推送的 OTA 包摘要：
- 包名（如 `Security Update Pack v3.2.1`）
- 包含资产 Badges：Firmware / Key / Certificate
- 版本号（如 `v3.2.1`）
- Mender Artifact Name 输入框（monospace 字体，建议格式 `lowercase-hyphenated`，如 `smartwatch-security-update-v3.2.1`）

**Mender API Endpoints 参考面板**（折叠式信息卡）：

显示本次 Push 将调用的 API 端点，供技术人员参考：

```
POST  /api/management/v1/deployments/artifacts
POST  /api/management/v2/deployments/deployments
GET   /api/management/v2/inventory/groups
```

**Next 条件**：Token 验证通过（`success` 状态）且 Artifact Name 已填写。

---

#### STEP 2：Deployment Config（部署配置）

**目的**：选择目标设备分组、部署时间和 Rollout 策略。

**卡片 1 — Target Device Groups（目标设备分组）**

从 Mender Inventory API 拉取设备分组列表，以 Checkbox 形式展示：

| 分组属性 | 说明 |
|----------|------|
| 分组名 | 如 `prod-smartwatch-foxconn` |
| 设备数量 | 如 `1,800 devices · Shenzhen Foxconn` |
| 分组标签 | `Production`（橙色）/ `Staging`（黄色）|

- 支持多选（可同时向多个分组推送）
- 提供 `Refresh from Mender API` 按钮，手动重新拉取最新分组

**卡片 2 — Deployment Schedule（部署时间）**

Radio Button 二选一：

| 选项 | 说明 |
|------|------|
| **Deploy Immediately** | 设备在下次 Poll 周期时自动更新（默认选中） |
| **Schedule for Later** | 显示 datetime-local 时间选择器，指定开始时间 |

**卡片 3 — Rollout Strategy（发布策略）**

| 字段 | 类型 | 选项 | 说明 |
|------|------|------|------|
| Rollout Type | Select | All at once / Phased rollout / Manual selection | 发布方式 |
| Max Failure Rate | Number Input | 0–100% | 失败率超过阈值的人工确认门槛（见 §6.8.4） |
| Deployment Name | Text Input | — | Campaign 名称，如 `Security-Update-v3.2.1-Campaign` |

**Phased rollout 展开配置区**

当 Rollout Type 选择 `Phased rollout` 时，Rollout Strategy 卡片展开显示 Phase 配置表：

```
Rollout Type: [Phased rollout ▼]

Phase 配置:
┌────────────────────────────────────────────────────────────┐
│  Phase 1  [  5 ]%  →  First Start: [2026-04-10 10:00]     │
│  Phase 2  [ 15 ]%  →  +[ 24 ]h 后自动开始                  │
│  Phase 3  [ 剩余 ]  →  +[ 48 ]h 后自动开始（Mender 自动）  │
│                         [+ Add Phase]                       │
└────────────────────────────────────────────────────────────┘
实时校验: 5 + 15 = 20%，最终 phase 接管剩余 80% 设备 ✓
```

Phase 配置字段说明：

| 字段 | 类型 | 约束 | 说明 |
|------|------|------|------|
| Phase N 占比 | Number Input（%） | 1–99，各阶段总和须 < 100% | 对应 `phases[N].batch_size`，**整数百分比** |
| 首批开始时间 | datetime-local | 须晚于当前时间 | 对应 `phases[0].start_ts` |
| Phase N 间隔 | Number Input（小时） | ≥ 0 | 相对上一 phase 的延迟，OBIS 计算出绝对 `start_ts` |
| 最终 Phase | 只读展示 | 自动 = 100% - 各阶段总和 | 最后一个 phase 不填 `batch_size`，由 Mender 接管剩余设备 |

操作：
- `+ Add Phase`：最多支持 10 个自定义 phase（即最终 phase 之前最多 9 个带 batch_size 的 phase）
- 每行右侧有 `×` 删除按钮（至少保留 1 个自定义 phase）
- 各 phase 占比实时求和，接近 100% 时显示警告（须为最终 phase 保留设备）

---

#### STEP 3：Push & Deploy（推送执行）

**目的**：展示完整推送摘要，执行 Mender 推送，实时追踪各步骤状态。

**摘要卡（Deployment Summary）**

以 2×2 Grid 展示：
- Package（包名）
- Mender Server（服务器域名）
- Target Group（目标分组名）
- Devices（设备总数，如 `1,800 devices`）

**Push Progress（推送进度追踪）**

5 个串行执行步骤，每步显示：编号 / 操作名 / API Endpoint / 状态（Pending / Running / Done / Failed）

| 步骤 | 操作 | API |
|------|------|-----|
| 1 | Authenticate with Mender API | `POST /api/management/v1/useradm/auth/login` |
| 2 | Upload OTA Artifact | `POST /api/management/v1/deployments/artifacts` (multipart) |
| 3 | Verify Device Groups | `GET /api/management/v2/inventory/groups` |
| 4 | Create Deployment Campaign | `POST /api/management/v2/deployments/deployments` |
| 5 | Confirm Campaign Active | `GET /api/management/v2/deployments/deployments/{id}` |

步骤状态样式：
- `pending`：灰色圆圈数字
- `running`：蓝色旋转 Spinner
- `done`：绿色 ✓
- `failed`：红色 ✗ + 错误信息展开

**成功结果卡（Result Card）**

推送全部成功后展示绿色成功卡：
- 标题：`Successfully Deployed to Mender!`
- 副标题：`Artifact uploaded and campaign created. Devices will update on next check-in.`
- 信息：`Artifact ID`（来自 Mender 响应）+ `Deployment ID`
- CTA：`View in Mender Dashboard ↗`（跳转至 Mender UI）

**Phased Rollout 成功后额外展示 Phase 时间计划卡**：

当 Rollout Type 为 `Phased rollout` 时，成功卡下方追加 Phase 注册说明：

```
ℹ Phased Rollout Registered
  Phase 1 (5%  · ~90 devices)   → 2026-04-10 10:00 开始
  Phase 2 (15% · ~270 devices)  → 2026-04-11 10:00 开始
  Phase 3 (剩余 · ~1440 devices) → 2026-04-13 10:00 开始（Mender 自动接管）

  后续各阶段由 Mender 按计划自动执行，可在 Mender Dashboard 监控实时进度。
```

> 设备数为创建时 Mender 分组快照的估算值（`总设备数 × batch_size%`），实际执行数量以 Mender 为准。

**Drawer Footer 按钮变化**：

| 步骤 | 显示按钮 |
|------|----------|
| Step 1 | `Cancel` + `Next: Deployment Config →` |
| Step 2 | `← Back` + `Cancel` + `Next: Push & Deploy →` |
| Step 3（未推送） | `← Back` + `Cancel` + `Push to Mender`（绿色渐变） |
| Step 3（推送中） | 所有按钮 disabled |
| Step 3（推送成功） | `Done ✓`（绿色） |

---

## 6. 与 Mender 的集成方案（落地实施）

### 6.1 集成架构概述

```
┌──────────────────────────────────────────────────────────────────┐
│                         OBIS Cloud                               │
│                                                                  │
│  ┌─────────────────────┐      ┌─────────────────────────────┐   │
│  │  Product Workspace   │      │      Vault (HSM)             │   │
│  │  OTA Package Module  │─────▶│  OTA Artifact Signing        │   │
│  └──────────┬──────────┘      └─────────────────────────────┘   │
│             │                                                     │
│             │  OTA Artifact (signed .mender file)                │
│             ▼                                                     │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │          OBIS Mender Integration Service                  │   │
│  │  - 代理 Mender API 调用（避免 Token 直接暴露前端）          │   │
│  │  - 存储 Mender 连接配置（加密存储 Token）                   │   │
│  │  - 维护推送状态（步骤进度、Artifact ID、Deployment ID）     │   │
│  └───────────────────────────┬──────────────────────────────┘   │
└──────────────────────────────┼───────────────────────────────────┘
                               │ HTTPS / Mender REST API
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│                     Mender Server                                │
│  (Hosted: hosted.mender.io / Self-hosted)                        │
│                                                                  │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────┐  │
│  │  Deployments │  │    Inventory     │  │   User Admin      │  │
│  │  (Artifacts) │  │  (Device Groups) │  │  (Auth/Token)     │  │
│  └──────────────┘  └──────────────────┘  └──────────────────┘  │
│                                │                                 │
│                         Mender Client                            │
│                         (IoT Devices)                            │
└──────────────────────────────────────────────────────────────────┘
```

**关键设计决策**：  
- OBIS 不在前端直接调用 Mender API，而是通过 OBIS 后端的 **Mender Integration Service** 代理，保障 Token 安全
- Mender Personal Access Token 在 OBIS 后端加密存储（AES-256），不以明文返回前端

---

### 6.2 认证与连接（Step 1 后端实现）

#### 6.2.1 Token 存储

用户在 Step 1 输入 Token 后，OBIS 后端执行：

```
POST /obis/api/v1/workspaces/{workspace_id}/ota/mender-config
Body: {
  "server_url": "https://hosted.mender.io",
  "personal_access_token": "<encrypted>",
  "tenant_id": "5f7dXXXXXXXXXX"
}
```

- Token 使用 Vault 或平台 KMS 加密后存储
- 每个 Product Workspace 维护独立的 Mender 连接配置
- 配置保存后，用户下次打开 Drawer 时自动回填（Token 显示掩码）

#### 6.2.2 Test Connection

OBIS 后端代理调用：

```
POST https://{mender_server}/api/management/v1/useradm/auth/login
Authorization: Bearer {token}
```

- 成功（200）：返回 Mender JWT，OBIS 缓存至会话（TTL 30 分钟），前端显示 `Connected`
- 失败（401/403）：前端显示具体错误，如 "Invalid token or insufficient permissions"

---

### 6.3 Artifact 上传（Step 3 — Step 2）

#### 6.3.1 OTA Artifact 构建

OBIS 在推送前，将 OTA Package 的资产组装为 **Mender Artifact 格式**（`.mender` 文件）：

Mender Artifact 结构：
```
artifact.mender
├── header.tar.gz
│   ├── header-info       # artifact_name, device_types_compatible
│   ├── type-info         # update_type: rootfs-image
│   └── meta-data         # OBIS metadata: version, hash, product_id
└── data/
    └── 0000.tar.gz
        └── {firmware.bin}
```

- `artifact_name`：来自 Step 1 的 "Mender Artifact Name" 字段
- `device_types_compatible`：来自 OTA Package 的 Target Chip（映射为 Mender Device Type）
- OBIS 在 header 中注入扩展 meta-data：
  ```json
  {
    "obis_package_id": "OTA-2026-001",
    "obis_product_version": "v3.2.1",
    "obis_key_id": "KEY-OTA-001",
    "obis_cert_id": "DAC-2026-03A",
    "obis_sha256": "a3f7b2c8..."
  }
  ```

#### 6.3.2 Artifact 签名

Mender Artifact 在上传前，使用 Vault 中的 OTA Signing Key（ECC P384）对 artifact 进行数字签名：

```
OBIS Vault 签名流程：
artifact payload → SHA-256 → ECDSA Sign (KEY-OTA-001) → .sig 附加至 artifact
```

#### 6.3.3 调用 Mender Upload API

```http
POST https://{mender_server}/api/management/v1/deployments/artifacts
Authorization: Bearer {mender_jwt}
Content-Type: multipart/form-data

--boundary
Content-Disposition: form-data; name="artifact"; filename="smartwatch-security-update-v3.2.1.mender"
Content-Type: application/octet-stream

{artifact binary}
--boundary--
```

响应（201 Created）：
```json
{
  "id": "mdr-art-7f3a2b1c",
  "name": "smartwatch-security-update-v3.2.1",
  "device_types_compatible": ["EFR32MG24"],
  "size": 1302528
}
```

OBIS 保存 `artifact_id` 用于后续 Deployment 创建。

---

### 6.4 Device Group 同步（Step 2 前）

OBIS 拉取 Mender 中的设备分组：

```http
GET https://{mender_server}/api/management/v2/inventory/groups
Authorization: Bearer {mender_jwt}
```

响应：
```json
["prod-smartwatch-foxconn", "prod-smartwatch-wistron", "staging-smartwatch"]
```

OBIS 同时拉取每个分组的设备数量：
```http
GET https://{mender_server}/api/management/v2/inventory/groups/{group_name}/devices/count
```

将分组列表与设备数缓存 5 分钟（TTL），用户可点击 `Refresh from Mender API` 强制刷新。

---

### 6.5 Deployment Campaign 创建（Step 3 — Step 4）

OBIS 根据用户在 Step 2 选择的 Rollout Type，组装不同的 `phases` 数组，在**单次 POST** 中完整声明所有发布阶段。Mender 收到 Deployment 后，按 phases 中的 `start_ts` 自动推进各阶段，无需 OBIS 再次干预。

#### 6.5.1 All at once — 不传 phases

```http
POST https://{mender_server}/api/management/v2/deployments/deployments
Authorization: Bearer {mender_jwt}
Content-Type: application/json

{
  "name": "Security-Update-v3.2.1-Campaign",
  "artifact_name": "smartwatch-security-update-v3.2.1",
  "group": "prod-smartwatch-foxconn",
  "autogenerate_delta": false
}
```

不传 `phases` 字段（或传空数组），Mender 对分组内全部设备立即推送。

#### 6.5.2 Phased rollout — 组装 phases 数组

```http
POST https://{mender_server}/api/management/v2/deployments/deployments
Authorization: Bearer {mender_jwt}
Content-Type: application/json

{
  "name": "Security-Update-v3.2.1-Campaign",
  "artifact_name": "smartwatch-security-update-v3.2.1",
  "group": "prod-smartwatch-foxconn",
  "phases": [
    {
      "batch_size": 5,
      "start_ts": "2026-04-10T10:00:00.000Z"
    },
    {
      "batch_size": 15,
      "start_ts": "2026-04-11T10:00:00.000Z"
    },
    {
      "start_ts": "2026-04-13T10:00:00.000Z"
    }
  ],
  "autogenerate_delta": false
}
```

**phases 数组关键规则**（来自 Mender API 规范）：

| 规则 | 说明 |
|------|------|
| `batch_size` 是 **百分比整数**（非设备数） | 如 `5` = 5% 的分组设备 |
| **最后一个 phase 不传 `batch_size`** | Mender 自动接管剩余所有设备 |
| `start_ts` 是 **ISO 8601 绝对时间戳** | OBIS 后端根据首批时间 + 各阶段间隔计算得出 |
| 各阶段 `batch_size` 总和必须 **< 100%** | 需为最终 phase 保留剩余设备 |
| phases 数组长度 = 自定义 phase 数 + 1（最终 phase） | 最终 phase 无 `batch_size` |

响应（201 Created）：

```json
{
  "id": "dep-2026-0326-01",
  "name": "Security-Update-v3.2.1-Campaign",
  "artifact_name": "smartwatch-security-update-v3.2.1",
  "created": "2026-03-26T10:00:00Z",
  "status": "pending"
}
```

---

### 6.6 推送状态追踪（Step 3 — Step 5）

Campaign 创建成功后，OBIS 轮询确认 Campaign 已进入 Active 状态：

```http
GET https://{mender_server}/api/management/v2/deployments/deployments/{deployment_id}
Authorization: Bearer {mender_jwt}
```

轮询策略：每 3 秒一次，最多 10 次（30 秒超时）。  
当 `status` 变为 `inprogress` 或 `pending` 时，视为 Campaign 已激活，推送完成。

OBIS 将以下信息写入 OTA Package 记录：

```json
{
  "mender_artifact_id": "mdr-art-7f3a2b1c",
  "mender_deployment_id": "dep-2026-0326-01",
  "mender_server": "hosted.mender.io",
  "push_timestamp": "2026-03-26T10:00:32Z",
  "push_status": "success",
  "target_groups": ["prod-smartwatch-foxconn"],
  "device_count": 1800
}
```

OTA Package 状态更新为 `In use`，"Used By" 计数 +1。

---

### 6.7 API 端点汇总

| 步骤 | HTTP Method | Mender API Endpoint | 说明 |
|------|-------------|---------------------|------|
| Step 1 — Auth | POST | `/api/management/v1/useradm/auth/login` | Token 验证，获取 JWT |
| Step 3-1 | POST | `/api/management/v1/deployments/artifacts` | 上传 OTA Artifact（multipart） |
| Step 3-2 | GET | `/api/management/v2/inventory/groups` | 拉取设备分组 |
| Step 3-3 | GET | `/api/management/v2/inventory/groups/{group}/devices/count` | 获取分组设备数 |
| Step 3-4 | POST | `/api/management/v2/deployments/deployments` | 创建 Deployment Campaign（含 phases） |
| Step 3-5 | GET | `/api/management/v2/deployments/deployments/{id}` | 轮询 Campaign 状态 |

---

### 6.8 Phased Rollout 专项实现

#### 6.8.1 phases 数组构建逻辑（OBIS 后端）

OBIS Integration Service 接收用户在 Step 2 配置的 Phase 列表，计算出每个 phase 的绝对 `start_ts`，组装为 Mender 所需的 phases 数组：

```typescript
interface UserPhase {
  batchSizePercent: number;   // 1–99 的整数，如 5、15
  delayHoursAfterPrev: number; // 相对上一 phase 的小时数，第一个 phase 此字段忽略
}

interface PhaseConfig {
  userPhases: UserPhase[];     // 用户定义的自定义阶段（不含最终 phase）
  firstStartTime: Date;        // Phase 1 的绝对开始时间
}

interface MenderPhase {
  batch_size?: number;         // 最终 phase 不传此字段
  start_ts: string;            // ISO 8601 格式
}

function buildMenderPhases(config: PhaseConfig): MenderPhase[] {
  const phases: MenderPhase[] = [];
  let cumulativeHours = 0;

  // 构建用户定义的各自定义阶段
  for (let i = 0; i < config.userPhases.length; i++) {
    const phase = config.userPhases[i];

    if (i > 0) {
      cumulativeHours += phase.delayHoursAfterPrev;
    }

    const startTs = new Date(
      config.firstStartTime.getTime() + cumulativeHours * 3600 * 1000
    );

    phases.push({
      batch_size: phase.batchSizePercent, // e.g. 5, 15
      start_ts: startTs.toISOString()
    });
  }

  // 追加最终 phase：不传 batch_size，Mender 自动接管剩余设备
  const lastPhase = config.userPhases[config.userPhases.length - 1];
  cumulativeHours += lastPhase.delayHoursAfterPrev;
  const finalStartTs = new Date(
    config.firstStartTime.getTime() + cumulativeHours * 3600 * 1000
  );

  phases.push({
    // ← 故意不加 batch_size
    start_ts: finalStartTs.toISOString()
  });

  return phases;
}
```

**构建示例**：用户配置「Phase 1: 5% / Phase 2: 15%，首批 2026-04-10 10:00，间隔各 24h」

```
输入：
  userPhases = [
    { batchSizePercent: 5,  delayHoursAfterPrev: 0  },
    { batchSizePercent: 15, delayHoursAfterPrev: 24 }
  ]
  firstStartTime = 2026-04-10T10:00:00Z

输出 phases 数组：
  [
    { "batch_size": 5,  "start_ts": "2026-04-10T10:00:00.000Z" },
    { "batch_size": 15, "start_ts": "2026-04-11T10:00:00.000Z" },
    {                   "start_ts": "2026-04-12T10:00:00.000Z" }  ← 最终 phase，无 batch_size
  ]
```

#### 6.8.2 提交前端校验（前端 + 后端双重）

```typescript
function validatePhases(userPhases: UserPhase[], firstStartTime: Date): ValidationResult {
  // 规则 1：至少 1 个自定义 phase
  if (userPhases.length < 1) {
    return { valid: false, error: "至少需要配置 1 个 Phase" };
  }

  // 规则 2：不超过 9 个自定义 phase（最终 phase 由 Mender 自动处理）
  if (userPhases.length > 9) {
    return { valid: false, error: "最多支持 9 个自定义 Phase（第 10 个由 Mender 自动接管剩余设备）" };
  }

  // 规则 3：每个 phase 占比至少 1%
  if (userPhases.some(p => p.batchSizePercent < 1)) {
    return { valid: false, error: "每个 Phase 占比不能低于 1%" };
  }

  // 规则 4：各阶段总占比必须 < 100%（为最终 phase 保留剩余）
  const totalPercent = userPhases.reduce((s, p) => s + p.batchSizePercent, 0);
  if (totalPercent >= 100) {
    return { valid: false, error: `各阶段总占比 ${totalPercent}% 已达到或超过 100%，需为最终 Phase 保留剩余设备` };
  }

  // 规则 5：首批时间须晚于当前时间
  if (firstStartTime <= new Date()) {
    return { valid: false, error: "首批开始时间须晚于当前时间" };
  }

  // 规则 6：各 phase 间隔须 >= 0
  if (userPhases.some((p, i) => i > 0 && p.delayHoursAfterPrev < 0)) {
    return { valid: false, error: "Phase 间隔时间不能为负数" };
  }

  return { valid: true };
}
```

#### 6.8.3 Mender 设备数快照说明

Mender 在 Deployment 创建时，以当前分组的设备数为基准快照计算各 phase 的设备数量。OBIS 在 Step 3 的 Phase 计划展示中，基于此快照做估算展示：

```
Phase 1 (5%)  → 约 90 台设备    (= 1800 × 5%)
Phase 2 (15%) → 约 270 台设备   (= 1800 × 15%)
Phase 3 (剩余) → 约 1440 台设备  (= 1800 × 80%)
```

注意事项（UI 中以 tooltip 或 info 说明展示给用户）：
- 设备数在 Deployment 创建后**增加**：最终 phase 自动扩展接纳新设备
- 设备数在 Deployment 创建后**减少**：可能第一个 phase 就消化完所有设备
- 设备数为估算值，实际以 Mender 执行时为准

#### 6.8.4 Max Failure Rate 的处理策略

Mender 的 Phased Rollout 不直接暴露按失败率自动 abort 的简单 API 参数（Enterprise `update_control_map` 可实现，但配置复杂）。OBIS v1.1 对 Max Failure Rate 的处理策略：

| 场景 | OBIS 行为 |
|------|-----------|
| 用户设置了 Max Failure Rate | 在 Step 3 摘要卡中作为风险提示展示；不写入 Mender API |
| 超过阈值时 | OBIS 不自动干预；用户需登录 Mender Dashboard 手动 abort |
| 后续版本规划 | 接入 Mender Enterprise `update_control_map` 实现自动 abort |

> **当前版本（v1.1）**：Max Failure Rate 是**人工确认门槛**，用于 OBIS 侧的推送前风险告知，不映射为 Mender API 参数。

---

## 7. 数据模型

### 7.1 OTA Package 数据结构

```typescript
interface OTAPackage {
  id: string;                        // OBIS 内部 ID，如 "OTA-2026-001"
  workspace_id: string;
  name: string;                      // "Security Update Pack v3.2.1"
  version: string;                   // "v3.2.1"
  product_version_id: string;        // 关联的 Product Version ID
  
  included_assets: {
    firmware?: {
      id: string;
      name: string;
      size_bytes: number;
      sha256: string;
    };
    ota_key?: {
      key_id: string;
      algorithm: string;             // "ECC P384"
    };
    certificate?: {
      cert_id: string;
      expiry: string;
    };
    config?: {
      file_id: string;
      name: string;
      size_bytes: number;
    };
  };
  
  target_chip: string;               // "EFR32MG24"
  compatible_from_version?: string;  // "v2.0.0+"
  release_notes?: string;
  
  hash_sha256: string;               // 包体 Hash
  signature: string;                 // Vault 签名
  
  status: "draft" | "in_use" | "deprecated";
  
  // Mender 集成信息
  mender_config?: {
    server_url: string;
    tenant_id?: string;
    artifact_name: string;
  };
  mender_artifact_id?: string;
  mender_deployment_id?: string;
  mender_target_groups?: string[];
  mender_device_count?: number;
  mender_rollout_type?: "all_at_once" | "phased";
  mender_phases?: MenderPhaseRecord[];  // 仅 phased 时有值，记录实际推送的 phases
  mender_push_status?: "success" | "failed" | "pending";
  mender_push_timestamp?: string;
  
  created_at: string;
  created_by: string;
  used_by_count: number;             // 被多少 Mender Deployment 引用
}
```

### 7.2 Phased Rollout 配置数据结构

```typescript
// OBIS 侧存储的用户配置（UI 输入）
interface PhaseConfig {
  userPhases: UserPhase[];           // 用户定义的自定义阶段（不含最终 phase）
  firstStartTime: string;            // ISO 8601，Phase 1 开始时间
}

interface UserPhase {
  batchSizePercent: number;          // 1–99 的整数（百分比）
  delayHoursAfterPrev: number;       // 相对上一 phase 的延迟小时数（第一个 phase 忽略）
}

// 实际发送给 Mender API 的 phase 对象
interface MenderPhase {
  batch_size?: number;               // 最终 phase 不传此字段
  start_ts: string;                  // ISO 8601 绝对时间戳
}

// 推送成功后写入 OTA Package 记录的 phase 快照
interface MenderPhaseRecord {
  phase_index: number;               // 0, 1, 2, ...
  batch_size_percent?: number;       // 最终 phase 为 null
  start_ts: string;
  estimated_device_count: number;    // 基于快照设备数估算
}
```

### 7.3 Mender 连接配置（Workspace 级）

```typescript
interface MenderConfig {
  workspace_id: string;
  server_url: string;                // "https://hosted.mender.io"
  personal_access_token: string;     // 加密存储
  tenant_id?: string;
  verified: boolean;                 // 最近一次 Test Connection 是否成功
  verified_at?: string;
  created_at: string;
  updated_at: string;
}
```

---

## 8. 业务规则（BR）

### BR-OTA-001：OTA Package 必须关联 Approved 版本
创建 OTA Package 时，选择的 Firmware 资产必须来自状态为 `Approved` 的 Product Version。草稿或 Pending 状态的 Version 资产不可被纳入 OTA 包。

### BR-OTA-002：Firmware 为必选资产
创建 OTA Package 时，Firmware 资产为必选项，不可取消勾选。OTA 包中必须至少包含一个有效的、已签名（`⊘ Signed`）的 Firmware 文件。

### BR-OTA-003：OTA Signing Key 必须在 Vault 中处于 Active 状态
若用户选择 OTA Signing Key，该 Key 在 OBIS Vault 中的状态必须为 `Active`。`Suspended` 或 `Revoked` 的 Key 不可被选用，选择时显示警告。

### BR-OTA-004：Package Name 在 Workspace 内唯一
同一 Product Workspace 内，OTA Package Name 不可重复。系统在提交时校验，重复时提示用户修改。

### BR-OTA-005：Push to Mender 仅 Product Manager 可操作
Push to Mender 操作（包括配置 Mender 连接、执行推送）仅限 Product Manager 角色。Resource Manager 及以下角色只能查看 OTA Package 列表，不可触发推送。

### BR-OTA-006：Mender Token 必须先通过验证方可进入 Step 2
在 Push to Mender Drawer 中，只有当 Step 1 的 "Test Connection" 返回成功状态，`Next` 按钮才可点击。未验证的 Token 不允许继续配置 Deployment。

### BR-OTA-007：至少选择一个 Target Device Group
Step 2 中，用户必须至少勾选一个 Mender 设备分组，方可点击 `Next: Push & Deploy`。未选择分组时，`Next` 按钮保持 disabled。

### BR-OTA-008：推送过程中不可关闭 Drawer
Step 3 推送进行中（任意步骤处于 Running 状态），Drawer 的 Cancel 按钮和关闭按钮均为 disabled，防止用户中途退出导致状态不一致。

### BR-OTA-009：推送失败须提供明确错误信息
任一推送步骤失败（API 返回 4xx/5xx），OBIS 必须：1）停止后续步骤执行；2）将失败步骤图标变为红色 ✗；3）展示具体错误信息（HTTP Status Code + Mender 返回的 error message）；4）提供 `Retry` 按钮允许重试。

### BR-OTA-010：OTA Package 被推送后状态变为 In use，不可删除
一旦 OTA Package 成功推送至 Mender（有关联的 `mender_deployment_id`），其状态变为 `In use`，不可从 OBIS 直接删除。需先在 Mender 侧终止 Campaign，再通过 OBIS 标记为 Deprecated 后方可删除。

### BR-OTA-011：Mender Token 加密存储，不以明文返回前端
用户输入的 Mender Personal Access Token 在 OBIS 后端加密存储，前端 API 响应中仅返回掩码字符串（如 `eyJ***...***`），不返回完整 Token。

### BR-OTA-012：Phased Rollout 各阶段 batch_size 总和必须严格小于 100%
当用户选择 Phased rollout 策略时，所有自定义 phase 的 `batch_size` 百分比之和必须严格 < 100%（如 5% + 15% = 20%，剩余 80% 由 Mender 的最终 phase 自动接管）。等于或超过 100% 时，前端实时提示校验错误，禁止提交。每个自定义 phase 的 `batch_size` 最低为 1%。

### BR-OTA-013：Device Group 列表最多缓存 5 分钟
从 Mender Inventory API 拉取的设备分组列表在 OBIS 端缓存不超过 5 分钟。用户可点击 `Refresh from Mender API` 按钮强制刷新。

### BR-OTA-014：Mender Artifact Name 使用小写连字符格式
Mender Artifact Name 字段的输入值须符合 Mender 命名规范：小写字母、数字、连字符组成（`^[a-z0-9-]+$`）。输入不合规时，字段下方显示格式提示说明。

### BR-OTA-015：Compatible From Version 为可选字段
`Compatible From Version` 字段为选填，若填写则写入 Mender Artifact 的 meta-data，供设备侧 Mender Client 做版本兼容性校验。若不填写，则不限制设备升级前版本。

### BR-OTA-016：Phased Rollout 首批时间须晚于当前时间
当 Rollout Type 为 Phased rollout 时，Phase 1 的 `start_ts`（首批开始时间）必须晚于 OBIS 后端接收到请求的当前时间。前端 datetime-local 选择器限制最早可选时间，后端提交时二次校验；校验失败返回 422，并提示 "Phase 1 start time must be in the future"。

### BR-OTA-017：Phased Rollout 的 Max Failure Rate 当前版本仅作人工确认门槛
v1.1 版本中，Max Failure Rate 字段仅在 Step 3 摘要卡中作为风险提示展示，不映射为 Mender API 参数，不触发 Mender 侧的自动 abort。OEM 如需在超过失败率时自动终止 Campaign，须手动登录 Mender Dashboard 操作。此限制须在 UI 中以 info 提示告知用户。

---

## 9. 验收标准（AC）

### AC-OTA-001：OTA Package 列表正常展示

**Given** 用户进入 Product Workspace 的 Overview Tab  
**When** 当前产品已创建至少一个 OTA Package  
**Then**  
- OTA Package Section 显示包列表，包含：Package Name、Version Badge、Asset Pills（Firmware/Key/Certificate）、Hash 截断、Status、Used By 数字  
- Package Name 可点击，点击后展开包详情  
- 每行 ⋯ 菜单包含：View Detail / Push to Mender / Delete  
- 无 OTA Package 时显示空状态组件（含 `Create OTA Package` CTA）

### AC-OTA-002：Create OTA Package 表单验证

**Given** Product Manager 点击 `Create OTA Package` 按钮  
**When** Drawer 打开  
**Then**  
- `Create OTA Package` 提交按钮默认 disabled（opacity 0.4，cursor not-allowed）  
- 填写 Package Name 和 Version 后，`Firmware` Checkbox 已勾选，按钮变为 enabled  
- 提交前 Package Name 为空时，字段边框变红并显示 "Package Name is required"  
- Version 为空时，字段边框变红并显示 "Version is required"

### AC-OTA-003：Create OTA Package 成功创建

**Given** Product Manager 填写完整的 OTA Package 表单  
**When** 点击 `Create OTA Package`  
**Then**  
- 系统调用 Vault 对包体进行签名，生成 SHA-256 Hash  
- 创建成功后，Drawer 关闭，OTA Package 列表刷新，新包出现在列表顶部  
- Toast 提示：`OTA Package "[名称]" created successfully.`  
- 新建包初始状态为 `Draft`（未推送）

### AC-OTA-004：Deploy to Mender Toggle 触发推送流程

**Given** Create OTA Package 表单中，用户开启 `Deploy to Mender` Toggle  
**When** 点击 `Create OTA Package`  
**Then**  
- 创建 OTA Package 成功后，自动关闭 Create Drawer 并打开 Push to Mender Drawer  
- Push to Mender Drawer 的 Step 1 中，"OTA Package to Push" 卡片自动显示刚创建的包信息

### AC-OTA-005：Mender Test Connection — 成功场景

**Given** 用户在 Step 1 输入有效的 Mender Server URL 和 Personal Access Token  
**When** 点击 `Test Connection`  
**Then**  
- 状态显示 Spinner + "Connecting to Mender..."  
- OBIS 后端调用 Mender Auth API，成功后显示 `Connected · Tenant: [Tenant Name]`（绿色 ✓）  
- `Next: Deployment Config →` 按钮变为 enabled  
- Token 有效期缓存 30 分钟（同一 Drawer 会话内无需重新验证）

### AC-OTA-006：Mender Test Connection — 失败场景

**Given** 用户输入无效 Token  
**When** 点击 `Test Connection`  
**Then**  
- 状态显示红色 ✗ + 错误信息（如 "401 Unauthorized: Invalid token"）  
- `Next` 按钮保持 disabled  
- 用户修改 Token 后，状态重置为 `idle`

### AC-OTA-007：Device Group 列表加载

**Given** 用户成功进入 Step 2  
**When** Step 2 页面加载  
**Then**  
- 自动从 Mender Inventory API 拉取设备分组，以 Checkbox 列表展示  
- 每个分组显示：分组名、设备数量、工厂信息、分组标签（Production/Staging）  
- 点击 `Refresh from Mender API` 强制刷新分组列表  
- 未选择任何分组时，`Next: Push & Deploy →` 按钮为 disabled

### AC-OTA-008：推送进度实时追踪

**Given** 用户进入 Step 3 并点击 `Push to Mender`  
**When** 推送开始  
**Then**  
- 5 个步骤依次从 Pending → Running → Done  
- 当前执行步骤显示蓝色 Spinner，已完成步骤显示绿色 ✓  
- 推送全部完成后，成功结果卡展示 Artifact ID 和 Deployment ID  
- OTA Package 状态更新为 `In use`，`Used By` +1  
- 显示 `View in Mender Dashboard ↗` 外链按钮（指向 Mender UI Deployments 页面）

### AC-OTA-009：推送步骤失败处理

**Given** Step 3 推送中，任一步骤 API 调用返回错误  
**When** API 响应 4xx 或 5xx  
**Then**  
- 失败步骤图标变为红色 ✗  
- 后续步骤保持 Pending 不执行  
- 展示具体错误信息（HTTP Status + Mender error body）  
- `Retry` 按钮出现，点击后从失败步骤重新开始  
- `Cancel` 按钮重新 enabled，允许用户放弃操作

### AC-OTA-010：推送中不可关闭 Drawer

**Given** Push to Mender Drawer 的 Step 3 推送进行中（任一步骤为 Running）  
**When** 用户尝试点击 `Cancel` 或 Drawer 关闭按钮  
**Then**  
- `Cancel` 按钮和 × 关闭按钮均为 disabled，不响应点击  
- Overlay 点击关闭行为同样被禁用

### AC-OTA-011：In use 包不可删除

**Given** OTA Package 状态为 `In use`（已关联 Mender Deployment）  
**When** 用户点击 ⋯ 菜单中的 Delete  
**Then**  
- 显示确认弹窗，说明 "This package is currently used by an active Mender deployment and cannot be deleted."  
- Delete 按钮为灰色 disabled 状态  
- 仅显示 `Close` 按钮，不执行删除

### AC-OTA-012：OTA Package 芯片过滤

**Given** 产品包含多芯片（EFR32MG24 + ESP32-S3）  
**When** 用户创建 OTA Package 时选择 Target Chip  
**Then**  
- Target Chip 下拉列表仅显示该产品已配置的芯片  
- 选择后，Firmware 资产选择列表自动筛选出该芯片对应的 Firmware 文件  
- Mender Artifact 的 `device_types_compatible` 字段填入对应芯片型号

### AC-OTA-013：Phased Rollout — 多 phase 配置与校验

**Given** 用户在 Step 2 Rollout Type 选择 `Phased rollout`  
**When** Rollout Strategy 卡片展开  
**Then**  
- 显示 Phase 配置表，默认 1 个自定义 phase（5%，间隔 0h）+ 最终 phase（只读，显示"剩余 95%"）  
- 用户可增加 phase（最多 9 个自定义 phase），每个 phase 有独立的占比输入和间隔时间输入  
- 各 phase 占比实时求和并展示剩余百分比；总和 ≥ 100% 时字段变红并显示错误提示，`Next` 按钮 disabled  
- 首批开始时间选择器限制最早为当前时间 +5 分钟  
- 提交时，OBIS 后端按累计间隔计算各 phase 的绝对 `start_ts`，组装完整 phases 数组

### AC-OTA-014：Scheduled Deployment

**Given** 用户在 Step 2 选择 `Schedule for Later`  
**When** 出现 datetime-local 时间选择器  
**Then**  
- 用户可选择未来时间  
- 所选时间不可早于当前时间（前端 + 后端双重校验）  
- 对于 All at once 模式：所选时间写入 Mender API 的单个 phase `start_ts`  
- 对于 Phased rollout 模式：所选时间作为 Phase 1 的 `firstStartTime`，各后续 phase `start_ts` 在此基础上叠加间隔

### AC-OTA-015：Phased Rollout — phases 数组正确构建并发送至 Mender

**Given** 用户配置了 2 个自定义 phase（5% / 15%，间隔 24h），首批时间 2026-04-10 10:00  
**When** Step 3 执行 "Create Deployment Campaign"  
**Then**  
- OBIS 后端构建并发送的 `phases` 数组为：
  ```json
  [
    { "batch_size": 5,  "start_ts": "2026-04-10T10:00:00.000Z" },
    { "batch_size": 15, "start_ts": "2026-04-11T10:00:00.000Z" },
    {                   "start_ts": "2026-04-12T10:00:00.000Z" }
  ]
  ```
- 最终 phase **不含** `batch_size` 字段  
- Mender API 返回 201，Campaign 创建成功  
- Step 3 成功卡下方显示 Phase 时间计划，各 phase 的设备估算数基于分组快照计算

### AC-OTA-016：Phased Rollout — 成功后展示 Phase 计划

**Given** Phased rollout 推送成功（Step 3 全部步骤完成）  
**When** 成功结果卡展示  
**Then**  
- 绿色成功卡下方追加 "Phased Rollout Registered" 信息区  
- 显示每个 phase 的：序号、占比%、估算设备数、绝对开始时间  
- 最终 phase 标注"Mender 自动接管剩余设备"  
- 提示文案：「后续各阶段由 Mender 按计划自动执行，可在 Mender Dashboard 监控实时进度」  
- `View in Mender Dashboard ↗` 链接可用

---

*文档结束 — v1.1*

*变更记录：v1.1（2026-04）— 新增 §5.3 Step 2 Phased Rollout UI 详细规格、§6.5 分 All at once / Phased 两种 payload、§6.8 Phased Rollout 专项实现（phases 构建逻辑、校验规则、设备数快照说明、Max Failure Rate 策略）；新增 §7.2 数据结构；更新 BR-OTA-012/016/017；更新 AC-OTA-013/014/015/016。*

*For technical questions on Mender API integration, refer to [Mender API Documentation](https://docs.mender.io/api/) and SNOWBALL internal integration guide.*  
*Contact: find.us@snowballtech.com*
