import { ApiError, apiFetch } from './apiClient';

/** What the student tapped. `confirm: true` actions are never sent until the student confirms (the client then calls V8). */
export type ChipAction =
  | { type: 'open_title'; titleId: string }
  | { type: 'show_on_map'; titleId?: string; topic?: string; section?: string }
  | { type: 'open_roadmap'; roadmapId: string }
  | { type: 'open_post'; postId: string }
  | { type: 'open_weekly'; week: string }
  | { type: 'open_loans' }
  | { type: 'open_url'; url: string }
  | { type: 'search_catalog'; query: string }
  | { type: 'ask'; q: string }
  | { type: 'request_book'; title: string; confirm: true }
  | { type: 'add_stage'; roadmapId: string; title: string; confirm: true };

export interface TitleItem {
  titleId: string;
  title: string;
  authors: string;
  section: string | null;
  callNo: string | null;
  coverage: string;
  reason: string | null;
}
export type AnswerPart =
  | { type: 'text'; template: string; text: string; cites: string[] }
  | { type: 'titles'; items: TitleItem[]; cites: string[] }
  | { type: 'quote'; docId: string; label: string; text: string; cites: string[]; untrusted?: boolean }
  | { type: 'handoff'; target: 'my_loans'; cites: string[] };

export interface AskContext {
  titleId: string | null;
  topic: string | null;
  roadmapId: string | null;
  intent: string | null;
}
export interface AskResponse {
  model: string;
  index: string;
  intent: string;
  confidence: number;
  fallback: boolean;
  clarify: boolean;
  decline: boolean;
  answer: AnswerPart[];
  citations: { kind: string; id: string; titleId: string | null; label: string }[];
  chips: { label: string; action: ChipAction }[];
  context: AskContext;
  notHeld: string | null;
  guardDrops?: number;
}
/** The server could not answer (offline, timeout, 503, rate limit): the caller falls back to its local search. */
export interface LocalFallback {
  fallback: 'local';
  reason: 'network' | 'timeout' | 'unavailable' | 'rate_limited' | 'bad_query';
}
export type AskResult = AskResponse | LocalFallback;

export const EMPTY_CONTEXT: AskContext = { titleId: null, topic: null, roadmapId: null, intent: null };
/** Flag for the one answer card in LibrarianModal; off unless the owner enables it (design question 1). */
export const ASSISTANT_IN_MODAL = process.env.EXPO_PUBLIC_ASSISTANT_IN_MODAL === 'true';

export function isLocalFallback(r: AskResult): r is LocalFallback {
  return (r as LocalFallback).fallback === 'local';
}

/** Questions are wh-words, a question mark or four or more words; short keyword searches stay with local search. */
export function looksLikeQuestion(q: string): boolean {
  const t = q.trim().toLowerCase();
  if (!t) return false;
  return t.includes('?') || /^(what|where|when|who|why|how|is|are|do|does|can|which|any|show|tell)\b/.test(t) || t.split(/\s+/).length >= 4;
}

/** Asks the server (4 s timeout). The server keeps nothing between requests; the client sends back the last context. */
export async function ask(q: string, context: AskContext = EMPTY_CONTEXT): Promise<AskResult> {
  try {
    return await apiFetch<AskResponse>('/v1/assistant/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ q, context }),
      timeoutMs: 4000
    });
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.code === 'timeout') return { fallback: 'local', reason: 'timeout' };
      if (err.status === 429) return { fallback: 'local', reason: 'rate_limited' };
      if (err.status === 422) return { fallback: 'local', reason: 'bad_query' };
      if (err.status === 0) return { fallback: 'local', reason: 'network' };
    }
    return { fallback: 'local', reason: 'unavailable' };
  }
}

/** The confirmed write: only called after the student taps Confirm. These are the existing V8 endpoints. */
export function runConfirmed(action: ChipAction): Promise<unknown> {
  if (action.type === 'request_book') {
    return apiFetch('/v1/requests', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: action.title }) });
  }
  if (action.type === 'add_stage') {
    return apiFetch('/v1/roadmaps/custom-stage', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ roadmapId: action.roadmapId, title: action.title })
    });
  }
  return Promise.reject(new Error('not_a_confirmed_action'));
}

export const needsConfirm = (a: ChipAction): boolean => 'confirm' in a && (a as { confirm?: boolean }).confirm === true;

export const FALLBACK_MESSAGE: Record<LocalFallback['reason'], string> = {
  network: 'The assistant is offline. Use Search to look through the catalog.',
  timeout: 'The assistant took too long. Use Search to look through the catalog.',
  unavailable: 'The assistant is not available right now. Use Search to look through the catalog.',
  rate_limited: 'You have asked a lot of questions. Try again in a minute, or use Search.',
  bad_query: 'Please ask a shorter question (up to 300 characters).'
};
