# Programming Station 模块详解

> 最后一公里执行层，对每台设备执行固件烧录、证书签发和密钥注入

**白皮书参考**：Section 4.6, 6.4, 6.5  
**代码位置**：`src/programming-station/`

---

## 分层架构

```
Programming Station Application（UI + 流程编排）
    └── Factory Service Agent CLI    ← 与 Factory Service 通信
    └── Provisioning Process Control ← OEM 提供的编排脚本
    └── Chip Adaptation CLI          ← 芯片厂商 CLI（esptool / STM32CubeProg）
    └── Programmer CLI               ← 烧录器驱动（J-Link / OpenOCD）
```

---

## 设备配置的 7 个步骤

每台设备从连接到烧录完成，经历以下步骤：

```
① 固件烧录（esptool / STM32CubeProgrammer）
② 读取设备信息（Chip ID）
③ 设备端生成密钥对 + CSR（私钥永不出芯片）
④ CSR → Factory Service → EdgeHSM → 证书颁发
⑤ 对称密钥通过 ECDH 安全通道注入
⑥ 启用安全启动（不可逆，需谨慎）
⑦ 最终验证（证书可读 + 安全启动状态）
```

---

## 设备证书与 Chip ID 的关系

**CSR 的 CN 由芯片自己生成，不是外部写入的：**

```
芯片上电
   ↓
TEE/SE 生成密钥对（私钥不出）
   ↓
芯片读取自己的 eFuse/OTP → Chip ID
   ↓
生成 CSR，CN = Chip ID（硬件固化，不可伪造）
   ↓
EdgeHSM 签发证书 → CN = Chip ID
```

所以证书里的 CN 和通信模组的 Chip ID **天然一致**，是身份验证的唯一锚点。设备上线时，MQTT Broker 验证证书 CN 就等同于验证了 Chip ID。

---

## 对称密钥注入安全通道（Section 6.5）

```
设备生成 ECDH 临时公钥
         ↓
EdgeHSM 执行 ECDH 密钥协商，派生会话密钥
         ↓
EdgeHSM 用会话密钥加密产品对称密钥
         ↓
加密载荷通过 Programming Station 传递
（Programming Station 只是搬运，看不到明文）
         ↓
设备在 TEE 内解密，获得对称密钥
```

---

## 芯片适配层

通过 `ChipAdapterFactory` 支持多种芯片，新增芯片只需实现 `BaseChipAdapter` 接口：

| 芯片 | 状态 | 烧录工具 |
|------|------|---------|
| ESP32-S3 | 实现框架 | esptool.py |
| STM32 | 实现框架 | STM32CubeProgrammer CLI |
| Mock | ✅ 完整实现 | 单元测试 / CI 使用 |
| Nordic nRF | 待实现 | nrfjprog |

---

## 关键代码文件

```
src/programming-station/
├── cli/
│   ├── provisioning_cli.py          ← 主编排器（7步流程）
│   └── factory_agent.py             ← Factory Service 通信 Agent
└── adapters/
    └── chip_adapter_factory.py      ← ESP32 / STM32 / Mock 适配器
```
