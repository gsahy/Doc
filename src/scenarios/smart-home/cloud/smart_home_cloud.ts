/**
 * 智能家居云端服务
 * 对接 OBIS Trust Artifact 交接后的设备管理层
 *
 * 功能：
 * - MQTT 设备消息路由 & 持久化
 * - 规则引擎（自动化场景联动）
 * - OTA 更新推送
 * - 设备影子（Device Shadow）同步
 * - 用户 APP API
 */

import Fastify from "fastify";
import type { FastifyInstance } from "fastify";

// ── 设备影子（Device Shadow）─────────────────────
/**
 * 设备影子模型
 * 云端保存设备期望状态 + 实际上报状态
 * 设备上线时自动同步 delta
 */
interface DeviceShadow {
  deviceId: string;
  reported: Record<string, unknown>;   // 设备上报的实际状态
  desired: Record<string, unknown>;    // 云端期望状态
  delta?: Record<string, unknown>;     // 待同步的差异
  version: number;
  updatedAt: string;
}

// ── 规则引擎 ──────────────────────────────────────
/**
 * 自动化规则（智能家居核心功能）
 *
 * 例：
 * - "当功率 > 3000W 时，发送告警 + 关断继电器"
 * - "当温度 < 18°C 且时间在 07:00-22:00 时，启动暖气"
 * - "当门锁打开时，打开走廊灯"
 */
interface AutomationRule {
  id: string;
  name: string;
  trigger: {
    deviceId: string;
    metric: string;
    operator: ">" | "<" | "==" | ">=" | "<=";
    value: number | boolean | string;
  };
  action: {
    type: "command" | "notification" | "scene";
    targetDeviceId?: string;
    command?: string;
    params?: Record<string, unknown>;
    notificationTemplate?: string;
  };
  enabled: boolean;
}

export class SmartHomeCloudService {
  private shadows = new Map<string, DeviceShadow>();
  private rules: AutomationRule[] = [];

  // ── 遥测处理 ──────────────────────────────────

  async processTelemetry(deviceId: string, telemetry: Record<string, unknown>): Promise<void> {
    // 1. 更新设备影子 reported 状态
    await this.updateShadowReported(deviceId, telemetry);

    // 2. 执行规则引擎检查
    await this.evaluateRules(deviceId, telemetry);

    // 3. 异常检测
    await this.detectAnomalies(deviceId, telemetry);
  }

  private async updateShadowReported(deviceId: string, state: Record<string, unknown>): Promise<void> {
    const shadow = this.shadows.get(deviceId) ?? {
      deviceId,
      reported: {},
      desired: {},
      version: 0,
      updatedAt: "",
    };

    shadow.reported = { ...shadow.reported, ...state };
    shadow.version++;
    shadow.updatedAt = new Date().toISOString();

    // 计算 delta（desired 中有但 reported 中不匹配的字段）
    shadow.delta = Object.fromEntries(
      Object.entries(shadow.desired).filter(
        ([k, v]) => JSON.stringify(shadow.reported[k]) !== JSON.stringify(v)
      )
    );

    this.shadows.set(deviceId, shadow);
  }

  // ── 规则引擎 ──────────────────────────────────

  private async evaluateRules(deviceId: string, telemetry: Record<string, unknown>): Promise<void> {
    const applicableRules = this.rules.filter(
      (r) => r.enabled && r.trigger.deviceId === deviceId
    );

    for (const rule of applicableRules) {
      const value = telemetry[rule.trigger.metric];
      if (value === undefined) continue;

      const triggered = this.evaluateCondition(value, rule.trigger.operator, rule.trigger.value);
      if (triggered) {
        await this.executeAction(rule);
      }
    }
  }

  private evaluateCondition(
    actual: unknown,
    op: AutomationRule["trigger"]["operator"],
    expected: unknown
  ): boolean {
    switch (op) {
      case ">":  return (actual as number) > (expected as number);
      case "<":  return (actual as number) < (expected as number);
      case ">=": return (actual as number) >= (expected as number);
      case "<=": return (actual as number) <= (expected as number);
      case "==": return actual === expected;
      default:   return false;
    }
  }

  private async executeAction(rule: AutomationRule): Promise<void> {
    console.log(`[Rules Engine] Triggering rule: ${rule.name}`);

    switch (rule.action.type) {
      case "command":
        // 下发命令给目标设备（通过 MQTT）
        await this.sendCommand(
          rule.action.targetDeviceId!,
          rule.action.command!,
          rule.action.params ?? {}
        );
        break;
      case "notification":
        // 推送用户通知（APP push / 短信）
        await this.sendNotification(rule.id, rule.action.notificationTemplate!, rule);
        break;
      case "scene":
        // 场景联动（批量命令）
        break;
    }
  }

  // ── 过载保护（智能插座安全功能）──────────────

  private async detectAnomalies(deviceId: string, telemetry: Record<string, unknown>): Promise<void> {
    // 过载检测：功率超过 3500W 自动切断
    if (telemetry.power_w && (telemetry.power_w as number) > 3500) {
      console.warn(`[Safety] Device ${deviceId} power overload: ${telemetry.power_w}W`);
      await this.sendCommand(deviceId, "set_relay", { state: false });
      await this.sendNotification(
        deviceId,
        "⚠️ 过载保护：{deviceId} 功率超过 3500W，已自动关断",
        { deviceId, power_w: telemetry.power_w }
      );
    }

    // 高温告警：插座内部温度超过 70°C
    if (telemetry.temperature_c && (telemetry.temperature_c as number) > 70) {
      console.warn(`[Safety] Device ${deviceId} high temperature: ${telemetry.temperature_c}°C`);
    }
  }

  // ── OTA 推送 ──────────────────────────────────

  async pushOtaUpdate(
    deviceId: string,
    newVersion: string,
    firmwareUrl: string,
    sha256: string
  ): Promise<void> {
    /**
     * OTA 推送流程：
     * 1. 固件包已用 OTA 密钥（OBIS 注入的共享产品密钥）签名
     * 2. 设备收到后验证签名，防止非授权固件
     * 3. 应用成功后设备上报新版本号
     */
    const otaPayload = {
      version: newVersion,
      url: firmwareUrl,
      sha256,
      size_bytes: 0,           // 实际需要填充
      mandatory: false,
      deadline_hours: 72,      // 72 小时内完成更新
    };

    console.log(`[OTA] Pushing v${newVersion} to device ${deviceId}`);
    // 通过 MQTT publish 到 smarthome/{deviceId}/ota topic
  }

  // ── 辅助方法 ──────────────────────────────────

  getShadow(deviceId: string): DeviceShadow | undefined {
    return this.shadows.get(deviceId);
  }

  addRule(rule: AutomationRule): void {
    this.rules.push(rule);
  }

  private async sendCommand(deviceId: string, command: string, params: Record<string, unknown>): Promise<void> {
    console.log(`[Command] ${deviceId} ← ${command} ${JSON.stringify(params)}`);
    // TODO: MQTT publish to smarthome/{deviceId}/commands
  }

  private async sendNotification(id: string, template: string, data: unknown): Promise<void> {
    const message = template.replace(/\{(\w+)\}/g, (_, k) => String((data as any)[k] ?? k));
    console.log(`[Notification] ${message}`);
    // TODO: Push notification via FCM / APNs
  }
}

// ── 预设规则：智能家居常见场景 ──────────────────

export const DEFAULT_SMART_HOME_RULES: AutomationRule[] = [
  {
    id: "overload-protection",
    name: "过载保护",
    trigger: { deviceId: "*", metric: "power_w", operator: ">", value: 3500 },
    action: { type: "command", command: "set_relay", params: { state: false } },
    enabled: true,
  },
  {
    id: "high-temp-alert",
    name: "高温告警",
    trigger: { deviceId: "*", metric: "temperature_c", operator: ">", value: 70 },
    action: { type: "notification", notificationTemplate: "⚠️ {deviceId} 温度过高：{temperature_c}°C" },
    enabled: true,
  },
  {
    id: "low-temp-heat",
    name: "低温自动供暖",
    trigger: { deviceId: "*", metric: "current_temp_c", operator: "<", value: 18 },
    action: { type: "command", command: "set_temperature", params: { temperature_c: 22 } },
    enabled: true,
  },
];
