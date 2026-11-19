import { existsSync } from 'node:fs';
import { config as loadEnv } from 'dotenv';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

function findRepoRoot(start: string) {
  let current = start;
  for (let depth = 0; depth < 6; depth += 1) {
    if (existsSync(resolve(current, 'pnpm-workspace.yaml'))) return current;
    const parent = dirname(current);
    if (parent === current) break;
    current = parent;
  }
  return start;
}

export const repoRoot = findRepoRoot(dirname(fileURLToPath(import.meta.url)));

loadEnv({ path: resolve(repoRoot, '.env') });

export function uploadRoot(): string {
  const configured = process.env.UPLOAD_DIR ?? '';
  if (!configured || configured.startsWith('/app') || configured.startsWith('\\app')) {
    return resolve(repoRoot, 'storage/uploads');
  }
  return configured;
}

export const apiPort = Number(process.env.API_PORT ?? process.env.PORT ?? 3100);
export const ragServiceUrl = process.env.RAG_SERVICE_URL ?? 'http://127.0.0.1:8010';
export const internalToken = process.env.INTERNAL_TOKEN ?? '';
export const jwtSecret = process.env.JWT_SECRET ?? 'dev-only-secret';
