export class AntiReplayChecker {
  constructor(_redis?: unknown) {}
  async check(_nonce: string): Promise<boolean> { return false; }
  async markProcessed(_nonce: string): Promise<void> {}
  async record(_nonce: string): Promise<void> {}
}
export async function checkReplay(_nonce: string): Promise<void> {}
export async function recordNonce(_nonce: string): Promise<void> {}
