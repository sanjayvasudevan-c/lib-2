import { apiGet, apiPost, seg } from './api.helpers';
import type { BookRequest, RequestStatus } from './requestRepository';

export interface InsightTerm { term: string; count: number }
export interface RoadmapGap { roadmap: string; roadmapId: string; stage: string; stageId: string; coverage: 'none' | 'dated' | 'thin'; topics: string[] }
export interface Insights {
  weeks: string[];
  misses: InsightTerm[];
  notHeld: InsightTerm[];
  roadmapGaps: RoadmapGap[];
  requests: { total: number; byStatus: Record<string, number> };
}
export interface RecomputeReport {
  skipped?: string;
  changed?: number;
  roadmaps: { id: string; title?: string; gaps: string[]; stages: { id: string; coverage: string }[] }[];
}

const STATUSES: RequestStatus[] = ['open', 'ordered', 'arrived', 'declined'];

/** All requests, most votes first (admin only; at most 100 rows). */
export async function listAllRequests(): Promise<BookRequest[]> {
  const { requests } = await apiGet<{ requests: Record<string, any>[] }>('/v1/requests?all=true');
  return requests
    .map((v) => ({
      id: String(v.id),
      title: String(v.title ?? ''),
      author: typeof v.author === 'string' ? v.author : undefined,
      topic: typeof v.topic === 'string' ? v.topic : undefined,
      status: STATUSES.includes(v.status) ? (v.status as RequestStatus) : 'open',
      voteCount: Number(v.voteCount ?? 0),
      adminNote: typeof v.adminNote === 'string' ? v.adminNote : undefined
    }))
    .sort((a, b) => b.voteCount - a.voteCount)
    .slice(0, 100);
}

export const setRequestStatus = (id: string, status: RequestStatus, adminNote?: string) =>
  apiPost<{ id: string; status: string; adminNote?: string }>(`/v1/admin/requests/${seg(id)}/status`, { status, ...(adminNote ? { adminNote } : {}) });
export const getInsights = (weeks = 8) => apiGet<Insights>(`/v1/admin/insights?weeks=${weeks}`);
export const recomputeRoadmaps = () => apiPost<RecomputeReport>('/v1/admin/roadmaps/recompute', {}, 60000);

const cell = (v: unknown): string => {
  const s = String(v ?? '');
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s; // no spreadsheet formulas from student text
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
};
export const toCsv = (header: string[], rows: unknown[][]): string => [header, ...rows].map((r) => r.map(cell).join(',')).join('\n');

export const requestsCsv = (rs: BookRequest[]) =>
  toCsv(['title', 'author', 'topic', 'votes', 'status', 'note'], rs.map((r) => [r.title, r.author, r.topic, r.voteCount, r.status, r.adminNote]));
export const insightsCsv = (i: Insights) =>
  toCsv(['kind', 'term', 'count', 'detail'], [
    ...i.misses.map((m) => ['search_miss', m.term, m.count, '']),
    ...i.notHeld.map((m) => ['not_held', m.term, m.count, '']),
    ...i.roadmapGaps.map((g) => ['roadmap_gap', g.stage, '', `${g.roadmap}: ${g.coverage}`])
  ]);
