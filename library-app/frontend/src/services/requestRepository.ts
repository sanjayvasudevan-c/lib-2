import { ApiError } from './apiClient';
import { apiGet, apiPost, seg } from './api.helpers';

export type RequestStatus = 'open' | 'ordered' | 'arrived' | 'declined';
export interface BookRequest {
  id: string;
  title: string;
  author?: string;
  topic?: string;
  status: RequestStatus;
  voteCount: number;
  adminNote?: string;
}
export interface NewRequest { title: string; author?: string; topic?: string; roadmapStageRef?: string }

const PAGE = 30;
const STATUSES: RequestStatus[] = ['open', 'ordered', 'arrived', 'declined'];

function decode(id: string, v: Record<string, any>): BookRequest {
  return {
    id,
    title: String(v.title ?? ''),
    author: typeof v.author === 'string' ? v.author : undefined,
    topic: typeof v.topic === 'string' ? v.topic : undefined,
    status: STATUSES.includes(v.status) ? v.status : 'open',
    voteCount: Number(v.voteCount ?? 0),
    adminNote: typeof v.adminNote === 'string' ? v.adminNote : undefined
  };
}

/** An API refusal; `code` is the server's error code. */
export { ApiError as RequestError };

/** Top 30 open requests by votes. */
export async function listTopRequests(): Promise<BookRequest[]> {
  const r = await apiGet<{ requests: Record<string, any>[] }>('/v1/requests');
  return r.requests
    .map((d) => decode(String(d.id), d))
    .filter((d) => d.status === 'open')
    .sort((a, b) => b.voteCount - a.voteCount)
    .slice(0, PAGE);
}

/** The student's own requests, any status, newest first. No student-readable record names the requester. */
export async function listMyRequests(): Promise<BookRequest[]> {
  const r = await apiGet<{ requests: Record<string, any>[] }>('/v1/requests/mine');
  return (r.requests ?? []).map((d) => decode(String(d.id), d));
}

export const createRequest = (r: NewRequest) => apiPost<{ id: string; duplicate: boolean; voteCount: number }>('/v1/requests', r);
export const voteRequest = (id: string) => apiPost<{ id: string; voteCount: number }>(`/v1/requests/${seg(id)}/vote`);

export function requestError(e: unknown): string {
  const code = (e as { code?: string })?.code;
  const map: Record<string, string> = {
    title_invalid: 'Enter the book title (2 to 120 characters).',
    author_invalid: 'The author name is not valid.',
    already_in_library: 'The library already has this book. Search for it.',
    too_many_open_requests: 'You have too many open requests (20).',
    already_voted: 'You already voted for this book.',
    request_not_open: 'This request is closed.',
    request_not_found: 'This request no longer exists.',
    rate_limited: 'Too many tries. Wait a minute and try again.',
    topic_invalid: 'The topic is not valid.',
    signin: 'Please sign in again.',
    network: 'No connection. Try again.',
    timeout: 'The server took too long. Try again.'
  };
  return (code && map[code]) || 'Something went wrong. Try again.';
}
