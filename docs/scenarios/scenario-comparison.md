# IoT 场景对比：智能家居 vs 工业监控

## 核心差异矩阵

| 维度 | 智能家居 | 工业监控 |
|------|---------|---------|
| **代表设备** | 智能插座、温控器、门锁、摄像头、网关 | PLC、传感器节点、工业网关、HMI 终端 |
| **连接协议** | MQTT over TLS (Wi-Fi / Zigbee) | MQTT + Modbus/OPC-UA (有线 / 4G) |
| **设备数量** | 数百万量级，消费者自装 | 数千量级，专业工程师部署 |
| **安全要求** | 用户隐私 + OTA 防篡改 | 功能安全 + 防止物理破坏 + 监管合规 |
| **密钥模型** | 设备唯一身份 + 共享 OTA 密钥 | 设备唯一身份 + 端到端加密 + 现场审计 |
| **OTA 策略** | 用户可延迟，后台静默 | 维护窗口，需现场确认，回滚保障 |
| **离线容忍** | 短期可忍受（< 30 分钟） | 必须离线运行（工厂断网场景） |
| **监管要求** | EU CRA / 消费品安全 | IEC 62443 / NERC CIP / ISO 27001 |
| **数据敏感度** | 用户行为数据（GDPR） | 生产数据 + 商业机密 |

## OBIS 配置差异

### 智能家居产品配置

```yaml
# 白皮书 Section 4.3.1 — 数字资产配置示例
firmware:
  signing: ECDSA P-256 (设备启动验证)
  ota_channel: 共享 AES-256 密钥（产品级，所有设备共享）
  rollback_protection: 版本号单调递增（Anti-rollback fuse）

device_identity:
  cert_validity: 10 年
  key_algorithm: ECDSA P-256
  subject_template: "CN=smarthome-{chip_id},O=OEM,OU=consumer"

symmetric_keys:
  - purpose: ota              # OTA 更新通道加密（shared product key）
  - purpose: cloud_comms      # MQTT 消息加密（per-device derived）

security_config:
  secure_boot: enabled
  secure_debug: locked_post_production
  flash_encryption: enabled
```

### 工业监控产品配置

```yaml
firmware:
  signing: ECDSA P-384 (更高安全强度)
  ota_channel: 维护窗口内人工触发，双重签名验证
  rollback_protection: 硬件 eFuse + 软件版本锁

device_identity:
  cert_validity: 5 年（更短，需定期轮换）
  key_algorithm: ECDSA P-384
  subject_template: "CN=industrial-{asset_id},O=OEM,OU=industrial,L={plant_id}"
  extended_attributes:
    - plant_id        # 工厂/产线标识
    - asset_tag       # 资产编号
    - safety_class    # IEC 62443 安全等级

symmetric_keys:
  - purpose: field_data_encryption    # 现场数据端到端加密（per-device）
  - purpose: scada_channel            # SCADA 通道密钥（per-device derived）
  - purpose: local_storage            # 本地数据加密（离线场景）

security_config:
  secure_boot: enabled
  secure_debug: field_service_only    # 现场维护时可用专用密钥解锁
  tamper_detection: enabled           # 物理防拆检测
  audit_log_signing: enabled          # 本地审计日志签名
```

## 设备生命周期对比

```
智能家居
  工厂配置 → 零售包装 → 消费者 APP 配网 → 云端激活 → OTA 持续更新 → 报废
                                 ↑ OBIS 管到这里    ↑ 设备管理平台接管

工业监控
  工厂配置 → 物流 → 现场安装（工程师） → 产线联调 → 生产运行 → 预防性维护 → 退役
                          ↑ OBIS 管到这里  ↑ SCADA/MES 接管
  （现场安装时可能需要 OBIS secure debug 重新开放，完成后再关闭）
```

## 文档索引

- [smart-home-architecture.md](./smart-home-architecture.md)
- [industrial-architecture.md](./industrial-architecture.md)
- [provisioning-profiles.md](./provisioning-profiles.md)
