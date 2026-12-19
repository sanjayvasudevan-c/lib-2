/**
 * Searches that found nothing and titles the library does not hold, for the librarian's insights. No user id is
 * stored. The server accepts 3 batches a day per student, so terms are collected and sent when a screen is left.
 */
import { apiPost } from './api.helpers';

const MAX = 20;
const misses = new Set<string>();
const notHeld = new Set<string>();

const add = (set: Set<string>, term: string) => {
  const t = term.trim().toLowerCase();
  if (t.length >= 3 && set.size < MAX) set.add(t);
};
export const noteSearchMiss = (term: string) => add(misses, term);
export const noteNotHeld = (title: string) => add(notHeld, title);

/** Sends what was collected. Best effort: a refused or failed batch is dropped. */
export async function flushSearchMisses(): Promise<void> {
  if (!misses.size && !notHeld.size) return;
  const body = { terms: [...misses], notHeld: [...notHeld] };
  misses.clear();
  notHeld.clear();
  try {
    await apiPost('/v1/insights/misses', body);
  } catch {
    // statistics only
  }
}
