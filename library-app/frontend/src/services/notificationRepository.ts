import { apiGet, apiPatch, seg } from './api.helpers';

export interface AppNotification {
  id: string;
  type: string;
  title: string;
  body: string;
  loanId?: string | null;
  createdAt: string;
  readAt: string | null;
}

export const unreadCount = (items: AppNotification[]) => items.filter((n) => !n.readAt).length;

/** The student's latest 30 notices (newest first), written by the server jobs; no live listener. */
export async function listMyNotifications(): Promise<AppNotification[]> {
  const rows = await apiGet<Record<string, any>[]>('/v1/notifications');
  return rows.map((v) => ({
    id: String(v.id),
    type: String(v.type ?? ''),
    title: String(v.title ?? ''),
    body: String(v.body ?? ''),
    loanId: v.loanId ?? null,
    createdAt: String(v.createdAt ?? ''),
    readAt: v.readAt ? String(v.readAt) : null
  }));
}

export async function markNotificationRead(id: string): Promise<void> {
  await apiPatch(`/v1/notifications/${seg(id)}/read`);
}
