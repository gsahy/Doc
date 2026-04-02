## IoT 场景层

本项目实现了两个具体 IoT 场景，共享 OBIS 安全基础设施，但各有针对性的配置档案。

### 场景对比速览

```
智能家居场景                        工业监控场景
─────────────────────────────────   ─────────────────────────────────
设备：插座/温控器/门锁               设备：传感器节点/工业网关/HMI
芯片：ESP32-S3                      芯片：STM32 / ESP32-S3
证书：ECDSA P-256 / 10年            证书：ECDSA P-384 / 5年（更强）
OTA密钥：共享产品密钥               OTA密钥：每设备独立派生
调试：出厂永久锁定                  调试：挑战-响应，Vault授权，限时
OTA触发：静默推送                   OTA触发：维护窗口 + 人工授权
离线容忍：短期                      离线容忍：完全离线自治运行
合规：EU CRA                        合规：IEC 62443 SL2 + 变更管理
```

### 场景目录结构

```
src/scenarios/
├── smart-home/
│   ├── provisioning-profiles/   # OBIS 配置档案（ESP32-S3）
│   ├── devices/                 # 设备模拟器（插座/温控器）
│   ├── gateway/                 # 家庭网关
│   └── cloud/                   # 云端服务（规则引擎/OTA/影子）
│
├── industrial/
│   ├── provisioning-profiles/   # OBIS 配置档案（STM32，IEC 62443 SL2）
│   ├── devices/                 # 设备模拟器（传感器节点，带签名审计）
│   ├── edge/                    # 工业边缘网关（Modbus 桥接/离线自治）
│   └── scada/                   # SCADA 集成适配器
│
└── shared/
    ├── mqtt/                    # 共用 MQTT 工具（mTLS 连接管理）
    ├── telemetry/               # 共用遥测模型
    └── ota/                     # OTA 服务（支持两种场景策略）
```

### 运行场景 Demo

```bash
# 智能家居设备模拟
python -m src.scenarios.smart_home.devices.smart_home_device

# 工业传感器节点模拟
python -m src.scenarios.industrial.devices.industrial_sensor_node

# 工业边缘网关模拟
python -m src.scenarios.industrial.edge.industrial_edge_gateway

# OTA 更新演示（两场景对比）
python -m src.scenarios.shared.ota.ota_service

# 场景单元测试
pytest tests/unit/scenarios/ -v
```

### OBIS 与场景层的关系

```
OBIS 平台（安全基础设施）
    ├── Vault：生成 ECDSA P-256/P-384 设备证书 + 派生/共享对称密钥
    ├── EdgeHSM：工厂端硬件执行密钥注入
    └── Programming Station：烧录固件 + 配置密钥

        ↓ Trust Artifact 交接（Section 7, Step 7）

IoT 场景运行层
    ├── 智能家居：设备用 OBIS 证书做 MQTT mTLS，OTA 包用共享密钥验证
    └── 工业监控：设备用 OBIS 证书 + per-device 密钥做数据签名 + 端到端加密
```
