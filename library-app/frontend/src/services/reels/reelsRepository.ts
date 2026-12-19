import { APP_CONFIG } from '../../config/env';
import { apiGet } from '../api.helpers';
import { fetchPackText } from '../catalogRepository';
import { firestoreManifestSource } from '../packs/manifest';
import { syncPack } from '../packs/packCache';
import { defaultPackStore } from '../packs/packStore';
import { DEFAULT_LIMITS, ReelCardData, ReelLimits } from './types';

export interface ReelDeps {
  loadPack?: (name: string) => Promise<string>;
}

const TYPES = ['hook', 'fact', 'concept', 'quiz', 'stat', 'analogy', 'myth', 'where', 'roadmap', 'club'];

async function defaultLoadPack(name: string): Promise<string> {
  if (APP_CONFIG.DATA_PROVIDER !== 'api') throw new Error('packs are only read with the api provider');
  return (await syncPack(name, { manifest: firestoreManifestSource, store: defaultPackStore(), fetchText: fetchPackText })).text;
}

/** Parses the published `reels` pack; rows that do not look like a card are dropped. Rejects when the pack cannot be read. */
export async function loadReels(deps: ReelDeps = {}): Promise<ReelCardData[]> {
  const text = await (deps.loadPack ?? defaultLoadPack)('reels');
  const pack = JSON.parse(text) as { schema: number; rows?: Record<string, unknown>[] };
  if (pack.schema !== 1 || !Array.isArray(pack.rows)) throw new Error('unsupported reels pack');
  return pack.rows
    .filter((r) => typeof r.id === 'string' && typeof r.headline === 'string' && TYPES.includes(r.type as string))
    .map((r) => ({ ...r, topics: Array.isArray(r.topics) ? (r.topics as string[]) : [] }) as unknown as ReelCardData);
}

let limitsCache: ReelLimits | null = null;
/** config/app limits (one read per app run); defaults when the doc or a field is missing. */
export async function loadLimits(): Promise<ReelLimits> {
  if (limitsCache) return limitsCache;
  try {
    const d = (await apiGet('/v1/config/app')) as { reelSessionSize?: number; reelSessionsPerDay?: number; quietHours?: { start?: string; end?: string } };
    limitsCache = {
      sessionSize: d.reelSessionSize ?? DEFAULT_LIMITS.sessionSize,
      sessionsPerDay: d.reelSessionsPerDay ?? DEFAULT_LIMITS.sessionsPerDay,
      quiet: { start: d.quietHours?.start ?? DEFAULT_LIMITS.quiet.start, end: d.quietHours?.end ?? DEFAULT_LIMITS.quiet.end }
    };
  } catch {
    return DEFAULT_LIMITS; // not cached: a later open may succeed
  }
  return limitsCache;
}
export function resetReelsCacheForTests(): void {
  limitsCache = null;
}
