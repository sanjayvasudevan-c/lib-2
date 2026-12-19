import { ApiError } from './apiClient';
import { apiDelete, apiGet, apiPatch, apiPost, apiPut, getOrNull, qs, seg } from './api.helpers';
import { poll } from './poll';
import { requireUid } from './session';
import { ReferenceSlotError, SlotFullError, SlotOutsideGeometryError } from './shelf/shelfRepository';
import {
  Book,
  BookInput,
  BookHistoryEntry,
  Category,
  LayoutConfig,
  ActiveRequest,
  StudentLoan,
  IBookRepository,
  ILendingRepository,
  BookPageQuery,
  Page
} from '../types';
import { parseCopyId } from '../utils/bookId';
import { invalidateAvailability } from './availabilityRepository';

import mockLayout from '../../assets/data/layout.json';
import mockCategories from '../../assets/data/categories.json';

/** How often the live lists (requests, loans) are re-read; they replace the former snapshot listeners. */
export const LENDING_POLL_MS = 15 * 1000;

const bookChangeListeners = new Set<() => void>();
export function notifyBooksChanged(): void {
  bookChangeListeners.forEach((l) => {
    try {
      l();
    } catch (e) {
      console.warn('book change listener failed', e);
    }
  });
}

const PAGE_MAX = 50;
const IN_MAX = 30;

function chunk<T>(list: T[], n: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < list.length; i += n) out.push(list.slice(i, i + n));
  return out;
}

const isCode = (e: unknown, ...codes: string[]) => e instanceof ApiError && codes.includes(e.code);

/** Server error codes as the sentences the screens already show; anything else passes through. */
function friendly(e: unknown, messages: Record<string, string>): unknown {
  return e instanceof ApiError && messages[e.code] ? new Error(messages[e.code]) : e;
}

/**
 * IBookRepository over the API. Never reads the whole catalog: single copies for scans, pages of at most 50 ordered
 * by accNo, and lookups of at most 30 ids. The server adds borrower fields for admins only.
 */
export class FirestoreBookRepository implements IBookRepository {
  subscribeToBookChanges(listener: () => void): () => void {
    bookChangeListeners.add(listener);
    return () => {
      bookChangeListeners.delete(listener);
    };
  }

  async getBooksPage(q: BookPageQuery): Promise<Page<Book>> {
    const titleIds = q.titleIds?.slice(0, IN_MAX);
    if (titleIds && titleIds.length === 0) return { items: [], next: null };
    return apiGet<Page<Book>>(
      `/v1/catalog/books${qs({
        shelfId: q.shelfId,
        department: q.department,
        titleIds: titleIds?.join(','),
        accFrom: q.accFrom,
        accTo: q.accTo,
        after: q.after,
        limit: Math.min(Math.max(Math.floor(q.limit ?? PAGE_MAX), 1), PAGE_MAX)
      })}`
    );
  }

  async getBooksByIds(ids: string[]): Promise<Book[]> {
    const found: Book[] = [];
    for (const part of chunk([...new Set(ids)], IN_MAX)) {
      found.push(...(await apiGet<Book[]>(`/v1/catalog/books/by-ids${qs({ ids: part.join(',') })}`)));
    }
    return found;
  }

  getBookCounts(): Promise<{ borrowed: number; returnPending: number }> {
    return apiGet('/v1/catalog/counts');
  }

  async getLayout(): Promise<LayoutConfig> {
    return mockLayout as LayoutConfig;
  }

  async getCategories(): Promise<Category[]> {
    return mockCategories as Category[];
  }

  async getBookById(id: string): Promise<Book | null> {
    const parsed = parseCopyId(id);
    if (!parsed) return null;
    return getOrNull<Book>(`/v1/catalog/books/${seg(parsed.copyId)}`);
  }

  async addBook(input: BookInput): Promise<Book> {
    const p = input.placement;
    let book: Book;
    try {
      book = await apiPost<Book>('/v1/catalog/books', {
        title: input.title,
        author: input.author,
        category: input.category,
        shelfId: input.shelfId,
        row: input.row,
        description: input.description || '',
        ...(p ? { placement: { slot: p.slot, suggestion: p.suggestion ?? null, note: p.note } } : {})
      });
    } catch (e) {
      if (p && isCode(e, 'slot_full')) throw new SlotFullError(p.slot);
      if (p && isCode(e, 'slot_outside_geometry')) throw new SlotOutsideGeometryError(p.slot);
      if (p && isCode(e, 'reference_slot')) throw new ReferenceSlotError(p.slot);
      throw e;
    }
    notifyBooksChanged();
    return book;
  }

  async updateBook(id: string, input: BookInput): Promise<Book> {
    const updated = await apiPatch<Book>(`/v1/catalog/books/${seg(id)}`, {
      title: input.title,
      author: input.author,
      category: input.category,
      shelfId: input.shelfId,
      row: input.row,
      description: input.description || ''
    });
    notifyBooksChanged();
    return updated;
  }

  async updateBookStatus(
    id: string,
    status: Book['status'],
    unavailableUntil?: string,
    currentOwner?: Book['currentOwner'],
    historyEntry?: BookHistoryEntry
  ): Promise<Book> {
    const updated = await apiPut<Book>(`/v1/catalog/books/${seg(id)}/status`, {
      status,
      unavailableUntil,
      currentOwner,
      historyEntry
    });
    invalidateAvailability();
    notifyBooksChanged();
    return updated;
  }

  async deleteBook(id: string): Promise<void> {
    await apiDelete(`/v1/catalog/books/${seg(id)}`);
    notifyBooksChanged();
  }
}

const requests = (params: { status?: string; type?: string; bookId?: string } = {}) =>
  apiGet<ActiveRequest[]>(`/v1/lending/requests${qs(params)}`);

/** The signed-in user's loans in one state. An admin token would otherwise return everybody's. */
const myLoans = (status: StudentLoan['status']) =>
  apiGet<StudentLoan[]>(`/v1/lending/loans${qs({ status, studentUid: requireUid() })}`);

// One poller for every screen that watches lending: the newest changed loan (the list is ordered by updatedAt) and
// the pending requests are enough to notice any change; the screens then re-read what they show.
const lendingListeners = new Set<() => void>();
let stopLendingPoll: (() => void) | null = null;
let lendingSeen = false;

function subscribeLending(listener: () => void): () => void {
  lendingListeners.add(listener);
  if (!stopLendingPoll) {
    stopLendingPoll = poll(
      () => Promise.all([requests({ status: 'pending' }), apiGet<StudentLoan[]>('/v1/lending/loans?limit=1')]),
      () => {
        lendingSeen = true;
        lendingListeners.forEach((l) => l());
      },
      LENDING_POLL_MS
    );
  } else if (lendingSeen) {
    queueMicrotask(() => lendingListeners.has(listener) && listener()); // late joiners get the current state too
  }
  return () => {
    lendingListeners.delete(listener);
    if (lendingListeners.size === 0) {
      stopLendingPoll?.();
      stopLendingPoll = null;
      lendingSeen = false;
    }
  };
}

/** ILendingRepository over the API. Every action is one server-side transaction; live updates are polled. */
export class FirestoreLendingRepository implements ILendingRepository {
  subscribe(listener: () => void): () => void {
    return subscribeLending(listener);
  }

  /** The server names the student from the session, so the identity arguments are not sent. */
  async submitBorrowRequest(book: Book, _studentId?: string, _studentName?: string): Promise<ActiveRequest> {
    try {
      return await apiPost<ActiveRequest>('/v1/lending/request', { bookId: book.id });
    } catch (e) {
      throw friendly(e, {
        book_not_found: 'Book copy no longer exists in catalog.',
        reference_copy_not_borrowable: 'Reference copies cannot be borrowed.',
        book_not_available: 'This copy is currently checked out or awaiting return verification.',
        book_locked: 'Another student already has a pending borrow request for this copy.'
      });
    }
  }

  async approveBorrowRequest(requestId: string): Promise<StudentLoan | null> {
    let loan: StudentLoan | null;
    try {
      loan = (await apiPost<{ loan?: StudentLoan }>(`/v1/lending/requests/${seg(requestId)}/approve`)).loan ?? null;
    } catch (e) {
      if (isCode(e, 'request_not_found', 'request_not_pending')) return null;
      throw friendly(e, {
        book_not_found: 'Cannot approve: copy no longer exists.',
        reference_copy_not_borrowable: 'Reference copies cannot be borrowed.',
        book_not_available: 'Cannot approve: copy is no longer available on the shelf.'
      });
    }
    this.changed();
    return loan;
  }

  declineBorrowRequest(requestId: string): Promise<boolean> {
    return this.decide(requestId, 'decline');
  }

  async submitReturnRequest(loanId: string): Promise<ActiveRequest | null> {
    requireUid();
    try {
      return await apiPost<ActiveRequest>(`/v1/lending/loans/${seg(loanId)}/return-request`);
    } catch (e) {
      if (isCode(e, 'loan_not_found', 'loan_not_active')) return null;
      throw e;
    }
  }

  /** The server records the signed-in admin as the approver. */
  async confirmReturnRequest(requestId: string, _adminName?: string): Promise<boolean> {
    const done = await this.decide(requestId, 'approve');
    if (done) this.changed();
    return done;
  }

  declineReturnRequest(requestId: string): Promise<boolean> {
    return this.decide(requestId, 'decline');
  }

  private async decide(requestId: string, action: 'approve' | 'decline'): Promise<boolean> {
    try {
      await apiPost(`/v1/lending/requests/${seg(requestId)}/${action}`);
      return true;
    } catch (e) {
      if (isCode(e, 'request_not_found', 'request_not_pending')) return false;
      throw e;
    }
  }

  private changed(): void {
    invalidateAvailability();
    notifyBooksChanged();
  }

  // The optional studentId of these four is ignored: the session decides whose records are read.
  getUserActiveLoans(_studentId?: string): Promise<StudentLoan[]> {
    return myLoans('active');
  }

  getUserPendingReturns(_studentId?: string): Promise<StudentLoan[]> {
    return myLoans('return_pending');
  }

  getUserBorrowingHistory(_studentId?: string): Promise<StudentLoan[]> {
    return myLoans('returned');
  }

  async getUserPendingBorrowRequests(_studentId?: string): Promise<ActiveRequest[]> {
    const uid = requireUid();
    return (await requests({ type: 'borrow', status: 'pending' })).filter((r) => r.studentUid === uid);
  }

  async getRequestForBook(bookId: string): Promise<ActiveRequest | null> {
    const uid = requireUid();
    const items = await requests({ bookId, status: 'pending' });
    return items.find((r) => r.studentUid === uid) || items[0] || null;
  }

  getPendingBorrowRequests(): Promise<ActiveRequest[]> {
    return requests({ type: 'borrow', status: 'pending' });
  }

  getPendingReturnRequests(): Promise<ActiveRequest[]> {
    return requests({ type: 'return', status: 'pending' });
  }

  getAllActiveRequests(): Promise<ActiveRequest[]> {
    return requests();
  }
}
