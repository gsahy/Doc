/**
 * 智能家居网关
 * 本地设备（BLE/Zigbee/Z-Wave）↔ 云端 MQTT Broker 的桥接层
 *
 * 网关本身也是一台经 OBIS 配置的设备，持有：
 * - X.509 网关证书（云端认证）
 * - 本地局域网加密密钥（配置阶段注入）
 */

import { ObisDeviceClient, type MqttConfig } from "../../../scenarios/shared/mqtt/device_mqtt_client";
import { TelemetryPipeline, timescaleStorageHandler, deviceShadowHandler } from "../../../scenarios/shared/telemetry/telemetry_pipeline";

interface LocalDevice {
  id: string;
  protocol: "ble" | "zigbee" | "zwave";
  lastSeen: Date;
  rssi?: number;
}

export class SmartHomeGateway {
  private mqttClient: ObisDeviceClient;
  private localDevices = new Map<string, LocalDevice>();
  private telemetry = new TelemetryPipeline();

  constructor(
    gatewayId: string,
    mqttConfig: MqttConfig,
  ) {
    this.mqttClient = new ObisDeviceClient(gatewayId, mqttConfig);

    // 遥测管道：存储 → Shadow 同步
    this.telemetry
      .use(timescaleStorageHandler)
      .use(deviceShadowHandler);

    this._setupCommandHandlers();
  }

  async start() {
    console.log("[gateway] Starting Smart Home Gateway...");

    // 并行启动：MQTT 连接 + 本地协议扫描
    await Promise.all([
      this.mqttClient.connect(),
      this._startLocalDeviceDiscovery(),
    ]);
  }

  private _setupCommandHandlers() {
    // 处理云端下发的命令（通过 MQTT，设备证书已验证来源合法性）
    this.mqttClient.on_command(async (cmd: Record<string, unknown>) => {
      console.log(`[gateway] Received command: ${cmd.type}`);
      switch (cmd.type) {
        case "set_device_state":
          await this._forwardCommandToLocalDevice(
            cmd.targetDeviceId as string,
            cmd.state as Record<string, unknown>
          );
          break;
        case "scan_local_devices":
          await this._reportLocalDeviceList();
          break;
        case "trigger_ota":
          // OTA 命令：网关下载固件包，验证 OTA 密钥签名，再分发给本地设备
          await this._handleOtaCommand(cmd);
          break;
      }
    });
  }

  private async _startLocalDeviceDiscovery() {
    // TODO: 实现 BLE/Zigbee 扫描
    // 本地通信使用配置阶段注入的本地加密密钥
    setInterval(async () => {
      const mockDevice: LocalDevice = {
        id: "local-sensor-001",
        protocol: "zigbee",
        lastSeen: new Date(),
        rssi: -65,
      };
      this.localDevices.set(mockDevice.id, mockDevice);

      // 将本地设备遥测数据转发到云端
      await this.mqttClient.publish_telemetry({
        source: mockDevice.id,
        protocol: mockDevice.protocol,
        rssi: mockDevice.rssi,
        temperature: 22.5 + Math.random() * 2,
        humidity: 55 + Math.random() * 5,
      });
    }, 10_000);
  }

  private async _forwardCommandToLocalDevice(deviceId: string, state: Record<string, unknown>) {
    const device = this.localDevices.get(deviceId);
    if (!device) {
      console.warn(`[gateway] Local device not found: ${deviceId}`);
      return;
    }
    // TODO: 通过对应本地协议（BLE/Zigbee）发送命令
    console.log(`[gateway] → Local ${device.protocol} command to ${deviceId}:`, state);
  }

  private async _reportLocalDeviceList() {
    const devices = Array.from(this.localDevices.values());
    await this.mqttClient.publish_telemetry({ localDevices: devices });
  }

  private async _handleOtaCommand(cmd: Record<string, unknown>) {
    // OTA 分发：网关作为本地 OTA 代理
    // 固件验证使用配置阶段注入的 OTA 密钥（Section 6.5）
    console.log(`[gateway] OTA update requested for: ${cmd.targetDeviceId}`);
    // TODO: 下载、验证、分发
  }
}
