import { useEffect, useRef, useState } from 'react';
import { loadCatalog } from '../../services/catalogRepository';
import { LibraryApiService } from '../../services/api';
import { LendingService } from '../../services/lendingService';
import { Book, BookInput, Category, LayoutConfig, ActiveRequest, Slot } from '../../types';
import { APP_CONFIG } from '../../config/env';
import { confirmPlacement, SlotFullError } from '../../services/shelf/shelfRepository';
import { confirmTask, createReshelveTask, listPendingTasks, refreshTaskSuggestion, resolveSlotForAdd } from '../../services/shelf/shelfService';
import { ReshelveTask } from '../../services/shelf/types';
import { ReshelveItem, getTodayIso, itemFromTask, loadReshelveQueue, mergeTasksIntoQueue, saveReshelveQueue } from './reshelveStorage';

const SHELF_MEMORY = APP_CONFIG.DATA_PROVIDER === 'api';
const FULL_MESSAGE = 'That spot just filled up. Showing the next best spot.';

function taskFromItem(item: ReshelveItem): ReshelveTask {
  return { id: item.taskId!, copyId: item.bookId, title: item.bookTitle, status: 'pending', suggestion: item.suggestion!, createdAt: '' };
}

/**
 * Catalog, lending queues and reshelve queue for the admin screens, plus the actions that mutate
 * them. Handler bodies are moved unchanged from AdminCatalogScreen.
 */
export function useAdminData() {
  // Working set only: the copies named by pending requests and the reshelve queue (never the whole catalog).
  const [books, setBooks] = useState<Book[]>([]);
  const [bookTotal, setBookTotal] = useState<number | undefined>(undefined);
  const [borrowedCount, setBorrowedCount] = useState<number | undefined>(undefined);
  const [categories, setCategories] = useState<Category[]>([]);
  const [layout, setLayout] = useState<LayoutConfig | null>(null);
  const [pendingBorrows, setPendingBorrows] = useState<ActiveRequest[]>([]);
  const [pendingReturns, setPendingReturns] = useState<ActiveRequest[]>([]);
  const [reshelveQueue, setReshelveQueue] = useState<ReshelveItem[]>([]);
  const [busyRequestId, setBusyRequestId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const queueRef = useRef<ReshelveItem[]>([]);
  queueRef.current = reshelveQueue;

  const confirmingRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    (async () => {
      const local = await loadReshelveQueue();
      let queue = local;
      if (SHELF_MEMORY) {
        try {
          queue = mergeTasksIntoQueue(local, await listPendingTasks());
        } catch {
          // offline or not seeded: the local cache is still usable
        }
      }
      if (queue.length > 0) {
        setReshelveQueue(queue);
        if (queue !== local) saveReshelveQueue(queue);
      }
    })();
  }, []);

  const persistReshelveQueue = (next: ReshelveItem[]) => {
    setReshelveQueue(next);
    saveReshelveQueue(next);
  };

  useEffect(() => {
    loadCatalogData();

    const unsubBooks = LibraryApiService.subscribeToBookChanges(() => loadCatalogData());
    const unsubLending = LendingService.subscribe(() => loadCatalogData());
    return () => {
      unsubBooks();
      unsubLending();
    };
  }, []);

  const loadCatalogData = async () => {
    const [cRes, lRes, pBorrows, pReturns, counts, catalog] = await Promise.all([
      LibraryApiService.getCategories(),
      LibraryApiService.getLayout(),
      LendingService.getPendingBorrowRequests(),
      LendingService.getPendingReturnRequests(),
      LibraryApiService.getBookCounts(),
      loadCatalog().catch(() => null)
    ]);
    const ids = [...pBorrows, ...pReturns].map((r) => r.bookId).concat(queueRef.current.map((i) => i.bookId));
    const working = ids.length ? await LibraryApiService.getBooksByIds(ids) : [];
    setBooks(working);
    setBookTotal(catalog?.copyTotal);
    setBorrowedCount(counts.borrowed + counts.returnPending);
    setCategories(cRes);
    setLayout(lRes);
    setPendingBorrows(pBorrows);
    setPendingReturns(pReturns);
  };

  const approveBorrow = async (requestId: string) => {
    setActionError(null);
    setBusyRequestId(requestId);
    try {
      await LendingService.approveBorrowRequest(requestId);
      await loadCatalogData();
    } catch (err: any) {
      setActionError(err?.message || 'Failed to approve borrow request.');
    } finally {
      setBusyRequestId(null);
    }
  };

  const declineBorrow = async (requestId: string) => {
    setActionError(null);
    setBusyRequestId(requestId);
    try {
      await LendingService.declineBorrowRequest(requestId);
      await loadCatalogData();
    } finally {
      setBusyRequestId(null);
    }
  };

  const confirmReturn = async (req: ActiveRequest) => {
    setActionError(null);
    setBusyRequestId(req.id);
    try {
      const ok = await LendingService.confirmReturnRequest(req.id);
      if (ok) {
        const matchedBook = books.find((b) => b.id === req.bookId);
        let item: ReshelveItem = {
          id: `RESHELVE-${req.id}-${Date.now()}`,
          bookId: req.bookId,
          bookTitle: req.bookTitle,
          shelfId: matchedBook?.shelfId || req.shelfId,
          row: matchedBook?.row || 1,
          returnedDate: getTodayIso(),
          reshelved: false
        };
        if (SHELF_MEMORY && matchedBook) {
          try {
            const task = await createReshelveTask(matchedBook, req.id);
            item = itemFromTask(task, { returnedDate: item.returnedDate });
          } catch (err: any) {
            item = { ...item, suggestionError: err?.message || 'No suggestion available' };
          }
        }
        persistReshelveQueue([item, ...reshelveQueue]);
      }
      await loadCatalogData();
    } catch (err: any) {
      setActionError(err?.message || 'Failed to confirm return.');
    } finally {
      setBusyRequestId(null);
    }
  };

  const declineReturn = async (requestId: string) => {
    setActionError(null);
    setBusyRequestId(requestId);
    try {
      await LendingService.declineReturnRequest(requestId);
      await loadCatalogData();
    } finally {
      setBusyRequestId(null);
    }
  };

  const markDoneLocally = (reshelveId: string) => {
    persistReshelveQueue(queueRef.current.map((item) => (item.id === reshelveId ? { ...item, reshelved: true } : item)));
  };

  /** Confirms a placement (suggested slot, or `slot` as an override). Resolves false when the card must stay. */
  const placeItem = async (reshelveId: string, slot?: Slot, note?: string): Promise<boolean> => {
    const item = queueRef.current.find((i) => i.id === reshelveId);
    if (!item) return false;
    if (!item.taskId || !item.suggestion || !SHELF_MEMORY) {
      markDoneLocally(reshelveId);
      return true;
    }
    if (confirmingRef.current.has(reshelveId)) return false;
    confirmingRef.current.add(reshelveId);
    setActionError(null);
    try {
      await confirmTask(taskFromItem(item), slot, note);
      markDoneLocally(reshelveId);
      return true;
    } catch (err: any) {
      if (err instanceof SlotFullError) {
        try {
          const fresh = await refreshTaskSuggestion(taskFromItem(item));
          persistReshelveQueue(
            queueRef.current.map((i) => (i.id === reshelveId ? itemFromTask(fresh, { id: i.id, returnedDate: i.returnedDate }) : i))
          );
        } catch {
          // keep the old card; the librarian can choose another spot
        }
        setActionError(FULL_MESSAGE);
      } else {
        setActionError(err?.message || 'Could not save the placement.');
      }
      return false;
    } finally {
      confirmingRef.current.delete(reshelveId);
    }
  };

  const markReshelved = (reshelveId: string) => placeItem(reshelveId);
  const markReshelvedAt = (reshelveId: string, slot: Slot, note?: string) => placeItem(reshelveId, slot, note);

  /** Creates the book only; callers decide when to reload (matches the original save flow). */
  const addBook = async (input: BookInput): Promise<Book> => {
    try {
      if (SHELF_MEMORY && !input.placement) {
        // Librarian typed a shelf/row: find a bay with room so memory still updates; legacy add when none.
        let slot = null;
        try {
          slot = await resolveSlotForAdd(input.shelfId, input.row, input.bay);
        } catch {
          /* fall through to the plain add */
        }
        if (slot) return await LibraryApiService.addBook({ ...input, bay: slot.bay, placement: { slot } });
      }
      return await LibraryApiService.addBook(input);
    } catch (e) {
      if (e instanceof SlotFullError) setActionError('That spot just filled up. Pick another row or shelf.');
      throw e;
    }
  };

  const deleteBook = async (id: string) => {
    await LibraryApiService.deleteBook(id);
    await loadCatalogData();
  };

  const moveBookRow = async (book: Book, newRow: number) => {
    if (book.row === newRow) return;
    if (SHELF_MEMORY && book.loc && book.loc.shelfId) {
      setActionError(null);
      try {
        await confirmPlacement({
          copyId: book.id,
          slot: { shelfId: book.loc.shelfId, bay: book.loc.bay, row: newRow },
          reason: 'move'
        });
      } catch (err: any) {
        setActionError(err instanceof SlotFullError ? 'That row is full. Choose another row.' : err?.message || 'Could not move the book.');
        return;
      }
      await loadCatalogData();
      return;
    }
    await LibraryApiService.updateBook(book.id, {
      title: book.title,
      author: book.author,
      category: book.category,
      shelfId: book.shelfId,
      row: newRow,
      description: book.description
    });
    await loadCatalogData();
  };

  return {
    books,
    bookTotal,
    borrowedCount,
    categories,
    layout,
    pendingBorrows,
    pendingReturns,
    reshelveQueue,
    busyRequestId,
    actionError,
    dismissActionError: () => setActionError(null),
    reload: loadCatalogData,
    approveBorrow,
    declineBorrow,
    confirmReturn,
    declineReturn,
    markReshelved,
    markReshelvedAt,
    addBook,
    deleteBook,
    moveBookRow
  };
}
