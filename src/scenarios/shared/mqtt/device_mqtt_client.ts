export interface MqttConfig { brokerUrl: string; clientId: string; certPem?: string; keyPem?: string; }
export class ObisDeviceClient {
  constructor(_config: MqttConfig, _opts?: unknown) {}
  connect() {}
  publish(_topic: string, _payload: unknown) {}
  publish_telemetry(_topic: string, _payload: unknown) {}
  subscribe(_topic: string, _handler: (payload: unknown) => void) {}
  on_command(_handler: (cmd: unknown) => void) {}
}
