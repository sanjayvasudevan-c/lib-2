import { apiGet, qs } from './api.helpers';

export interface Availability {
  counts: Record<string, number>;
  backOn: Record<string, string>;
}

const TTL_MS = 2 * 60 * 1000;
const memo = new Map<string, { at: number; value: Availability }>();

export type AvailabilityReader = (dept: string) => Promise<Availability>;

const apiReader: AvailabilityReader = async (dept) => {
  const d = await apiGet<Partial<Availability>>(`/v1/catalog/availability${qs({ dept })}`);
  return { counts: d.counts ?? {}, backOn: d.backOn ?? {} };
};

/** One request per department, memoised for 2 minutes. */
export async function getAvailability(
  dept: string,
  now: number = Date.now(),
  read: AvailabilityReader = apiReader
): Promise<Availability> {
  const hit = memo.get(dept);
  if (hit && now - hit.at < TTL_MS) return hit.value;
  const value = await read(dept);
  memo.set(dept, { at: now, value });
  return value;
}

export async function availableFor(titleId: string, dept: string, now?: number, read?: AvailabilityReader) {
  const a = await getAvailability(dept, now, read);
  return { available: a.counts[titleId] ?? 0, backOn: a.backOn[titleId] };
}

export function invalidateAvailability(dept?: string): void {
  if (dept) memo.delete(dept);
  else memo.clear();
}
