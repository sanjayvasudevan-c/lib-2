import { apiFetch } from '../../services/apiClient';

/** Steps the API can load; the register, accounts and summaries come from `backend/scripts/seed_local.py`. */
export const SAMPLE_STEPS = ['content', 'packs', 'loans'] as const;
export type JobName = 'morning' | 'nightly' | 'publish-due';

export interface Probe {
  ok: boolean;
  detail: unknown;
}
export interface DevHealth {
  appEnv: string;
  database: Probe;
  packs: Probe;
}

const LONG = 600000; // publishing all packs can take minutes

export const consoleApi = {
  devHealth: () => apiFetch<DevHealth>('/v1/dev/health'),
  loadStep: (name: string) => apiFetch<{ step: string; result: Record<string, unknown> }>(`/v1/dev/samples/step/${name}`, { method: 'POST', timeoutMs: LONG }),
  clearSamples: () => apiFetch<Record<string, number>>('/v1/dev/samples/clear', { method: 'POST', timeoutMs: LONG }),
  runJob: (name: JobName) => apiFetch<Record<string, unknown>>(`/v1/dev/jobs/${name}`, { method: 'POST', timeoutMs: LONG })
};
