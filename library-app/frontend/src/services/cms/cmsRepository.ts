import { apiDelete, apiGet, apiPost, apiPut, getOrNull, qs, seg } from '../api.helpers';
import { SPECS, isPostType } from '../../cms/specs';
import { ContentType } from '../../cms/types';
import { Manifest, firestoreManifestSource } from '../packs/manifest';

export type CmsStatus = 'draft' | 'published' | 'archived' | 'needs_review';
export interface CmsDoc {
  id: string;
  status: CmsStatus;
  isMock?: boolean;
  version: number;
  updatedAt: string;
  publishedAt?: string;
  publishAt?: string;
  [k: string]: unknown;
}
export interface PageOpts {
  status?: CmsStatus;
  after?: string | null;
  limit?: number;
  /** Club owners only ever see their own club's posts (the server enforces it). */
  clubId?: string | null;
}
export const PAGE_SIZE = 50;

/** Keys the server owns; a client never sends them (the server keeps the stored values). */
const SYSTEM_KEYS = [
  'status', 'version', 'isMock', 'kind', 'importedFrom', 'importedAt', 'createdAt', 'createdBy',
  'publishedAt', 'publishedBy', 'unpublishedAt', 'archivedAt', 'scheduleError'
];

const idCache = new Map<string, string[]>();
const colOf = (type: ContentType) => SPECS[type].collection;

const base = (type: ContentType) => `/v1/cms/${colOf(type)}`;
const kindOf = (type: ContentType) => (isPostType(type) ? type : undefined);

export const cmsRepository = {
  async listPage(type: ContentType, opts: PageOpts = {}): Promise<{ items: CmsDoc[]; next: string | null }> {
    const size = Math.min(opts.limit ?? PAGE_SIZE, PAGE_SIZE);
    return apiGet(
      `${base(type)}${qs({ kind: kindOf(type), clubId: opts.clubId, status: opts.status, after: opts.after, limit: size })}`
    );
  },

  getDoc(type: ContentType, id: string): Promise<CmsDoc | null> {
    return getOrNull<CmsDoc>(`${base(type)}/${seg(id)}`);
  },

  /**
   * Create a draft or update an existing doc. Status and version are never sent: the server creates drafts and keeps
   * its own fields on update. Publishing is a separate, admin route. `actor` is taken from the session by the server.
   */
  async saveDraft(type: ContentType, id: string | null, value: Record<string, unknown>, _actor: { uid: string }): Promise<CmsDoc> {
    const spec = SPECS[type];
    let docId = id;
    if (!docId) {
      const nk = value[spec.naturalKey];
      docId = spec.naturalKey !== 'id' && typeof nk === 'string' && nk ? nk : null;
    }
    const clean: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) if (!SYSTEM_KEYS.includes(k) && k !== 'id' && v !== undefined) clean[k] = v;
    if (docId && (await this.getDoc(type, docId))) return apiPut<CmsDoc>(`${base(type)}/${seg(docId)}`, clean);
    return apiPost<CmsDoc>(base(type), {
      ...clean,
      ...(docId ? { id: docId } : {}),
      ...(isPostType(type) ? { kind: type } : {})
    });
  },

  /** Only drafts and needs_review docs can be deleted (the server enforces it). */
  async deleteDraft(type: ContentType, id: string): Promise<void> {
    await apiDelete(`${base(type)}/${seg(id)}`);
  },

  counts(type: ContentType): Promise<Record<'draft' | 'published' | 'needs_review', number>> {
    return apiGet(`${base(type)}/counts${qs({ kind: kindOf(type) })}`);
  },

  /** config/app as stored (nested), or null when it was never saved. */
  async loadConfig(): Promise<Record<string, any> | null> {
    const d = await apiGet<Record<string, any>>('/v1/config/app');
    return Object.keys(d).length ? d : null;
  },

  /** config/rules (loan, renewal and reminder rules), or null when never saved. */
  async loadLoanRules(): Promise<Record<string, number> | null> {
    const d = await apiGet<Record<string, number>>('/v1/config/rules');
    return Object.keys(d).length ? d : null;
  },

  /** The catalog title doc (topics and topicsRemoved live there). */
  async getTitle(titleId: string): Promise<{ topics: { slug: string; source: string }[]; topicsRemoved: string[] } | null> {
    const [d] = await apiGet<Record<string, any>[]>(`/v1/catalog/titles${qs({ ids: titleId })}`);
    if (!d) return null;
    return { topics: Array.isArray(d.topics) ? d.topics : [], topicsRemoved: Array.isArray(d.topicsRemoved) ? d.topicsRemoved : [] };
  },

  /** Every doc id of a small collection (topics, clubs), read once per app session for reference checks and suggestions. */
  async allIds(col: 'topics' | 'clubs'): Promise<string[]> {
    const hit = idCache.get(col);
    if (hit) return hit;
    const ids = [...(await apiGet<string[]>(`/v1/cms/${col}/ids`))].sort();
    idCache.set(col, ids);
    return ids;
  },

  forgetIds(): void {
    idCache.clear();
  },

  async loadManifest(): Promise<Manifest | null> {
    return firestoreManifestSource.get();
  }
};
