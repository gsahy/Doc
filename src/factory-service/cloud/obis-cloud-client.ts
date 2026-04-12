export class ObisCloudClient {
  constructor(_opts: string | { cloudUrl: string; apiKey: string }) {}
  async activateFactory(_factoryId: string, _cert: string): Promise<void> {}
  async reportProvisioningRecord(_record: unknown): Promise<void> {}
  async submitDeviceRecord(_record: unknown): Promise<void> {}
}
