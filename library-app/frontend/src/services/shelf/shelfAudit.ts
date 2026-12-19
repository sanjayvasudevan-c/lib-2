import { apiGet, apiPost, qs } from '../api.helpers';
import { Book, Slot } from '../../types';
import { parseCopyId } from '../../utils/bookId';

export interface AuditDiff {
  present: string[];
  missing: string[];
  extra: string[];
  invalid: string[];
  duplicates: string[];
}

export interface AuditResult {
  seen: number;
  moved: string[];
  failed: { id: string; reason: string }[];
}

const PRESENT_MAX = 400;
const MOVE_MAX = 100;

/** Compares what the records say is in a slot with what was scanned on the shelf. Present and missing follow the record order, extras the scan order. */
export function diffAudit(expected: { id: string; title: string }[], scanned: string[]): AuditDiff {
  const expectedIds = new Set(expected.map((e) => e.id));
  const seen = new Set<string>();
  const out: AuditDiff = { present: [], missing: [], extra: [], invalid: [], duplicates: [] };
  for (const raw of scanned) {
    const parsed = parseCopyId(raw);
    if (!parsed) {
      out.invalid.push(raw);
      continue;
    }
    const id = parsed.copyId;
    if (seen.has(id)) {
      if (!out.duplicates.includes(id)) out.duplicates.push(id);
      continue;
    }
    seen.add(id);
    if (!expectedIds.has(id)) out.extra.push(id);
  }
  out.present = expected.map((e) => e.id).filter((id) => seen.has(id));
  out.missing = expected.map((e) => e.id).filter((id) => !seen.has(id));
  return out;
}

/** The copies the records place in this slot (a slot holds at most 35). */
export function loadSlotCopies(slot: Slot): Promise<Book[]> {
  return apiGet<Book[]>(`/v1/shelf/slot-books${qs({ shelfId: slot.shelfId, bay: slot.bay, row: slot.row })}`);
}

/** Saves an audit: present copies get `lastSeenAt`; extras the librarian chose are moved here (source 'audit'). */
export async function commitAudit(slot: Slot, diff: AuditDiff, opts: { moveExtras: string[] }): Promise<AuditResult> {
  const extras = opts.moveExtras.filter((x) => diff.extra.includes(x));
  const total: AuditResult = { seen: 0, moved: [], failed: [] };
  for (let i = 0; i < Math.max(diff.present.length / PRESENT_MAX, extras.length / MOVE_MAX, 1); i++) {
    const r = await apiPost<AuditResult>('/v1/shelf/audit/commit', {
      slot,
      presentIds: diff.present.slice(i * PRESENT_MAX, (i + 1) * PRESENT_MAX),
      moveExtras: extras.slice(i * MOVE_MAX, (i + 1) * MOVE_MAX)
    }, 60000);
    total.seen += r.seen;
    total.moved.push(...r.moved);
    total.failed.push(...r.failed);
  }
  return total;
}
