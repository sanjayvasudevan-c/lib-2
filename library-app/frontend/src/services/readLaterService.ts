import { apiGet, apiPut } from './api.helpers';
import { poll } from './poll';
import { AuthService } from './authService';
import { APP_CONFIG } from '../config/env';

const POLL_MS = 60 * 1000;

type ReadLaterListener = (bookIds: string[]) => void;

const listeners = new Set<ReadLaterListener>();
const localMap = new Map<string, string[]>();
let activeUnsub: (() => void) | null = null;
let subscribedStudentId: string | null = null;

// Keyed by uid; the server only ever serves the signed-in user's own list.
let writes = 0; // bumps on every local change so a poll started before it cannot undo it

function getActiveStudentId(overrideId?: string): string {
  return overrideId || AuthService.getCurrentUser()?.uid || 'STU-9921';
}

function notify(studentId: string) {
  const ids = [...(localMap.get(studentId) || [])];
  listeners.forEach((cb) => {
    try {
      cb(ids);
    } catch (err) {
      console.warn('ReadLater listener error:', err);
    }
  });
}

function ensureSync(studentId: string) {
  if (APP_CONFIG.DATA_PROVIDER !== 'api' || !AuthService.getCurrentUser()) return;
  if (subscribedStudentId === studentId && activeUnsub) return;
  stopSync();
  subscribedStudentId = studentId;
  activeUnsub = poll(
    async () => {
      const at = writes;
      const data = await apiGet<{ bookIds?: string[] }>('/v1/read-later');
      return { at, ids: Array.isArray(data.bookIds) ? data.bookIds : [] };
    },
    ({ at, ids }) => {
      if (at !== writes) return;
      localMap.set(studentId, ids);
      notify(studentId);
    },
    POLL_MS
  );
}

function stopSync() {
  activeUnsub?.();
  activeUnsub = null;
  subscribedStudentId = null;
}

export const ReadLaterService = {
  getBookIds(studentId?: string): string[] {
    const sid = getActiveStudentId(studentId);
    ensureSync(sid);
    return [...(localMap.get(sid) || [])];
  },

  isSaved(bookId: string, studentId?: string): boolean {
    const sid = getActiveStudentId(studentId);
    return (localMap.get(sid) || []).includes(bookId);
  },

  subscribe(listener: ReadLaterListener, studentId?: string): () => void {
    const sid = getActiveStudentId(studentId);
    ensureSync(sid);
    listeners.add(listener);
    listener([...(localMap.get(sid) || [])]);

    const unsubAuth = AuthService.subscribe((user) => {
      const nextSid = user?.uid || 'STU-9921';
      if (user) ensureSync(nextSid);
      else stopSync();
      listener([...(localMap.get(nextSid) || [])]);
    });

    return () => {
      listeners.delete(listener);
      unsubAuth();
      if (listeners.size === 0) stopSync();
    };
  },

  async toggle(bookId: string, studentId?: string): Promise<boolean> {
    const sid = getActiveStudentId(studentId);
    const current = localMap.get(sid) || [];
    const exists = current.includes(bookId);
    const next = exists ? current.filter((id) => id !== bookId) : [bookId, ...current];

    writes++;
    localMap.set(sid, next);
    notify(sid);

    if (APP_CONFIG.DATA_PROVIDER === 'api') {
      try {
        await apiPut('/v1/read-later', { bookIds: next });
      } catch (err) {
        console.warn('Failed to sync Read Later:', err);
      }
    }

    return !exists;
  }
};
