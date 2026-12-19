import { APP_CONFIG } from '../config/env';
import { fetchPackText } from './catalogRepository';
import { firestoreManifestSource } from './packs/manifest';
import { syncPack } from './packs/packCache';
import { defaultPackStore } from './packs/packStore';

export interface Club {
  id: string;
  name: string;
  tagline?: string;
  description: string;
  links: { label: string; url: string }[];
  contactEmail?: string;
  order: number;
  sample: boolean;
}
export type PostKind = 'article' | 'podcast' | 'event';
export interface Post {
  id: string;
  kind: PostKind;
  clubId: string;
  title: string;
  excerpt: string;
  body?: string;
  showNotes?: string;
  audioUrl?: string;
  durationMin?: number;
  eventAt?: string;
  venue?: string;
  linkUrl?: string;
  topics: string[];
  linkedTitleIds: string[];
  sample: boolean;
}
export interface Hub {
  clubs: Club[];
  posts: Post[];
}
export interface HubDeps {
  /** JSON text of the published `hub` pack; rejects when it is not published. */
  loadPack?: (name: string) => Promise<string>;
}

const EMPTY: Hub = { clubs: [], posts: [] };
let cache: Promise<Hub> | null = null;

export function resetHubForTests(): void {
  cache = null;
}

async function defaultLoadPack(name: string): Promise<string> {
  if (APP_CONFIG.DATA_PROVIDER !== 'api') throw new Error('packs are only read with the api provider');
  return (await syncPack(name, { manifest: firestoreManifestSource, store: defaultPackStore(), fetchText: fetchPackText })).text;
}

const str = (v: unknown): string | undefined => (typeof v === 'string' && v ? v : undefined);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []);

/** Only https links are kept: the pack is trusted, but a bad row must never become a tappable javascript: or http: link. */
const https = (v: unknown): string | undefined => (typeof v === 'string' && /^https:\/\/\S+$/i.test(v) ? v : undefined);

export function parseHub(text: string): Hub {
  const pack = JSON.parse(text) as { schema: number; rows?: Record<string, unknown>[] };
  if (pack.schema !== 1 || !Array.isArray(pack.rows)) throw new Error('unsupported hub pack');
  const clubs: Club[] = [];
  const posts: Post[] = [];
  for (const r of pack.rows) {
    const id = str(r.id);
    if (!id) continue;
    if (r.kind === 'club') {
      clubs.push({
        id,
        name: str(r.name) ?? id,
        tagline: str(r.tagline),
        description: str(r.description) ?? '',
        links: (Array.isArray(r.links) ? (r.links as Record<string, unknown>[]) : [])
          .map((l) => ({ label: str(l.label) ?? '', url: https(l.url) ?? '' }))
          .filter((l) => l.label && l.url),
        contactEmail: str(r.contactEmail),
        order: typeof r.order === 'number' ? r.order : 999,
        sample: r.sample === true
      });
    } else if (r.kind === 'article' || r.kind === 'podcast' || r.kind === 'event') {
      posts.push({
        id,
        kind: r.kind,
        clubId: str(r.clubId) ?? '',
        title: str(r.title) ?? id,
        excerpt: str(r.excerpt) ?? '',
        body: str(r.body),
        showNotes: str(r.showNotes),
        audioUrl: https(r.audioUrl),
        durationMin: typeof r.durationMin === 'number' ? r.durationMin : undefined,
        eventAt: str(r.eventAt),
        venue: str(r.venue),
        linkUrl: https(r.linkUrl),
        topics: strs(r.topics),
        linkedTitleIds: strs(r.linkedTitleIds),
        sample: r.sample === true
      });
    }
  }
  clubs.sort((a, b) => a.order - b.order || a.name.localeCompare(b.name));
  return { clubs, posts };
}

/** The whole hub from one pack (parsed once per app run). A missing pack gives an empty hub, never an error. */
export function loadHub(deps: HubDeps = {}): Promise<Hub> {
  if (!cache) {
    const p = (deps.loadPack ?? defaultLoadPack)('hub').then(parseHub).catch(() => EMPTY);
    cache = p;
  }
  return cache;
}

export const postsOf = (hub: Hub, kind: PostKind, clubId?: string): Post[] =>
  hub.posts.filter((p) => p.kind === kind && (!clubId || p.clubId === clubId));

/** Upcoming events first (soonest first), then past ones (latest first). */
export function sortEvents(events: Post[], now: Date = new Date()): { upcoming: Post[]; past: Post[] } {
  const t = (p: Post) => (p.eventAt ? Date.parse(p.eventAt) : NaN);
  const dated = events.filter((e) => !Number.isNaN(t(e)));
  return {
    upcoming: dated.filter((e) => t(e) >= now.getTime()).sort((a, b) => t(a) - t(b)),
    past: dated.filter((e) => t(e) < now.getTime()).sort((a, b) => t(b) - t(a))
  };
}

/** "Listen on Spotify" style label from the host of an external link. */
export function listenLabel(url: string): string {
  const host = (/^https:\/\/([^/]+)/i.exec(url)?.[1] ?? '').toLowerCase().replace(/^www\./, '');
  const names: [RegExp, string][] = [
    [/spotify\.com$/, 'Spotify'], [/youtube\.com$|youtu\.be$/, 'YouTube'], [/soundcloud\.com$/, 'SoundCloud'], [/apple\.com$/, 'Apple Podcasts']
  ];
  const hit = names.find(([re]) => re.test(host));
  return `Listen on ${hit ? hit[1] : host || 'the web'}`;
}
