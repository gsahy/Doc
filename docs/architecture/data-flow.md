# 数据流与授权链

## 完整授权链（不可绕过）

```
Key Manager
  │ 在 Vault HSM 内创建密钥
  │ 授予 Product Manager 使用权
  ▼
Product Manager
  │ 创建 Product Workspace
  │ 定义 Governance Policy
  │ 邀请 Resource Manager / Version Manager / Batch Manager
  ▼
Resource Manager
  │ 上传固件
  │ 配置密码学材料（引用已授权密钥）
  │ 设置设备安全配置
  ▼
Version Manager
  │ 创建 Product Version（资产快照）
  │ 提交审批
  ▼
Product Manager
  │ 审批 Product Version
  │ 审批记录写入防篡改审计链
  ▼
Batch Manager
  │ 创建 Production Batch
  │ 指定：工厂 + 数量 + 有效期
  │ 约束：不超过 Governance Policy
  ▼
Vault
  │ 生成双层加密批次授权包
  │ 推送至目标 Factory Service
  ▼
Factory Service
  │ 验证签名 + 反重放
  │ 外层解密 → 固件/配置进沙箱（Path A）
  │ 内层密钥包 → EdgeHSM（Path B）
  ▼
EdgeHSM
  │ 硬件边界内解密，激活产品密钥
  │ 执行 usage policy（次数/有效期）
  ▼
Programming Station
  │ 固件烧录
  │ 设备 CSR → EdgeHSM 签发证书
  │ ECDH 安全通道注入对称密钥
  ▼
Device Production Record
  │ Chip ID + 证书指纹 + 固件版本 + 批次 ID
  │ 上报至 OBIS Cloud
  ▼
Trust Artifact 交接
    设备管理平台（AWS IoT / Azure IoT Hub / 自建）
```

---

## 批次授权包结构

```
┌─────────────────────────────────────────────┐
│  明文头（Plaintext Header）                   │
│  routing + valid_until + ephemeral_pub_key   │
│  Factory Service 无需解密即可验证有效期        │
├─────────────────────────────────────────────┤
│  外层加密（Outer Layer）                      │
│  ECDH(ephemeral, factory_identity) →        │
│  AES-256-GCM                                │
│  ┌───────────────────────────────────────┐  │
│  │  固件 URL + 校验和                     │  │
│  │  设备配置                              │  │
│  │  PS 软件包 URL                         │  │
│  │  Factory Service 访问凭证              │  │
│  │  ┌─────────────────────────────────┐  │  │
│  │  │  内层加密（Inner Layer）          │  │  │
│  │  │  GlobalPlatform Secure Channel  │  │  │
│  │  │  仅 EdgeHSM 硬件边界内可解密      │  │  │
│  │  │  - 产品密钥 + usage policy       │  │  │
│  │  │  - EdgeHSM 访问凭证              │  │  │
│  │  │  - issuance_timestamp（反重放）  │  │  │
│  │  └─────────────────────────────────┘  │  │
│  └───────────────────────────────────────┘  │
├─────────────────────────────────────────────┤
│  Vault ECDSA 数字签名（覆盖整包）             │
└─────────────────────────────────────────────┘
```

---

## 设备身份信任链

```
OBIS Vault Root CA（云端 HSM）
         │
         └── Intermediate CA（可委托给 OEM 自有 Root）
                   │
                   └── 设备证书（CN = Chip ID）
                             │
                             └── MQTT mTLS 认证
                                       │
                                       └── 设备管理平台信任此设备
```

---

## 反重放双层保护

| 层级 | 检查主体 | 机制 |
|------|---------|------|
| Factory Service 层 | Factory Service | 对比 `issued_at` + 已处理包列表 |
| EdgeHSM 层 | EdgeHSM 硬件 | 硬件单调计数器（不可重置，不可回滚）|

两层必须全部通过，才能激活密钥。任意一层失败即拒绝。
