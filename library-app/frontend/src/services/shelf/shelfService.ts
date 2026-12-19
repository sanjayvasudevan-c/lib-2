import { apiGet, apiPatch, apiPost, getOrNull, qs, seg } from '../api.helpers';
import { Book, Slot } from '../../types';
import { CatalogIndex, loadCatalog } from '../catalogRepository';
import { resolveManualSlot, suggest } from './allocator';
import { callKey, callNumber, compareCall, normalizeCallNo } from './callNo';
import { confirmPlacement, PlacementResult } from './shelfRepository';
import { AllocCtx, AllocInput, Neighbour, ReshelveTask, ShelfGeom, ShelfRules, Suggestion, TitleMemory } from './types';

export interface ServiceDeps {
  catalog?: CatalogIndex;
  now?: string;
}

export function neighboursFrom(index: CatalogIndex, callNoClean: string | null | undefined, n = 5, selfTitleId?: string) {
  const { clean } = normalizeCallNo(callNoClean);
  const target = callNumber(callKey(clean) ? clean : null);
  if (!clean || target === null) return [];
  return index.titles
    .filter((t) => t.id !== selfTitleId && t.callNo && callNumber(t.callNo) !== null)
    .map((t) => ({ t, d: Math.abs(callNumber(t.callNo)! - target) }))
    .sort((a, b) => a.d - b.d || compareCall(a.t.callNo!, b.t.callNo!) || (a.t.id < b.t.id ? -1 : 1))
    .slice(0, n)
    .map(({ t }) => ({ titleId: t.id, callNoClean: t.callNo!, title: t.title }));
}

type CopyLike = Pick<Book, 'titleId' | 'callNo' | 'department'>;

const loadShelves = async (): Promise<Record<string, ShelfGeom>> => {
  const rows = await apiGet<(Omit<ShelfGeom, 'shelfId'> & { id: string })[]>('/v1/catalog/shelves');
  return Object.fromEntries(rows.map((d) => [d.id, { ...d, shelfId: d.id }]));
};

type TitleRow = { id: string; locMemory?: TitleMemory };
const loadTitles = (ids: string[]) => apiGet<TitleRow[]>(`/v1/catalog/titles${qs({ ids: ids.join(',') })}`);

export async function loadAllocatorContext(book: CopyLike, deps: ServiceDeps = {}): Promise<AllocCtx> {
  const [shelves, rules, titleRows, model] = await Promise.all([
    loadShelves(),
    apiGet<Partial<ShelfRules>>('/v1/config/shelfRules'),
    book.titleId ? loadTitles([book.titleId]) : Promise.resolve([] as TitleRow[]),
    apiGet<{ counts?: AllocCtx['deptModel'] }>('/v1/shelf/model')
  ]);
  if (!Object.keys(rules).length) throw new Error('Shelf rules are not set up yet (run seed_placement.py)');
  const titleMemory = titleRows[0]?.locMemory ?? null;
  const deptModel = model.counts ?? {};

  let neighbours: Neighbour[] = [];
  const { clean } = normalizeCallNo(book.callNo);
  if (clean && callKey(clean)) {
    const index = deps.catalog ?? (await loadCatalog());
    const near = neighboursFrom(index, clean, 5, book.titleId);
    if (near.length) {
      const homes = new Map<string, Slot>();
      (await loadTitles(near.map((x) => x.titleId))).forEach((d) => {
        if (d.locMemory?.home) homes.set(d.id, d.locMemory.home);
      });
      neighbours = near.filter((x) => homes.has(x.titleId)).map((x) => ({ callNoClean: x.callNoClean, title: x.title, slot: homes.get(x.titleId)! }));
    }
  }
  return { rules: rules as ShelfRules, shelves, titleMemory, neighbours, deptModel };
}

export async function suggestForCopy(book: Book, deps: ServiceDeps = {}): Promise<Suggestion> {
  const ctx = await loadAllocatorContext(book, deps);
  const loc = book.loc && book.loc.shelfId ? book.loc : null;
  const input: AllocInput = {
    copyId: book.id,
    titleId: book.titleId,
    callNoClean: normalizeCallNo(book.callNo).clean,
    primaryDept: book.department,
    resourceType: book.resourceType ?? 'issuable',
    currentLoc: loc
  };
  return suggest(input, ctx);
}

export async function suggestForNewBook(
  input: { category: string; hintShelfId?: string; title?: string; titleId?: string; callNo?: string },
  deps: ServiceDeps = {}
): Promise<Suggestion> {
  const ctx = await loadAllocatorContext({ titleId: input.titleId, callNo: input.callNo, department: undefined }, deps);
  return suggest(
    { copyId: 'NEW', titleId: input.titleId, callNoClean: normalizeCallNo(input.callNo).clean, hintShelfId: input.hintShelfId, resourceType: 'issuable' },
    ctx
  );
}

/** One task per return request: the server answers with the existing task when the id is already there. */
export async function createReshelveTask(book: Book, requestId: string, deps: ServiceDeps = {}): Promise<ReshelveTask> {
  const suggestion = await suggestForCopy(book, deps);
  return apiPost<ReshelveTask>('/v1/shelf/reshelve-tasks', {
    id: `RT-${requestId}`,
    copyId: book.id,
    titleId: book.titleId,
    title: book.title,
    suggestion
  });
}

export function listPendingTasks(): Promise<ReshelveTask[]> {
  return apiGet<ReshelveTask[]>('/v1/shelf/reshelve-tasks?status=pending');
}

export function confirmTask(task: ReshelveTask, slot?: Slot, note?: string): Promise<PlacementResult> {
  return confirmPlacement({
    copyId: task.copyId,
    slot: slot ?? task.suggestion.best.slot,
    reason: 'reshelve',
    suggestion: task.suggestion,
    taskId: task.id,
    overrideNote: note
  });
}

export async function refreshTaskSuggestion(task: ReshelveTask, deps: ServiceDeps = {}): Promise<ReshelveTask> {
  const book = await getOrNull<Book>(`/v1/catalog/books/${seg(task.copyId)}`);
  if (!book) throw new Error('Book not found');
  const suggestion = await suggestForCopy(book, deps);
  await apiPatch(`/v1/shelf/reshelve-tasks/${seg(task.id)}`, { suggestion });
  return { ...task, suggestion };
}

/** First free bay in the chosen shelf/row (hint bay first); null when the row is full or the shelf is unknown. */
export async function resolveSlotForAdd(shelfId: string, row: number, bayHint?: number): Promise<Slot | null> {
  const shelf = (await loadShelves())[shelfId];
  if (!shelf) return null;
  return resolveManualSlot({ [shelfId]: shelf }, shelfId, row, bayHint);
}
