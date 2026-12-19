import { APP_CONFIG } from '../config/env';
import { Book } from '../types';
import { copyIdFromAccNo } from '../utils/bookId';
import { searchItems } from './catalogSearch';
import { firestoreManifestSource } from './packs/manifest';
import { syncPack } from './packs/packCache';
import { fetchApiPackText, isApiPackUrl } from './packs/apiPackSource';
import { defaultPackStore, PackStore } from './packs/packStore';

export interface CatalogTitle {
  id: string;
  title: string;
  authors: string[];
  year?: number;
  departments: string[];
  callNo?: string;
  copies: number;
  issuable: number;
  hasContent: boolean;
  acc0: number;
  section: string;
  /** Vocabulary topic slugs (empty when the pack predates the topics column). */
  topics: string[];
}

export interface CatalogIndex {
  /** Number of titles. */
  total: number;
  /** Number of physical copies across all titles. */
  copyTotal: number;
  departments: string[];
  titles: CatalogTitle[];
  getTitle(id: string): CatalogTitle | undefined;
  search(q: string, opts?: { limit?: number; dept?: string }): CatalogTitle[];
  /** Availability document key for a title (slug of its first department). */
  availDeptOf(t: CatalogTitle): string;
}

interface RawPack {
  schema: number;
  depts: string[];
  sections: string[];
  topics?: string[];
  cols: string[];
  rows: unknown[][];
}

export function deptSlug(name: string): string {
  return name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

export function decodeCatalogPack(text: string): CatalogIndex {
  const pack = JSON.parse(text) as RawPack;
  if (pack.schema !== 1) throw new Error(`unsupported catalog pack schema ${pack.schema}`);
  const col = (n: string) => pack.cols.indexOf(n);
  const [cId, cTitle, cAuth, cYear, cDepts, cCall, cCopies, cIss, cHas, cAcc, cSec] = [
    'id', 'title', 'authors', 'year', 'depts', 'callNo', 'copies', 'issuable', 'hasContent', 'acc0', 'sec'
  ].map(col);
  const cTopics = col('topics'); // -1 for packs published before V4
  const slugs = pack.topics ?? [];
  const titles: CatalogTitle[] = pack.rows.map((r) => ({
    id: r[cId] as string,
    title: r[cTitle] as string,
    authors: String(r[cAuth] || '').split(';').map((a) => a.trim()).filter(Boolean),
    year: (r[cYear] as number | null) ?? undefined,
    departments: (r[cDepts] as number[]).map((i) => pack.depts[i]),
    callNo: (r[cCall] as string | null) ?? undefined,
    copies: r[cCopies] as number,
    issuable: r[cIss] as number,
    hasContent: r[cHas] === 1,
    acc0: r[cAcc] as number,
    section: (r[cSec] as number) >= 0 ? pack.sections[r[cSec] as number] : 'SH-REF-1',
    topics: cTopics >= 0 && Array.isArray(r[cTopics]) ? (r[cTopics] as number[]).map((i) => slugs[i]).filter(Boolean) : []
  }));
  return indexOf(titles, pack.depts);
}

export function indexOf(titles: CatalogTitle[], departments: string[]): CatalogIndex {
  const byId = new Map(titles.map((t) => [t.id, t]));
  return {
    total: titles.length,
    copyTotal: titles.reduce((n, t) => n + t.copies, 0),
    departments,
    titles,
    getTitle: (id) => byId.get(id),
    search: (q, opts) => searchItems(titles, q, Math.min(opts?.limit ?? 50, 200), opts?.dept),
    availDeptOf: (t) => deptSlug(t.departments[0] ?? '')
  };
}

/** Local/mock provider: one title per distinct (title, author) of the demo books. */
export function mockTitleId(b: Pick<Book, 'title' | 'author'>): string {
  return `M-${deptSlug(`${b.title} ${b.author}`)}`;
}

export function catalogFromBooks(books: Book[]): CatalogIndex {
  const map = new Map<string, CatalogTitle>();
  for (const b of books) {
    const key = mockTitleId(b);
    const existing = map.get(key);
    if (existing) {
      existing.copies++;
      existing.issuable++;
      continue;
    }
    map.set(key, {
      id: key,
      title: b.title,
      authors: [b.author],
      departments: [b.category],
      copies: 1,
      issuable: 1,
      hasContent: false,
      acc0: b.accNo ?? 0,
      section: b.shelfId,
      topics: []
    });
  }
  return indexOf([...map.values()], [...new Set(books.map((b) => b.category))].sort());
}

/** Book-shaped rows (one per title) for components that still take Book[] (the librarian modal). */
export function catalogToBooks(c: CatalogIndex): Book[] {
  return c.titles.map(
    (t) =>
      ({
        id: t.acc0 ? copyIdFromAccNo(t.acc0) : t.id,
        accNo: t.acc0 || undefined,
        titleId: t.id,
        title: t.title,
        author: t.authors.join('; '),
        category: t.departments[0] ?? '',
        shelfId: t.section,
        row: 1,
        status: t.issuable > 0 ? 'on_shelf' : 'borrowed'
      }) as Book
  );
}

export async function fetchPackText(url: string): Promise<string> {
  if (isApiPackUrl(url)) return fetchApiPackText(url);
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.text();
}

let inflight: Promise<CatalogIndex> | null = null;
let loaded: CatalogIndex | null = null;

/** Loads (and memoises for the app run) the catalog index: pack cache first, one manifest read. */
export async function loadCatalog(
  deps: { store?: PackStore; fetchText?: (url: string) => Promise<string>; fresh?: boolean } = {}
): Promise<CatalogIndex> {
  if (loaded && !deps.fresh) return loaded;
  if (inflight && !deps.fresh) return inflight;
  inflight = (async () => {
    if (APP_CONFIG.DATA_PROVIDER !== 'api') {
      const demo = require('../../assets/data/books.json') as Book[];
      return (loaded = catalogFromBooks(demo));
    }
    const store = deps.store ?? defaultPackStore();
    const sync = () =>
      syncPack('catalog', { manifest: firestoreManifestSource, store, fetchText: deps.fetchText ?? fetchPackText });
    let res = await sync();
    try {
      return (loaded = decodeCatalogPack(res.text));
    } catch {
      await store.remove('catalog', res.v); // unreadable cache entry: drop it and download once more
      res = await sync();
      return (loaded = decodeCatalogPack(res.text));
    }
  })();
  try {
    return await inflight;
  } finally {
    inflight = null;
  }
}

export function resetCatalogForTests(): void {
  loaded = null;
  inflight = null;
}
