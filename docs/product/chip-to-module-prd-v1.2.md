# OBIS · Chip → Module 化改造 PRD

**产品名称：** OBIS Product Workspace  
**功能模块：** 全站 Chip → Module 迁移  
**文档版本：** V1.2  
**基于落地版本：** Module.zip + Module02.zip（2026-04-12）  
**状态：** 待研发 — 补充遗留改动

---

## 1. 背景与目标

### 1.1 问题描述

当前 OBIS Product Workspace 以**芯片型号（Chip）**作为资产绑定的基准单位。这导致：

- 供应链芯片替换时资产需重建
- OEM 的资产定义权受芯片厂商规格约束
- 多 SoC 场景下资产树冗余、治理困难

### 1.2 解决方案

引入 **Module（产品功能模组）** 作为资产绑定的新基准单位：

> Module = 产品功能语义（OEM 定义）+ 绑定芯片（技术约束，可变）

### 1.3 已确认的产品决策

| 决策编号 | 决策内容 | 状态 |
|---|---|---|
| PDR-MOD-001 | Overview 采用 **Tab 切换，单 Module 视角** | ✅ 已确认 |
| PDR-MOD-002 | `Chip Config` 标题及 `chip-level configuration` 副标题**保持不变** | ✅ 已确认 |
| PDR-MOD-003 | 其他资产区块副标题（Key/Certificates/Firmware/Factory Data）**chip → module** | ✅ 已落地（Module02.zip）|
| PDR-MOD-004 | Create Batch **不新增独立 Module 字段**，Version 与 Module 1:1 绑定，Version 字段含 Module 信息 | ✅ 已确认 |
| PDR-MOD-005 | 多脚本 Active Warning Banner 作为后续 P1 开发任务，不在 Module01/02.zip 版本中 | ✅ 已确认 |

### 1.4 已落地内容（Module.zip + Module02.zip）

- ✅ Overview：Module Tab 切换、Production-Ready Version Module 列、Batch Management Module 列、Split Buttons
- ✅ Assets：Module Tab 切换、Add Module 按钮与弹窗、Key/Certificates/Firmware/Factory Data 副标题改为 module-scoped
- ✅ Version 列表：Module 列 + Filter + Split Button
- ✅ Create Version：Select Module 字段、Copy from history Module、Key/Certificates/Firmware/Factory Data 副标题改为 module-scoped
- ✅ Create Batch：Version 字段含 Module 信息（V1.0.1_ModuleA），历史批次含 Module 名
- ✅ Device：Module 列（新增）
- ✅ 全局 Module 色点系统（Module_A 蓝 / Module_B 绿 / Module_C 橙）

### 1.5 本 PRD 范围（遗留改动，共 3 个 Story）

> 注：S2（Chip Config 重命名）、S4（独立 Module 字段）已确认不需要，从 PRD 中移除。

| Story | 内容 | 优先级 |
|---|---|---|
| S1 | Overview Tab 切换方案的补充细节 BR | P1 |
| S5 | 多脚本 Active Warning Banner | P1 |
| S6 | Assets "All Modules" 全览入口 | P2 |
| S7 | Create Version Module 未选时 Empty State | P2 |

---

## 2. 方案说明

### 方案三（已确认落地版本）

| 页面 | 交互方式 | 状态 |
|---|---|---|
| Overview | **Tab 切换，单 Module 视角**（PDR-MOD-001）| ✅ 已确认并落地 |
| Assets | Module Tab 切换 + 副标题改为 module-scoped | ✅ 已落地 |
| Version 列表 | 页面内 Module 列 + 筛选 + Split Button | ✅ 已落地 |
| Create Version | 强制先选 Module，资产区按选中 Module 加载 | ✅ 已落地 |
| Create Batch | Version 与 Module 1:1 绑定，Version 字段含 Module 信息 | ✅ 已落地（PDR-MOD-004）|

---

## 3. User Stories

---

### Story S1 · Overview Tab 切换方案补充 BR

**优先级：** P1  
**状态：** 需确认行为细节（基础框架已落地）

**As** 产品经理  
**I want** Overview Tab 切换行为有明确规则  
**So that** 多 Module 下的导航体验一致

#### AC-S1

```
Given  进入 Product Workspace Overview 页
When   页面初次加载
Then   - 默认选中第一个 Module Tab（按 Module 创建时间排序的第一个）
       - 当前 Tab 下展示该 Module 的资产卡片（Resource Overview）、关联版本、相关批次
       - Batch Management 表格跨 Module 全量展示，不随 Tab 切换
       - Production-Ready Version 列表只展示当前 Tab Module 的版本

Given  用户切换至不同 Module Tab
When   Tab 点击事件触发
Then   - Resource Overview 区域更新为该 Module 的资产汇总
       - Production-Ready Version 列表更新为该 Module 的版本
       - Batch Management 表格不变（跨 Module 全量展示，支持 Module 列筛选）
       - URL query param 可选：`?module=Module_A`，支持刷新后保持选中 Tab
```

#### BR-S1

- **BR-S1-01**：Tab 默认选中规则：当前 Workspace 下 Module 按创建时间升序排列，默认第一个
- **BR-S1-02**：Batch Management 表格**不随 Tab 切换**，始终跨 Module 全量展示，通过 Module 列支持筛选
- **BR-S1-03**：Production-Ready Version 列表**随 Tab 切换**，只展示当前 Tab Module 的版本
- **BR-S1-04**：Tab 顺序：按 Module 创建时间升序
- **BR-S1-05**：当 Workspace 只有一个 Module 时，Tab 栏只显示一个 Tab，不显示切换 UI，页面直接展示该 Module 内容

---

### Story S5 · Create Batch 多脚本 Active Warning Banner

**优先级：** P1  
**依据：** PDR-MOD-005，从 Module02.zip 版本中移出，作为独立后续任务

**As** Batch Manager  
**I want** 在创建批次时看到多脚本冲突警告  
**So that** 我知道当前 Module 下有多个同类型 active 脚本，能在生产前处理冲突，避免编程站执行歧义

#### AC-S5-1（触发条件）

```
Given  在 Create Batch 页面，Version 字段已选（如 V1.0.1_ModuleA，隐含 Module_A）
When   系统在后台检测 Module_A 下的 Factory Tooling / Programming Script 资产
       且检测到 ≥ 2 个同类型（同 script_type）的 Active 状态脚本
Then   在 Programming Station Software Package 区域上方显示 Warning Banner：
       - 图标：⚠️ 警告色（amber）
       - 标题：Multiple active scripts detected
       - 内容："N provisioning scripts of the same type ({{script_type}}) are active for {{Module 名}}.
                All will be included in this batch, which may cause execution conflicts
                on the Programming Station."
       - 操作链接："Go to Assets to deactivate unused scripts →"（跳转至 Assets 页 Module_A Tab）
```

#### AC-S5-2（不触发条件）

```
Given  在 Create Batch 页面，Version 字段已选（隐含 Module）
When   系统检测该 Module 下每种 script_type 只有 ≤ 1 个 Active 脚本
Then   不显示 Warning Banner，Programming Station Software Package 区域正常展示
```

#### AC-S5-3（不阻断提交）

```
Given  Warning Banner 已显示
When   用户填写完表单后点击 Create 按钮
Then   - 允许创建批次成功（Banner 不阻断流程）
       - Audit Log 中记录额外字段：
         "multi_script_warning_acknowledged": true,
         "conflicting_scripts": ["script_id_1", "script_id_2"]
```

#### AC-S5-4（Banner 生命周期）

```
Given  Warning Banner 已显示
When   用户点击 Banner 中的跳转链接
Then   跳转至 Assets 页，自动切换到对应 Module Tab，定位至 Factory Tooling 区块

Given  用户在 Assets 页停用了多余脚本后返回 Create Batch
When   再次触发 Version 选择或页面刷新
Then   重新执行脚本检测；若已解决冲突，Banner 消失
```

#### BR-S5

- **BR-S5-01**：脚本冲突检测的触发时机：Version 下拉 onChange 事件触发时，异步调用检测接口
- **BR-S5-02**：检测 API：`GET /workspaces/{workspaceId}/modules/{moduleId}/scripts/active-conflict`  
  响应：`{ hasConflict: boolean, conflictingScripts: [{ scriptType: string, scripts: [{id, name}] }] }`
- **BR-S5-03**：`script_type` 粒度：以 `factory_tooling.type` 字段为准（如 `programming_script` / `attachment_file` 各自独立判断）
- **BR-S5-04**：Banner 不阻断，用户可以直接 Create；创建成功后 Audit Log 必须记录 `multi_script_warning_acknowledged: true`
- **BR-S5-05**：跳转 Assets 时，URL 携带 `?module={moduleId}&section=factory-tooling`，前端自动定位

---

### Story S6 · Assets 新增 "All" Module 全览 Tab

**优先级：** P2  

**As** Resource Manager  
**I want** 在 Assets 页可以一次性查看所有 Module 的资产  
**So that** 不必逐个切换 Module 就能了解整个产品的资产全貌

#### AC-S6

```
Given  进入 Assets 页面
When   默认加载
Then   - Module Tab 栏首项为"All"选项（即：All / Module_A / Module_B / Module_C）
       - "All" Tab 默认不选中（保持原有默认 Tab = 第一个 Module）

Given  用户点击"All" Tab
When   Tab 切换触发
Then   - 各资产分类卡片（Chip Config / Key / Firmware...）下方按 Module 分组
       - 每组标题格式："{Module 名}（{绑定芯片型号}）"，带 Module 色点
       - 右侧锚点导航按 Module 分组（Module_A → Module_B → Module_C）
       - Add / Edit 等操作在子分组内执行，自动绑定该分组的 Module 上下文

Given  "All" Tab 下，用户点击某资产分类卡片内 Module 子分组的 Add 按钮
When   操作触发
Then   弹窗/表单中 Module 字段自动填充为该子分组所属 Module，不可更改
```

#### BR-S6

- **BR-S6-01**：All Tab 下的子分组顺序：按 Module 创建时间升序
- **BR-S6-02**：All Tab 下操作必须绑定 Module 上下文，不允许在无 Module 上下文的情况下创建资产
- **BR-S6-03**：All Tab 不影响原有单 Module Tab 的任何行为

---

### Story S7 · Create Version Module 未选时资产区 Empty State

**优先级：** P2  

**As** Version Manager  
**I want** 在选择 Module 之前看到明确的引导提示  
**So that** 我清楚需要先选 Module，不会误操作

#### AC-S7

```
Given  进入 Create Version 页面（通过 Split Button 点击后跳转，Module 字段为空）
When   页面渲染完成，Select Module 字段无值
Then   - Chip Config / Key / Firmware / Factory Data 等资产区块不渲染内容
       - 资产区域整体显示 Empty State 占位：
         - 图标：模组相关图标（如 🔲 或自定义 SVG）
         - 主文案："Select a Module to load assets"
         - 副文案："Choose a Module above to view and configure the assets for this version"

Given  用户在 Select Module 下拉中选择一个 Module（如 Module_A）
When   onChange 事件触发
Then   - Empty State 消失
       - 以 Skeleton Loading 动画加载 Module_A 下所有 Active 状态的资产
       - 加载完成后各资产卡片自动展开展示内容
       - 右侧 Module 导航面板标题更新为"Module Assets · Module_A（芯片型号）"

Given  用户已选择 Module_A 并配置了部分资产内容
When   用户切换 Select Module 为 Module_B
Then   弹出确认对话框：
       "Switching Module will clear all currently configured assets. Continue?"
       - 确认：清空资产区内容，加载 Module_B 资产
       - 取消：保持 Module_A 选中状态，不清空
```

#### BR-S7

- **BR-S7-01**：资产加载触发条件：Select Module onChange 事件（非页面初始化）
- **BR-S7-02**：加载状态：各资产卡片标题显示 Skeleton Loading 动画（灰色条状占位），避免白屏闪烁
- **BR-S7-03**：切换 Module 确认弹窗：仅当资产区已有用户修改内容时触发；若用户未做任何修改，直接切换不弹窗
- **BR-S7-04**：通过 Split Button 进入 Create Version 时，若已从 Split Button 菜单选择了 Module，Select Module 字段应预填充该 Module，并直接加载资产（跳过 Empty State）

---

## 4. 业务规则汇总（BR 索引）

| BR 编号 | 所属 Story | 规则描述 | 优先级 |
|---|---|---|---|
| BR-S1-01 | S1 | 默认 Tab = Module 创建时间最早的那个 | P1 |
| BR-S1-02 | S1 | Batch Management 表格不随 Tab 切换，跨 Module 全量展示 | P1 |
| BR-S1-03 | S1 | Production-Ready Version 随 Tab 切换，只展示当前 Module | P1 |
| BR-S1-04 | S1 | Tab 顺序：Module 创建时间升序 | P1 |
| BR-S1-05 | S1 | 单 Module 时不显示 Tab 切换 UI | P1 |
| BR-S5-01 | S5 | 检测触发：Version onChange 异步 | P1 |
| BR-S5-02 | S5 | 检测 API 定义 | P1 |
| BR-S5-03 | S5 | script_type 粒度：factory_tooling.type | P1 |
| BR-S5-04 | S5 | Banner 不阻断，Audit Log 记录 | P1 |
| BR-S5-05 | S5 | 跳转 Assets 携带 module + section 参数 | P1 |
| BR-S6-01 | S6 | All Tab 子分组按 Module 创建时间升序 | P2 |
| BR-S6-02 | S6 | All Tab 操作必须绑定 Module 上下文 | P2 |
| BR-S6-03 | S6 | All Tab 不影响单 Module Tab 行为 | P2 |
| BR-S7-01 | S7 | 资产加载触发：Select Module onChange | P2 |
| BR-S7-02 | S7 | 加载时 Skeleton Loading 动画 | P2 |
| BR-S7-03 | S7 | 切换 Module 确认弹窗（有修改才触发）| P2 |
| BR-S7-04 | S7 | Split Button 预填 Module，跳过 Empty State | P2 |

---

## 5. 改动任务清单（供研发拆 Ticket）

### Sprint 1（P1 任务）

| Task ID | 页面 | 任务描述 | 关联 Story | 估算 |
|---|---|---|---|---|
| T-01 | Overview | 确认 Tab 切换的 BR 细节（Batch 不切换 / Version 随切换），对齐 BR-S1-02/03 | S1 | 0.5d |
| T-02 | Create Batch | 后端：脚本冲突检测 API（`/modules/{moduleId}/scripts/active-conflict`）| S5 | 1d |
| T-03 | Create Batch | 前端：Warning Banner 组件（版本选择后异步触发检测）| S5 | 0.5d |
| T-04 | Create Batch | 前端：Banner 跳转 Assets 逻辑（携带 module + section 参数）| S5 | 0.5d |
| T-05 | Create Batch | 后端：Audit Log 新增 `multi_script_warning_acknowledged` 字段 | S5 | 0.5d |

### Sprint 2（P2 任务）

| Task ID | 页面 | 任务描述 | 关联 Story | 估算 |
|---|---|---|---|---|
| T-06 | Assets | 前端：新增"All" Tab，各资产卡片按 Module 子分组展示 | S6 | 2d |
| T-07 | Assets | 前端：All Tab 下操作绑定 Module 上下文 | S6 | 1d |
| T-08 | Create Version | 前端：Select Module 为空时 Empty State 组件 | S7 | 0.5d |
| T-09 | Create Version | 前端：选中 Module 后 Skeleton Loading + 动态加载资产 | S7 | 1d |
| T-10 | Create Version | 前端：切换 Module 时确认弹窗（有修改才触发）| S7 | 0.5d |
| T-11 | Create Version | 前端：Split Button 进入时预填 Module，跳过 Empty State | S7 | 0.5d |

---

## 6. 验收标准汇总

| Story | 验收条件 | 测试类型 |
|---|---|---|
| S1 | 切换 Tab 验证：Version 列表更新，Batch 表不更新；单 Module 时无 Tab UI | UI + 功能测试 |
| S5 | 测试：Module_A 下 2 个同类型 active 脚本 → Banner 显示；1 个 → 不显示 | 功能测试 |
| S5 | 有 Banner 时创建批次成功；Audit Log 包含 `multi_script_warning_acknowledged: true` | 功能 + 审计测试 |
| S5 | Banner 跳转 Assets，自动切换 Module Tab，定位 Factory Tooling 区块 | UI 测试 |
| S6 | All Tab 下各资产类型均按 Module 子分组展示；操作时 Module 自动绑定 | 功能测试 |
| S7 | 进入 Create Version（无预填 Module）→ Empty State；选 Module → Skeleton → 资产加载 | UI + 功能测试 |
| S7 | 有修改时切换 Module → 弹窗；无修改时直接切换 | 功能测试 |
| S7 | 通过 Split Button 进入时 Module 预填，直接展示资产 | 功能测试 |

---

## 7. 已移除的 Story（版本历史）

| Story（v1.1）| 移除原因 |
|---|---|
| S2 · Chip Config 全站重命名 | **PDR-MOD-002**：业务决策保留 Chip Config 标题/副标题不改 |
| S3 · chip-scoped 文案替换 | 已在 Module02.zip 中落地，无需再跟进 |
| S4 · Create Batch 独立 Module 字段 | **PDR-MOD-004**：Version 与 Module 1:1 绑定，无需独立字段 |

---

*依据：OBIS Technical White Paper v3.2 · Module.zip + Module02.zip 落地实现 · chip-vs-module-binding-analysis.md*
