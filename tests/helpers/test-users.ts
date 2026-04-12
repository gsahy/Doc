export interface TestUser { id: string; tenantId: string; email: string; role: string; token: string; }

export async function createTestUsers(): Promise<{ admin: TestUser; manager: TestUser; member: TestUser }> {
  const make = (role: string): TestUser => ({
    id: `test-user-${role}`, tenantId: "test-tenant", email: `${role}@test.local`, role, token: `test-token-${role}`,
  });
  return { admin: make("admin"), manager: make("manager"), member: make("member") };
}

export function makeTestToken(_opts: { userId: string; tenantId: string; role?: string }): string { return "test-token"; }
