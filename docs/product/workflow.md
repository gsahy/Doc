# 7步工作流：从准备到设备出厂

对应白皮书 Section 3 — Authorization-Based Device Provisioning in Practice

---

## 全流程总览

```
Step 0  准备          建立工作空间，配置密钥和角色
Step 1  资产配置       上传固件，配置密码学材料和设备安全设置
Step 2  产品版本       创建版本快照，提交 Product Manager 审批
Step 3  批次授权       基于已审批版本，向指定工厂发起授权
Step 4  工厂接收       Factory Service 验证授权包，EdgeHSM 激活密钥
Step 5  烧录执行       Programming Station 对每台设备执行配置
Step 6  记录上报       每台设备生产结果上报到云平台
Step 7  信任交接       Trust Artifact 交接给设备管理平台，支持上线认证
```

---

## Step 0：准备

**执行者**：Key Manager + Product Manager + Factory Manager

- Key Manager 在 Vault HSM 内创建设备 CA 密钥、OTA 密钥等
- Key Manager 将密钥使用权授予 Product Manager
- Product Manager 创建 Product Workspace，定义治理策略（单批次上限、批次有效期、审批模式）
- Factory Manager 注册工厂和 EdgeHSM 设备

---

## Step 1：数字资产配置

**执行者**：Resource Manager（可以是 ODM）

在 Product Workspace 内配置：
- **固件**：上传固件镜像，平台记录 SHA-256 校验和
- **密码学材料**：引用 Key Manager 授权的密钥（设备身份 CA、OTA 密钥、内容保护密钥）
- **设备配置**：安全启动策略、安全调试设置、芯片特定参数

---

## Step 2：产品版本

**执行者**：Version Manager 创建，Product Manager 审批

- Version Manager 将以上所有资产打包为一个 Product Version（版本快照）
- 提交给 Product Manager 审批
- 审批记录含审批者 ID + 时间戳，写入防篡改审计链
- **审批通过后，该版本才可用于批次创建**
- 任何修改必须创建新版本（不可原地修改）

---

## Step 3：批次授权

**执行者**：Batch Manager

基于已审批版本创建 Production Batch，指定：
- 目标工厂
- 授权数量（不超过工作空间上限）
- 有效期（不超过工作空间上限）
- 关联 ERP 工单号（可选，用于跨系统追溯）

**Vault 自动生成双层加密授权包**并推送至目标工厂。

---

## Step 4：工厂接收与策略执行

**执行者**：Factory Service（自动）

Factory Service 收到授权包后：
1. 验证 Vault 数字签名
2. 检查有效期（明文头，无需解密）
3. 反重放检查
4. 外层解密 → 固件/配置进入受保护沙箱（Path A）
5. 内层加密密钥包 → 送入 EdgeHSM，在硬件边界内解密激活（Path B）
6. EdgeHSM 独立验证硬件单调计数器

**Factory Service 全程无法接触明文产品密钥。**

---

## Step 5：烧录执行

**执行者**：Programming Station（每台设备）

对每台设备执行：
1. 固件烧录
2. 设备端生成密钥对（私钥永不出芯片）
3. 设备生成 CSR（CN = Chip ID）→ EdgeHSM 签发证书
4. OTA 对称密钥通过 ECDH 安全通道注入（Programming Station 看不到明文）
5. 启用安全启动
6. 最终验证

---

## Step 6：设备记录上报

**执行者**：Factory Service

每台设备烧录完成后上报：
- Chip ID
- 证书指纹（不含私钥）
- 固件版本 + 校验和
- 批次 ID、工厂 ID、烧录时间戳
- 烧录结果（成功/失败）

当授权数量耗尽时，EdgeHSM **自动销毁**该批次所有密钥。

---

## Step 7：Trust Artifact 交接

**执行者**：OBIS 平台（自动）

将以下信息交接给 OEM 的设备管理平台：
- 设备身份证书（设备上线 mTLS 认证用）
- 信任锚（CA 链）
- 每台设备的生产记录（追溯固件版本、批次、工厂）

**设备上线后**，使用 Programming Station 颁发的 X.509 证书进行 MQTT mTLS 认证，信任链从生产无缝延伸到运营。
