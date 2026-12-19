import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { AuthService } from '../services/authService';
import type { CatalogTitle } from '../services/catalogRepository';
import { learned, markSeen, openedBook, ReelActivity, startSession, toggleSaved } from '../services/reels/activity';
import { readActivity, readSoundOn, writeActivity, writeSoundOn } from '../services/reels/activityRepository';
import { Ambient, AmbientStatus, createAmbient } from '../services/reels/ambient';
import { createExpoAmbientPlayer } from '../services/reels/ambientPlayer';
import { resolveAmbientSource } from '../services/reels/ambientSources';
import { dateKey, isQuietHour, sessionGate } from '../services/reels/quiet';
import { loadLimits, loadReels } from '../services/reels/reelsRepository';
import { buildSession } from '../services/reels/session';
import { ReelCardData, ReelLimits } from '../services/reels/types';
import { useCatalog } from './useCatalog';

export type ReelsState =
  | { status: 'loading' }
  | { status: 'ready' }
  | { status: 'blocked'; reason: 'quiet' | 'limit' }
  | { status: 'empty' }
  | { status: 'error' };

export interface ReelsSessionDeps {
  now?: () => Date;
  /** Tests inject a fake engine; the app builds the expo-audio one on the first unmute. */
  makeAmbient?: (limits: ReelLimits) => Ambient;
}

/**
 * The student leaves the reels screen to open a book and comes back: the same session continues
 * (no second session is counted). Kept for the app run only; keyed by student and day.
 */
interface Resume { key: string; ids: string[]; index: number }
let resume: Resume | null = null;
export function resetReelsResumeForTests(): void {
  resume = null;
}

const DEFAULT_TRACK = 'soft-pad';

export function useReelsSession(deps: ReelsSessionDeps = {}) {
  const nowFn = deps.now ?? (() => new Date());
  const { catalog } = useCatalog();
  const [state, setState] = useState<ReelsState>({ status: 'loading' });
  const [session, setSession] = useState<ReelCardData[]>([]);
  const [activity, setActivity] = useState<ReelActivity | null>(null);
  const [current, setCurrentIndex] = useState(0);
  const [startIndex, setStartIndex] = useState(0);
  const [soundOn, setSoundOn] = useState(false);
  const [soundStatus, setSoundStatus] = useState<AmbientStatus>('off');
  const [quiet, setQuiet] = useState(false);
  const limitsRef = useRef<ReelLimits | null>(null);
  const activityRef = useRef<ReelActivity | null>(null);
  const ambientRef = useRef<Ambient | null>(null);
  const soundOnRef = useRef(false);
  const trackRef = useRef<string>(DEFAULT_TRACK);
  const writes = useRef<Promise<unknown>>(Promise.resolve());
  const opened = useRef(new Set<string>());
  const alive = useRef(true);

  const ambient = useCallback((): Ambient => {
    if (!ambientRef.current) {
      const limits = limitsRef.current!;
      ambientRef.current = deps.makeAmbient
        ? deps.makeAmbient(limits)
        : createAmbient({ player: createExpoAmbientPlayer(), resolveSource: resolveAmbientSource, quiet: () => limitsRef.current?.quiet ?? limits.quiet });
    }
    return ambientRef.current;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const persist = useCallback((next: ReelActivity) => {
    activityRef.current = next;
    setActivity(next);
    writes.current = writes.current.then(() => writeActivity(next)).catch(() => undefined);
  }, []);

  const load = useCallback(async () => {
    setState({ status: 'loading' });
    try {
      const now = nowFn();
      const uid = AuthService.getCurrentUser()?.uid ?? 'anon';
      const [cards, limits, act, on] = await Promise.all([
        loadReels(), loadLimits(), readActivity(now), readSoundOn().catch(() => false)
      ]);
      if (!alive.current) return;
      limitsRef.current = limits;
      const key = `${uid}|${dateKey(now)}`;
      const quietNow = isQuietHour(now, limits.quiet);
      setQuiet(quietNow);
      let ids: string[];
      let index = 0;
      let next = act;
      if (resume && resume.key === key && !quietNow) {
        ids = resume.ids.filter((id) => cards.some((c) => c.id === id));
        index = Math.min(resume.index, ids.length);
      } else {
        const gate = sessionGate(act.sessionsToday, now, { sessionsPerDay: limits.sessionsPerDay, quiet: limits.quiet });
        if (!gate.allowed) {
          setActivity(act);
          setState({ status: 'blocked', reason: gate.reason ?? 'limit' });
          return;
        }
        const built = buildSession(cards, { uid, dateKey: dateKey(now), size: limits.sessionSize, seen: act.seenIds });
        ids = built.map((c) => c.id);
        if (ids.length === 0) {
          setState({ status: 'empty' });
          return;
        }
        // One write counts the session and remembers what was shown. Views earn no XP: only Learned and Open book are counted.
        next = markSeen(startSession(act, now), ids, now);
        resume = { key, ids, index: 0 };
      }
      if (ids.length === 0) {
        setState({ status: 'empty' });
        return;
      }
      activityRef.current = next;
      setActivity(next);
      if (next !== act) writes.current = writes.current.then(() => writeActivity(next)).catch(() => undefined);
      const byId = new Map(cards.map((c) => [c.id, c]));
      setSession(ids.map((id) => byId.get(id)!));
      setStartIndex(index);
      setCurrentIndex(index);
      soundOnRef.current = on === true && !quietNow;
      setSoundOn(on === true);
      setState({ status: 'ready' });
      if (soundOnRef.current) {
        const card = byId.get(ids[Math.min(index, ids.length - 1)]);
        trackRef.current = card?.ambient ?? DEFAULT_TRACK;
        setSoundStatus(await ambient().setOn(true, trackRef.current));
      }
    } catch {
      if (alive.current) setState({ status: 'error' });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ambient]);

  useEffect(() => {
    alive.current = true;
    load();
    return () => {
      alive.current = false;
      ambientRef.current?.dispose();
      ambientRef.current = null;
    };
  }, [load]);

  // Sound stops when the app goes to the background and when quiet hours begin while the screen is open.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => {
      const a = ambientRef.current;
      if (!a) return;
      if (s === 'active') a.resume().then((st) => alive.current && setSoundStatus(st));
      else a.pause();
    });
    const t = setInterval(() => {
      const l = limitsRef.current;
      if (!l) return;
      const q = isQuietHour(nowFn(), l.quiet);
      setQuiet(q);
      if (q && ambientRef.current) {
        ambientRef.current.tick();
        setSoundStatus(ambientRef.current.status());
      }
    }, 30000);
    return () => {
      sub.remove();
      clearInterval(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setCurrent = useCallback(
    (i: number) => {
      setCurrentIndex(i);
      if (resume) resume = { ...resume, index: i };
      const card = session[i];
      const track = card?.ambient ?? DEFAULT_TRACK;
      if (soundOnRef.current && ambientRef.current && track !== trackRef.current) {
        trackRef.current = track;
        ambientRef.current.setOn(true, track).then((st) => alive.current && setSoundStatus(st));
      }
    },
    [session]
  );

  const toggleSound = useCallback(async () => {
    const limits = limitsRef.current;
    if (!limits || isQuietHour(nowFn(), limits.quiet)) return; // forced off in quiet hours
    const on = !soundOnRef.current;
    soundOnRef.current = on;
    setSoundOn(on);
    writeSoundOn(on).catch(() => undefined);
    if (on) trackRef.current = session[current]?.ambient ?? DEFAULT_TRACK;
    const st = await ambient().setOn(on, on ? trackRef.current : undefined);
    if (alive.current) setSoundStatus(st);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ambient, session, current]);

  const toggleSave = useCallback((id: string) => {
    persist(toggleSaved(activityRef.current ?? undefined, id, nowFn()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persist]);

  /** Counts once per card and week (the reducer ignores a repeat), so tapping again cannot farm XP. */
  const markLearned = useCallback((id: string) => {
    const { next, counted } = learned(activityRef.current ?? undefined, id, nowFn());
    if (counted) persist(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persist]);

  /** Counts once per card and session. */
  const countOpenBook = useCallback((id: string) => {
    if (opened.current.has(id)) return;
    opened.current.add(id);
    persist(openedBook(activityRef.current ?? undefined, nowFn()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persist]);

  const titleOf = useCallback((card: ReelCardData): CatalogTitle | null => (card.titleId ? catalog?.getTitle(card.titleId) ?? null : null), [catalog]);

  const topicNames = useMemo(() => {
    const counts = new Map<string, number>();
    session.forEach((c) => c.topics.forEach((t) => counts.set(t, (counts.get(t) ?? 0) + 1)));
    return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 3).map(([t]) => t);
  }, [session]);

  return {
    state, session, activity, current, startIndex, setCurrent, reload: load,
    soundOn, soundStatus, soundHidden: quiet, toggleSound,
    toggleSave, markLearned, countOpenBook, titleOf, endTopics: topicNames
  };
}
