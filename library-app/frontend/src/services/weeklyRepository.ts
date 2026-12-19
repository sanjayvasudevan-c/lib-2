import { APP_CONFIG } from '../config/env';
import { fetchPackText } from './catalogRepository';
import { firestoreManifestSource, Manifest } from './packs/manifest';
import { syncPack } from './packs/packCache';
import { defaultPackStore } from './packs/packStore';

export interface WeeklyItem {
  kind: 'news' | 'repo';
  title: string;
  url: string;
  source: string;
  note: string;
  topics: string[];
  linkedTitleIds: string[];
  repoStars?: number;
  repoLanguage?: string;
  repoLicense?: string;
}
export interface WeeklyIssue {
  week: string;
  title: string;
  intro: string;
  items: WeeklyItem[];
  sample: boolean;
}
export interface WeeklyDeps {
  loadPack?: (name: string) => Promise<string>;
  /** Weeks that have a published issue pack. */
  listWeeks?: () => Promise<string[]>;
}

let manifestMemo: Promise<Manifest | null> | null = null;
const issues = new Map<string, Promise<WeeklyIssue | null>>();
export function resetWeeklyForTests(): void {
  manifestMemo = null;
  issues.clear();
}

/** One manifest read per screen visit, shared by the archive list and every issue download. */
const memoManifest = {
  get(): Promise<Manifest | null> {
    if (!manifestMemo) {
      manifestMemo = firestoreManifestSource.get();
      manifestMemo.catch(() => (manifestMemo = null));
    }
    return manifestMemo;
  }
};

async function defaultLoadPack(name: string): Promise<string> {
  if (APP_CONFIG.DATA_PROVIDER !== 'api') throw new Error('packs are only read with the api provider');
  return (await syncPack(name, { manifest: memoManifest, store: defaultPackStore(), fetchText: fetchPackText })).text;
}

async function defaultListWeeks(): Promise<string[]> {
  if (APP_CONFIG.DATA_PROVIDER !== 'api') return [];
  const m = await memoManifest.get();
  return Object.keys(m?.packs ?? {}).filter((n) => n.startsWith('weekly-')).map((n) => n.slice(7));
}

/** Newest first. A failure or an empty manifest gives an empty list. */
export async function listWeeks(deps: WeeklyDeps = {}): Promise<string[]> {
  try {
    return [...new Set(await (deps.listWeeks ?? defaultListWeeks)())].sort().reverse();
  } catch {
    return [];
  }
}

const str = (v: unknown): string | undefined => (typeof v === 'string' && v ? v : undefined);
const https = (v: unknown): string | undefined => (typeof v === 'string' && /^https:\/\/\S+$/i.test(v) ? v : undefined);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []);

export function parseIssue(text: string): WeeklyIssue | null {
  const pack = JSON.parse(text) as { schema: number; rows?: Record<string, any>[] };
  if (pack.schema !== 1 || !Array.isArray(pack.rows) || pack.rows.length === 0) return null;
  const r = pack.rows[0];
  const week = str(r.week);
  if (!week) return null;
  const items: WeeklyItem[] = (Array.isArray(r.items) ? r.items : [])
    .map((i: Record<string, any>) => ({
      kind: i.kind === 'repo' ? ('repo' as const) : ('news' as const),
      title: str(i.title) ?? '',
      url: https(i.url) ?? '',
      source: str(i.source) ?? '',
      note: str(i.note) ?? '',
      topics: strs(i.topics),
      linkedTitleIds: strs(i.linkedTitleIds),
      repoStars: typeof i.repoStars === 'number' ? i.repoStars : undefined,
      repoLanguage: str(i.repoLanguage),
      repoLicense: str(i.repoLicense)
    }))
    .filter((i: WeeklyItem) => i.title && i.url);
  return { week, title: str(r.title) ?? `Tech Weekly ${week}`, intro: str(r.intro) ?? '', items, sample: r.sample === true };
}

/** One issue by week, or null when it is not published or cannot be read. */
export function loadIssue(week: string, deps: WeeklyDeps = {}): Promise<WeeklyIssue | null> {
  let p = issues.get(week);
  if (!p) {
    p = (deps.loadPack ?? defaultLoadPack)(`weekly-${week}`).then(parseIssue).catch(() => null);
    issues.set(week, p);
  }
  return p;
}
