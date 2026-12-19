import { Book, BookInput, BookHistoryEntry, BookPageQuery, BookReview, Category, IBookRepository, LayoutConfig, Page } from '../types';
import { parseCopyId } from '../utils/bookId';
import { mockTitleId } from './catalogRepository';
import { APP_CONFIG } from '../config/env';
import { generateNextBookId } from '../utils/bookId';
import { FirestoreBookRepository } from './firestoreAdapter';

// Local mock data (tests and offline demos)
import mockLayout from '../../assets/data/layout.json';
import mockCategories from '../../assets/data/categories.json';
import mockBooks from '../../assets/data/books.json';

let localBooksState: Book[] = (mockBooks as Book[]).map((b) => ({ ...b, titleId: b.titleId ?? mockTitleId(b) }));

type BookListener = (books: Book[]) => void;
const bookListeners: Set<BookListener> = new Set();

const notifyBooksChanged = () => {
  const current = [...localBooksState];
  bookListeners.forEach((listener) => {
    try {
      listener(current);
    } catch (e) {
      console.warn('Error in book listener', e);
    }
  });
};

/** Local mock implementation of IBookRepository (in memory, over the bundled JSON). */
class LocalBookRepository implements IBookRepository {
  subscribeToBookChanges(listener: () => void): () => void {
    const wrapped: BookListener = () => listener();
    bookListeners.add(wrapped);
    return () => {
      bookListeners.delete(wrapped);
    };
  }

  async getBooksPage(q: BookPageQuery): Promise<Page<Book>> {
    const size = Math.min(Math.max(q.limit ?? 50, 1), 50);
    const sorted = localBooksState
      .filter((b) => (!q.shelfId || b.shelfId === q.shelfId) && (!q.titleIds || (b.titleId && q.titleIds.includes(b.titleId))))
      .map((b, i) => ({ b, key: b.accNo ?? i + 1 }))
      .filter((x) => (q.after == null || x.key > q.after) && (q.accFrom == null || x.key >= q.accFrom) && (q.accTo == null || x.key <= q.accTo))
      .sort((x, y) => x.key - y.key);
    const page = sorted.slice(0, size);
    return { items: page.map((x) => x.b), next: sorted.length > size ? page[page.length - 1].key : null };
  }

  async getBooksByIds(ids: string[]): Promise<Book[]> {
    const wanted = new Set(ids);
    return localBooksState.filter((b) => wanted.has(b.id));
  }

  async getBookCounts(): Promise<{ borrowed: number; returnPending: number }> {
    return {
      borrowed: localBooksState.filter((b) => b.status === 'borrowed').length,
      returnPending: localBooksState.filter((b) => b.status === 'return_pending').length
    };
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
    const localMatch = localBooksState.find((b) => b.id.toLowerCase() === parsed.copyId.toLowerCase());
    return localMatch ? { ...localMatch } : null;
  }

  async addBook(input: BookInput): Promise<Book> {
    const newId = generateNextBookId(localBooksState, input.shelfId);
    const newBook: Book = {
      id: newId,
      title: input.title,
      author: input.author,
      category: input.category,
      shelfId: input.shelfId,
      row: input.row,
      status: 'on_shelf',
      description: input.description || '',
      unavailableUntil: undefined,
      currentOwner: null,
      history: []
    };

    localBooksState.push(newBook);
    notifyBooksChanged();
    return newBook;
  }

  async updateBook(id: string, input: BookInput): Promise<Book> {
    const idx = localBooksState.findIndex((b) => b.id === id);
    if (idx === -1) throw new Error('Book not found');
    localBooksState[idx] = {
      ...localBooksState[idx],
      ...input
    };
    notifyBooksChanged();
    return localBooksState[idx];
  }

  async updateBookStatus(
    id: string,
    status: Book['status'],
    unavailableUntil?: string,
    currentOwner?: Book['currentOwner'],
    historyEntry?: BookHistoryEntry
  ): Promise<Book> {
    const idx = localBooksState.findIndex((b) => b.id === id);
    if (idx === -1) throw new Error('Book not found');

    const existingHistory = localBooksState[idx].history || [];
    const updatedHistory = [...existingHistory];

    if (historyEntry) {
      const histIdx = updatedHistory.findIndex((h) => h.loanId === historyEntry.loanId);
      if (histIdx >= 0) {
        updatedHistory[histIdx] = { ...updatedHistory[histIdx], ...historyEntry };
      } else {
        updatedHistory.unshift(historyEntry);
      }
    }

    localBooksState[idx] = {
      ...localBooksState[idx],
      status,
      unavailableUntil,
      currentOwner: currentOwner !== undefined ? currentOwner : localBooksState[idx].currentOwner,
      history: updatedHistory
    };
    notifyBooksChanged();
    return localBooksState[idx];
  }

  async deleteBook(id: string): Promise<void> {
    localBooksState = localBooksState.filter((b) => b.id !== id);
    notifyBooksChanged();
  }
}

export const LibraryApiService: IBookRepository =
  APP_CONFIG.DATA_PROVIDER === 'api'
    ? new FirestoreBookRepository()
    : new LocalBookRepository();
