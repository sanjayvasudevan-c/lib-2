import { apiGet, apiPatch, apiPut, seg } from './api.helpers';

export interface UserStats {
  xp: number;
  level: number;
  weekStreak: number;
  badges: { id: string; name: string }[];
  totalReturned: number;
  monthReturned: number;
  topCategories: string[];
  recap: { week: string; books: number; xp: number };
}
export interface LeaderboardEntry { name: string; dept: string; count: number; xp: number }

export const monthPeriod = (d: Date = new Date()) => `month-${d.toISOString().slice(0, 7)}`;

/** XP needed to reach the next level (level n+1 starts at 100 * n^1.5). */
export const xpForNextLevel = (level: number) => Math.ceil(100 * Math.pow(level, 1.5));

export async function getMyStats(): Promise<UserStats | null> {
  const s = await apiGet<Partial<UserStats>>('/v1/stats/me');
  return Object.keys(s).length ? (s as UserStats) : null;
}

export async function getLeaderboard(period = monthPeriod()): Promise<LeaderboardEntry[]> {
  return (await apiGet<{ entries?: LeaderboardEntry[] }>(`/v1/leaderboards/${seg(period)}`)).entries ?? [];
}

export async function getLeaderboardOptIn(): Promise<boolean> {
  return (await apiGet<{ leaderboardOptIn?: boolean }>('/v1/users/me/private/prefs')).leaderboardOptIn === true;
}

export async function setLeaderboardOptIn(on: boolean): Promise<void> {
  await apiPut('/v1/users/me/private/prefs?merge=true', { leaderboardOptIn: on });
}

export interface NotificationPrefs { push: boolean; email: boolean }

/** Both channels are on until the student turns one off (matches the server, which treats a missing key as on). */
export async function getNotificationPrefs(): Promise<NotificationPrefs> {
  const p = (await apiGet<{ notificationPrefs?: Partial<NotificationPrefs> }>('/v1/users/me')).notificationPrefs ?? {};
  return { push: p.push !== false, email: p.email !== false };
}

export async function setNotificationPrefs(prefs: NotificationPrefs): Promise<void> {
  await apiPatch('/v1/users/me', { notificationPrefs: { push: prefs.push, email: prefs.email } });
}
