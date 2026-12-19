import { APP_CONFIG } from '../config/env';
import { fetchPackText } from './catalogRepository';
import { firestoreManifestSource } from './packs/manifest';
import { syncPack } from './packs/packCache';
import { defaultPackStore } from './packs/packStore';

/** How much we know about a title: catalog row only, plus a summary, or plus a summary and a chapter list. */
export type Coverage = 'catalog' | 'summary' | 'full';

export interface TitleContent {
  summary?: string;
  hook?: string;
  bestFor?: string;
  difficulty?: string;
  keyTopics?: string[];
  chapters: string[];
  coverage: Coverage;
}

export interface ContentDeps {
  /** Returns the JSON text of a published pack, or rejects when it is not published or cannot be read. */
  loadPack?: (name: string) => Promise<string>;
}

interface Row { titleId?: string; slug?: string; [k: string]: unknown }
const cache = new Map<string, Promise<Row[]>>();

export function resetContentForTests(): void {
  cache.clear();
}

async function defaultLoadPack(name: string): Promise<string> {
  if (APP_CONFIG.DATA_PROVIDER !== 'api') throw new Error('packs are only read with the api provider');
  return (await syncPack(name, { manifest: firestoreManifestSource, store: defaultPackStore(), fetchText: fetchPackText })).text;
}

/** Parses a pack once per app run. A failure is not cached, so a later open can try again. */
function rowsOf(name: string, deps: ContentDeps): Promise<Row[]> {
  let p = cache.get(name);
  if (!p) {
    p = (deps.loadPack ?? defaultLoadPack)(name).then((text) => {
      const pack = JSON.parse(text) as { schema: number; rows?: Row[] };
      if (pack.schema !== 1 || !Array.isArray(pack.rows)) throw new Error(`unsupported ${name} pack`);
      return pack.rows;
    });
    p.catch(() => cache.delete(name));
    cache.set(name, p);
  }
  return p;
}

/**
 * Summary, topics and chapters of a title from the published `content` pack and (only when the title has a summary)
 * the lazily loaded `chapters` pack. Never throws: whatever is missing lowers `coverage`.
 */
export async function getTitleContent(titleId: string, deps: ContentDeps = {}): Promise<TitleContent> {
  let row: Row | undefined;
  try {
    row = (await rowsOf('content', deps)).find((r) => r.titleId === titleId);
  } catch {
    row = undefined;
  }
  if (!row) return { chapters: [], coverage: 'catalog' };
  let chapters: string[] = [];
  try {
    const c = (await rowsOf('chapters', deps)).find((r) => r.titleId === titleId);
    if (c && Array.isArray(c.chapters)) chapters = (c.chapters as unknown[]).filter((x): x is string => typeof x === 'string');
  } catch {
    chapters = [];
  }
  const str = (k: string) => (typeof row![k] === 'string' && row![k] ? (row![k] as string) : undefined);
  return {
    summary: str('summary'),
    hook: str('hook'),
    bestFor: str('bestFor'),
    difficulty: str('difficulty'),
    keyTopics: Array.isArray(row.keyTopics) ? (row.keyTopics as unknown[]).filter((x): x is string => typeof x === 'string') : undefined,
    chapters,
    coverage: chapters.length > 0 ? 'full' : 'summary'
  };
}

/** slug -> display name from the `topics` pack; empty when it is not available (the screen shows the slug text instead). */
export async function getTopicNames(deps: ContentDeps = {}): Promise<Record<string, string>> {
  try {
    const rows = await rowsOf('topics', deps);
    return Object.fromEntries(rows.filter((r) => r.slug && typeof r.name === 'string').map((r) => [r.slug as string, r.name as string]));
  } catch {
    return {};
  }
}

/** Rows of the `topics` pack (slug, name, aliases, parent, freeResources); empty when the pack is not available. */
export async function getTopicRows(deps: ContentDeps = {}): Promise<Record<string, unknown>[]> {
  try {
    return (await rowsOf('topics', deps)) as Record<string, unknown>[];
  } catch {
    return [];
  }
}
