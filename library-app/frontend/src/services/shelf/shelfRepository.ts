import { ApiError } from '../apiClient';
import { apiGet, apiPost, seg } from '../api.helpers';
import { Slot } from '../../types';
import { slotKey } from './slots';
import { LocSource, PlacementReason, RangeSuggestion, SetupSummary, Suggestion } from './types';

export class SlotFullError extends Error {
  slot: Slot;
  constructor(slot: Slot) {
    super(`Slot ${slotKey(slot)} is full`);
    this.name = 'SlotFullError';
    this.slot = slot;
  }
}
export class SlotOutsideGeometryError extends Error {
  constructor(slot: Slot) {
    super(`Slot ${slotKey(slot)} is outside the shelf layout`);
    this.name = 'SlotOutsideGeometryError';
  }
}
export class ReferenceSlotError extends Error {
  constructor(slot: Slot) {
    super(`Reference copies cannot be shelved at ${slotKey(slot)}`);
    this.name = 'ReferenceSlotError';
  }
}

export interface ConfirmArgs {
  copyId: string;
  slot: Slot;
  reason: PlacementReason;
  suggestion?: Suggestion | null;
  taskId?: string;
  overrideNote?: string;
}

export interface PlacementResult {
  slot: Slot;
  source: LocSource;
  accepted: boolean;
  eventId: string;
  changed: boolean;
}

/** One server-side transaction: copy location, slot counters, title memory, event and task. */
export async function confirmPlacement(args: ConfirmArgs): Promise<PlacementResult> {
  try {
    return await apiPost<PlacementResult>('/v1/shelf/confirm-placement', args);
  } catch (e) {
    const code = e instanceof ApiError ? e.code : '';
    if (code === 'slot_full') throw new SlotFullError(args.slot);
    if (code === 'slot_outside_geometry') throw new SlotOutsideGeometryError(args.slot);
    if (code === 'reference_slot') throw new ReferenceSlotError(args.slot);
    throw e;
  }
}

export class StaleSuggestionError extends Error {
  constructor() {
    super('This suggestion is out of date. The shelf rules changed since it was made.');
    this.name = 'StaleSuggestionError';
  }
}

/** Admin tap: moves one call range to the suggested bay. Only when the stored range still matches what was suggested. */
export async function applyRangeSuggestion(s: RangeSuggestion): Promise<void> {
  try {
    await apiPost(`/v1/shelf/suggestions/${seg(s.id)}/apply`);
  } catch (e) {
    if (e instanceof ApiError && e.code === 'stale_suggestion') throw new StaleSuggestionError();
    throw e;
  }
}

export async function dismissSuggestion(id: string): Promise<void> {
  await apiPost(`/v1/shelf/suggestions/${seg(id)}/dismiss`);
}

/** Everything the admin Setup panel shows: the shelves, the open suggestions and the latest placement run. */
export function loadSetupSummary(): Promise<SetupSummary> {
  return apiGet<SetupSummary>('/v1/shelf/setup-summary');
}
