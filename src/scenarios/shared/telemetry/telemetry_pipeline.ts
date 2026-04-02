/**
 * 遥测数据管道
 * 接收设备上报的遥测数据，存储并转发给下游系统
 * 
 * 所有消息来源经过 MQTT mTLS 认证，设备身份由
 * OBIS 配置阶段颁发的证书保证（Section 6.4）
 */

export interface TelemetryMessage {
  deviceId: string;
  timestamp: number;
  payload: Record<string, unknown>;
  // MQTT topic 中提取，已通过 mTLS 验证
  certThumbprint?: string;
}

export interface TelemetryHandler {
  (msg: TelemetryMessage): Promise<void>;
}

export class TelemetryPipeline {
  private handlers: TelemetryHandler[] = [];

  /**
   * 注册遥测处理器
   * 支持链式处理：存储 → 告警检测 → 转发
   */
  use(handler: TelemetryHandler): this {
    this.handlers.push(handler);
    return this;
  }

  async process(msg: TelemetryMessage): Promise<void> {
    for (const handler of this.handlers) {
      await handler(msg);
    }
  }
}

/**
 * 标准处理器：时序数据库存储（TimescaleDB / InfluxDB）
 */
export const timescaleStorageHandler: TelemetryHandler = async (msg) => {
  // TODO: 写入 TimescaleDB hypertable
  // INSERT INTO device_telemetry (device_id, time, payload) VALUES (...)
  console.log(`[telemetry:store] ${msg.deviceId} @ ${new Date(msg.timestamp).toISOString()}`);
};

/**
 * 标准处理器：设备 Shadow 同步
 */
export const deviceShadowHandler: TelemetryHandler = async (msg) => {
  // TODO: 更新设备 Shadow（期望状态 vs 实际状态）
  console.log(`[telemetry:shadow] ${msg.deviceId} shadow updated`);
};
