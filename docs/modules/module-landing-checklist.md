# Module.zip 落地确认清单

> 对照基准：chip-to-module-migration-v2.html（标注报告）+ chip-vs-module-binding-analysis.md（分析文档）  
> 落地基准：方案三 — Overview 全局 + Version/Batch 强制 Module 上下文  
> 日期：2026-04-12

---

## 1. 落地范围总览

| 页面 | 已落地 | 未落地 / 偏差 |
|---|---|---|
| Overview | ✅ 大部分落地 | ⚠️ 部分细节偏差 |
| Assets | ✅ 已落地（方案整体符合） | ⚠️ 筛选器交互存在偏差 |
| Version 列表 | ✅ 已落地 | ✅ 完全符合 |
| Create Version | ✅ 已落地 | ⚠️ 字段命名仍有 chip 遗留 |
| Create Batch（Manufacturing） | ✅ 已落地 | ⚠️ 部分字段命名/路径存在偏差 |
| Add Module 弹窗 | ✅ 已落地（新增功能）| — |
| Device 列表 | ✅ 新增 Module 列（超出原分析范围，符合方向）| — |

---

## 2. Overview 页面落地清单

### ✅ 已落地

| 编号 | 改动点 | 落地情况 | 截图依据 |
|---|---|---|---|
| O3 | 顶部 SoC 卡片改为 Module 维度展示 | ✅ 顶部改为 Module Tab 切换（Module_A / Module_B / Module_C） | Overview截图顶部Tab栏 |
| O4 | Production-Ready Version 版本行新增 Module 列 | ✅ 新增 Module 列，显示 Module_A / Module_B / Module_C，带颜色区分 | Overview Production-Ready Version区域 |
| O5 | Create Version 按钮改为 Split Button | ✅ 已改为带下拉箭头的 Split Button（`Create Version ▾`） | Overview右上角按钮 |
| O6 | Batch Management Version 列 Primary Chip 标签 | ✅ 已改为 Module 列，显示 Module_A / Module_B / Module_C | Overview Batch Management表格 |
| O7 | Create New Batch 按钮改为 Split Button | ✅ 已改为带下拉箭头的 Split Button（`Create Batch ▾`） | Overview右上角按钮 |
| O8 | Batch Management 表格新增 Module 列 | ✅ 已新增 Module 列 | Overview Batch表格 |

### ⚠️ 偏差 / 未完全落地

| 编号 | 预期改动 | 实际落地 | 偏差说明 |
|---|---|---|---|
| O1 | Resource Overview · Chip Config 卡片标题改为 Module Config | ⚠️ 落地为按 Module Tab 切换的独立视图（Resource-Module_A），Chip Config 标题**保留未改** | 分析文档要求改为 Module Config，实际仍显示 "Chip Config" |
| O2 | Chip Config 副标内容改为 Module 名列表 | ⚠️ 资源卡片显示 `Chip: EFR32MG24 ESP32-S3`，仍为芯片型号 | 未按 Module 维度显示，仍显示芯片型号 |
| O9 | Resource Overview 各卡片 Chip 字段改为 Module 名 | ⚠️ Chip Config 卡片副标内仍显示 `EFR32MG24 ESP32-S3` | 未完全改为 Module 维度 |
| — | Module Tab 切换概念 | ⚠️ 采用 Tab 切换而非"所有 Module 并排展示"方案三的全局展示 | **架构偏差**：方案三要求 Overview 全局展示所有 Module，实际实现为 Tab 切换（更接近方案一）|

> **重要架构偏差说明**：方案三核心是"Overview 全局展示（不切换）"，但实际落地采用了 Module Tab 切换。这是一个架构性决策偏差——Tab 切换更接近方案一。若业务决策选择 Tab 切换方案，需更新方案定义；若坚持方案三，Overview 须调整为全局展示。

---

## 3. Assets 页面落地清单

### ✅ 已落地

| 编号 | 改动点 | 落地情况 | 截图依据 |
|---|---|---|---|
| A1 | Assets 顶部新增 Module Tab 筛选 | ✅ 顶部新增 Module Tab（Module_A / Module_B / Module_C），点击切换 | Assets截图顶部Tab |
| A2 | 右侧锚点导航保留（Chip config / Keys / Certificate…） | ✅ 右侧 Module_A 导航存在 | Assets右侧导航区域 |
| A4 | Chip Config 卡片存在 | ⚠️ 标题仍为 "Chip Config"（未改为 Module Config）| Assets Chip Config区域 |
| A6 | Add Module 按钮 | ✅ 顶部右侧有 `+ Add Module` 按钮 | Assets右上角 |

### ⚠️ 偏差 / 未完全落地

| 编号 | 预期改动 | 实际落地 | 偏差说明 |
|---|---|---|---|
| A1 (改) | 筛选器改为 All Modules + 模块名 chips（方案三设计） | ⚠️ 实际使用 Tab 切换，不是 chips 筛选器 | 交互模式不同，Tab 切换每次只看一个 Module，不支持跨 Module 查看 |
| A3 | All Chips → All Modules 筛选 | ❌ 无 "All Modules" 筛选入口，Tab 切换只能单个 Module | 无法同时查看所有 Module 的资产全览 |
| A4 | Chip Config → Module Config 标题重命名 | ❌ 标题仍为 "Chip Config"，副标仍为 "chip-level configuration" | **关键遗漏**：核心重命名未执行 |
| A5 | Chip Config 副标题 chip-level → module-level | ❌ 未改，仍为 "Hardware security capabilities and chip-level configuration" | 文案未更新 |
| A_new | Add Chip 按钮改为 Add Module | ✅ 已落地为 Add Module，且弹窗标题为 "Add Module" | Assets右上角 |

---

## 4. Version 列表页落地清单

### ✅ 完全落地（符合分析预期）

| 编号 | 改动点 | 落地情况 | 截图依据 |
|---|---|---|---|
| V1 | 新增 Module 列 | ✅ 已新增 Module 列，显示 Module_A / Module_B / Module_C，带颜色区分 | Version列表 Module列 |
| V2 | Create Version 改为 Split Button | ✅ 已改为 Split Button（`Create Version ▾`） | Version列表右上角 |
| V3 | 版本行显示 Module 归属 | ✅ 每行 Module 列清晰标注 | Version列表 |
| V4 | Filter 筛选器 | ✅ 有 Filter 筛选入口（可按 Module 筛选） | Version列表Filter |

---

## 5. Create Version 页落地清单

### ✅ 已落地

| 编号 | 改动点 | 落地情况 | 截图依据 |
|---|---|---|---|
| CV1 | Select chip → Select Module | ✅ 字段标题已改为 `Select Module *` | Create Version页字段区域 |
| CV2 | Copy from history version → Copy from history Module | ✅ 字段已改为 `Copy from history Module`，下拉值含 Module 名（V3.2.1 · Module_A）| Create Version页右侧 |
| CV3 | 右侧面板 Module 导航存在 | ✅ 右侧有 Module 导航（Chip config / Keys / Certificate / Firmware / Matter Config / Factory Data）| Create Version右侧 |

### ⚠️ 偏差 / 未完全落地

| 编号 | 预期改动 | 实际落地 | 偏差说明 |
|---|---|---|---|
| CV4 | 资产区各 Section 副标题 chip-scoped → module-scoped | ❌ 仍为 chip-scoped/chip-level 描述（如：Key = "Chip-scoped cryptographic keys..."、Firmware = "Firmware binaries derived from chip configs..."）| **文案遗留**：多处 chip 描述未改 |
| CV5 | Chip Config → Module Config（Create Version内） | ❌ 仍为 "Chip Config"，副标仍为 "Hardware security capabilities and chip-level configuration" | 同 Assets 页的遗留问题 |
| CV6 | Module 未选时资产区 Empty State | ⚠️ 未确认（截图中 Select Module 为空时的行为不可见）| 需研发侧确认 |

---

## 6. Create Batch（Create Manufacturing）页落地清单

### ✅ 已落地

| 编号 | 改动点 | 落地情况 | 截图依据 |
|---|---|---|---|
| CB1 | Version 字段值包含 Module 信息 | ✅ Version 下拉值为 `V1.0.1_ModuleA`（含 Module 名）| Create Batch页Version字段 |
| CB2 | Copy from history batch 值含 Module 名 | ✅ 历史批次复制下拉值为 `Batch001_ModuleA` | Create Batch右侧 |
| CB3 | Tab 改名为 Manufacturing | ✅ Tab 已改为 `Manufacturing`（原为 `Batch`）| 顶部Tab栏 |

### ⚠️ 偏差 / 未完全落地

| 编号 | 预期改动 | 实际落地 | 偏差说明 |
|---|---|---|---|
| CB4 | 在 Version 字段前新增 Module 必选字段 | ❌ 无独立 Module 字段，Module 信息合并在 Version 值内（`V1.0.1_ModuleA`）| **逻辑遗漏**：用户无法独立选择 Module 后再选 Version，两者强绑定在 Version 字符串中 |
| CB5 | 多脚本 active 警告 Banner | ❌ 未见 Warning Banner | 功能缺失 |
| CB6 | 页面标题 "Create Batch" → "Create Manufacturing" | ✅ Tab 已改，但页面 H1 标题区域未截到，无法完全确认 | — |

---

## 7. Add Module 弹窗（新增功能）

| 项目 | 落地情况 | 截图依据 |
|---|---|---|
| 弹窗标题 "Add Module" | ✅ 已实现 | Dialog.png |
| 字段：Name | ✅ 自由输入 Module 名称 | Dialog.png |
| 字段：Add Chip 复选框 | ✅ 可选择是否绑定芯片 | Dialog.png |
| 字段：Vendor 下拉 | ✅ 可选芯片厂商（如 Telink）| Dialog.png |
| 字段：Series 下拉 | ✅ 可选芯片系列（如 TLSR 92X）| Dialog.png |
| 字段：Part 下拉 | ✅ 可选具体芯片型号（如 TLSR 9268J）| Dialog.png |
| 分析文档对应设计 | ✅ 符合"Module 绑定一颗或多颗芯片"的架构设计 | chip-vs-module-binding-analysis.md §3.1 |

---

## 8. Device 页（新增落地，超出原分析范围）

| 项目 | 落地情况 | 说明 |
|---|---|---|
| 新增 Module 列 | ✅ Device 列表第一列为 Module | 符合方向，原分析未涵盖 Device 页 |
| Module 颜色区分 | ✅ Module_A(蓝) / Module_B(绿青) / Module_C(橙)，颜色一致 | 全 Workspace 色点体系落地 |
| Version 列含 Module 信息 | ✅ Version 列显示 `V3.2.1 [EU]` 带 Region Tag | 符合分析设计 |

---

## 9. 全局色点系统落地确认

| 项目 | 落地情况 |
|---|---|
| Module_A 蓝色 | ✅ 全页面一致 |
| Module_B 绿/青色 | ✅ 全页面一致 |
| Module_C 橙色 | ✅ 全页面一致 |
| 跨页面颜色一致性 | ✅ Overview / Assets / Version / Batch / Device 颜色保持一致 |

---

## 10. 未落地 / 遗留问题汇总（需后续处理）

| 优先级 | 问题 | 所在页面 | 类型 |
|---|---|---|---|
| 🔴 P0 | Overview 架构方案偏差：Tab 切换 vs 全局展示 | Overview | 架构决策 |
| 🔴 P0 | `Chip Config` 标题未改为 `Module Config` | Assets / Create Version | 重命名 |
| 🔴 P0 | `chip-level configuration` 副标题未改为 `module-level` | Assets / Create Version | 文案 |
| 🔴 P0 | Create Batch 缺少独立 Module 字段，Module 仅嵌入 Version 字符串 | Create Batch | 逻辑 |
| 🟡 P1 | 所有 `chip-scoped` 描述文案未改为 `module-scoped` | Create Version / Assets | 文案 |
| 🟡 P1 | `Firmware binaries derived from chip configs` 未改 | Create Version Firmware区域 | 文案 |
| 🟡 P1 | 多脚本 active Warning Banner 未实现 | Create Batch | 功能 |
| 🟢 P2 | `Assets (6)` 无 "All Modules" 总览入口 | Assets | 交互 |
| 🟢 P2 | Module 未选时 Create Version 资产区 Empty State 未确认 | Create Version | 逻辑 |
