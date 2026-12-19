import { apiGet, apiPut } from '../api.helpers';
import { emptyActivity, ReelActivity, rollWeek } from './activity';

const ACTIVITY = '/v1/users/me/private/activity';
const PREFS = '/v1/users/me/private/prefs';

/** A missing doc is an empty activity. */
export async function readActivity(now: Date = new Date()): Promise<ReelActivity> {
  const d = await apiGet<Partial<ReelActivity>>(ACTIVITY);
  return Object.keys(d).length ? rollWeek(d as ReelActivity, now) : emptyActivity(now);
}

/** Whole-document write. */
export async function writeActivity(a: ReelActivity): Promise<void> {
  await apiPut(ACTIVITY, a);
}

/** Reads, applies a pure change and writes back. One read and one write per action. */
export async function updateActivity(change: (a: ReelActivity) => ReelActivity, now: Date = new Date()): Promise<ReelActivity> {
  const next = change(await readActivity(now));
  await writeActivity(next);
  return next;
}

export async function readSoundOn(): Promise<boolean> {
  return (await apiGet<{ soundOn?: boolean }>(PREFS)).soundOn === true;
}
export async function writeSoundOn(on: boolean): Promise<void> {
  await apiPut(`${PREFS}?merge=true`, { soundOn: on });
}
