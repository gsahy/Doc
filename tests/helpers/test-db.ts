import { PrismaClient } from "@prisma/client";

let _db: PrismaClient | null = null;

export async function setupTestDb(): Promise<void> {
  _db = new PrismaClient();
}

export async function teardownTestDb(): Promise<void> {
  await _db?.$disconnect();
  _db = null;
}

export function getTestDb(): PrismaClient {
  if (!_db) throw new Error("Test DB not initialized — call setupTestDb() first");
  return _db;
}

/** @deprecated use setupTestDb / getTestDb */
export async function createTestDb(): Promise<PrismaClient> {
  await setupTestDb();
  return getTestDb();
}

export async function cleanTestDb(_db: PrismaClient): Promise<void> {}
