# 用户角色说明

OBIS 采用两级角色模型，确保没有任何单一人员可以独立完成完整的生产授权流程。

---

## 租户级角色（Tenant-Scoped）

全局角色，由 Tenant Admin 分配。

| 角色 | 核心职责 | 不能做什么 |
|------|---------|-----------|
| **Tenant Admin** | 管理成员账号、分配角色 | 不能操作密钥、不能创建产品 |
| **Key Manager** | 在 HSM 内创建密钥，授予使用权给 Product Manager | 不能创建产品、不能发起生产 |
| **Product Manager** | 创建产品工作空间、审批版本、撤销批次 | 不能自己创建密钥，只能引用已授权的密钥 |
| **Factory Manager** | 注册工厂和 EdgeHSM 设备，管理烧录站 | 不能访问产品密钥，不能查看产品配置 |
| **Normal User** | 基础成员，无默认权限 | 需要被显式邀请才能操作 |

---

## 工作空间级角色（Workspace-Scoped）

产品级角色，由 Product Manager 在具体产品工作空间内分配。  
可以分配给同公司成员，也可以邀请外部合作方（ODM、合同工厂）。

| 角色 | 核心职责 | 典型承担方 |
|------|---------|-----------|
| **Resource Manager** | 上传固件、配置密码学材料、设备安全设置 | ODM 技术团队 |
| **Version Manager** | 创建 Product Version，提交审批 | ODM/OEM 研发 |
| **Batch Manager** | 创建生产批次，授权给工厂 | OEM 生产计划团队 |
| **Normal Member** | 只读，查看配置和生产状态 | 品控、审计 |

---

## 强制授权链

以下流程**不可绕过**，缺少任一步骤则后续操作完全阻断：

```
Key Manager 创建密钥
       ↓ 授予使用权
Product Manager 创建工作空间 + 审批 Product Version
       ↓
Batch Manager 创建 Production Batch
       ↓
Factory Manager 在工厂侧接收执行
       ↓
Programming Station 执行烧录
```

**关键设计**：Product Manager 无法独立创建密钥，Key Manager 无法独立授权生产，任何账号泄露都无法单独完成完整攻击链。
