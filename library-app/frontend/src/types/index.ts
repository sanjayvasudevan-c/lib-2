import type { Suggestion } from '../services/shelf/types';
export type BookStatus = 'on_shelf' | 'borrowed' | 'return_pending';

export interface BookOwner {
  studentId: string;
  studentName: string;
  borrowedDate: string;
  dueDate: string;
  loanId: string;
}

export interface BookHistoryEntry {
  loanId: string;
  studentId: string;
  studentName: string;
  borrowedDate: string;
  dueDate: string;
  returnedDate?: string;
  returnApprovedBy?: string;
}

export interface BookReview {
  id: string;
  studentId: string;
  studentName: string;
  rating: number; // 1..5
  comment: string;
  createdAt: string;
  moderationStatus?: 'pending' | 'approved' | 'flagged';
}

/** Physical location of a copy (V3 fills this; V2 copies carry only the section default in shelfId/row). */
export interface Slot {
  shelfId: string;
  bay: number;
  row: number;
}

export interface Book {
  id: string; // Primary Key barcode, e.g. LIB1:ACC-19903 (legacy demo ids: LIB1:CS01-1)
  accNo?: number;
  titleId?: string;
  resourceType?: 'issuable' | 'reference';
  /** availability/{availDept} document key (slug of the title's primary department). */
  availDept?: string;
  department?: string;
  callNo?: string;
  loc?: (Slot & { confirmedAt?: string; confirmedBy?: string; source?: 'seed' | 'suggest' | 'override' | 'audit' | 'manual' }) | null;
  lastSeenAt?: string;
  dataFlags?: string[];
  title: string;
  author: string;
  category: string;
  shelfId: string;
  row: number;
  status: BookStatus;
  description?: string;
  unavailableUntil?: string; // e.g. "Dec 09, 2026"
  currentOwner?: BookOwner | null;
  history?: BookHistoryEntry[];
  ratings?: BookReview[];
  averageRating?: number;
  ratingsCount?: number;
}

export interface BookInput {
  title: string;
  author: string;
  category: string;
  shelfId: string;
  row: number;
  description?: string;
  /** Bay the shelf-memory allocator (or the librarian) chose; optional for legacy callers. */
  bay?: number;
  /** When present the copy is created and placed in ONE transaction (API only). */
  placement?: { slot: Slot; suggestion?: Suggestion | null; note?: string };
}

export interface ActiveRequest {
  id: string; // e.g. "REQ-1001"
  type: 'borrow' | 'return';
  bookId: string;
  bookTitle: string;
  bookAuthor: string;
  category: string;
  shelfId: string;
  studentId: string;
  /** Account uid of the requesting student; the server keys student access on this. Absent on legacy docs. */
  studentUid?: string;
  studentName: string;
  requestDate: string;
  status: 'pending' | 'approved' | 'rejected';
  loanId?: string;
  dueDate?: string;
}

export interface StudentLoan {
  loanId: string; // e.g. "LOAN-5001"
  requestId: string;
  bookId: string;
  bookTitle: string;
  bookAuthor: string;
  category: string;
  shelfId: string;
  studentId: string;
  /** Account uid of the borrower; the server keys student access on this. Absent on legacy docs. */
  studentUid?: string;
  studentName: string;
  issueDate: string;
  dueDate: string;
  status: 'active' | 'return_pending' | 'returned';
  returnedDate?: string;
  returnApprovedBy?: string;
  lateFeePerDay?: string;
  /** Due date as YYYY-MM-DD (set on approval; older loans only have the display string `dueDate`). */
  dueAt?: string;
  /** Renewals used so far (the server allows one). */
  renewals?: number;
  /** Last write time (ISO, set by the server). Absent on older loans. */
  updatedAt?: unknown;
}

export interface Category {
  id: string;
  name: string;
  color: string;
  shelfId: string;
  aisle?: string;
  description?: string;
}

export interface ShelfItem {
  id: string;
  type: 'shelf' | 'wall' | 'special' | 'desk';
  shelfId?: string;
  category?: string;
  aisle?: string;
  x: number;
  z: number;
  w: number;
  d: number;
  h: number;
  rot?: number;
  facing?: 'north' | 'south' | 'east' | 'west';
  title: string;
  color?: string;
  maxBooks?: number;
}

export interface LayoutConfig {
  version: number;
  maxShelves: number;
  maxBooksPerShelf: number;
  floor: {
    id: string;
    w: number;
    d: number;
  };
  entrance: {
    x: number;
    z: number;
  };
  items: ShelfItem[];
}

// Backwards-compatibility aliases for legacy imports
export type LendingRequest = ActiveRequest;
export type BillReceipt = StudentLoan;

// ----------------------------------------------------------------------------
// Authentication & User Session Models (mirrors the API user)
// ----------------------------------------------------------------------------
export type UserRole = 'student' | 'admin' | 'editor' | 'club_owner';

export interface UserProfile {
  uid: string;
  email: string;
  name: string;
  studentId: string; // Student roll/campus ID or Staff ID (e.g. STU-9921)
  department: string;
  role: UserRole;
  /** Club a club_owner may edit; from `/v1/auth/me`, never stored. */
  clubId?: string;
  createdAt: string;
}

export interface RegisterInput {
  email: string;
  password: string;
  name: string;
  studentId?: string;
  department: string;
  role?: UserRole;
}

// ----------------------------------------------------------------------------
// Modular Repository Contracts (Local Mock Adapter <-> API Adapter)
// ----------------------------------------------------------------------------
export interface IAuthRepository {
  getCurrentUser(): UserProfile | null;
  subscribe(listener: (user: UserProfile | null) => void): () => void;
  signInWithEmail(email: string, password: string): Promise<UserProfile>;
  registerWithEmail(input: RegisterInput): Promise<UserProfile>;
  signOut(): Promise<void>;
  switchRoleForDev?(role: UserRole): Promise<UserProfile | null>;
}

export interface BookPageQuery {
  shelfId?: string;
  department?: string;
  /** At most 30 are used (server limit). */
  titleIds?: string[];
  accFrom?: number;
  accTo?: number;
  /** 1..50 (clamped). */
  limit?: number;
  /** Cursor: the `accNo` of the last item of the previous page. */
  after?: number | null;
}

export interface Page<T> {
  items: T[];
  /** Pass as `after` for the next page; null when there are no more. */
  next: number | null;
}

export interface IBookRepository {
  /** Fires after this device changes copies (add, edit, delete, status, lending). Not a remote feed. */
  subscribeToBookChanges(listener: () => void): () => void;
  getLayout(): Promise<LayoutConfig>;
  getCategories(): Promise<Category[]>;
  getBooksPage(q: BookPageQuery): Promise<Page<Book>>;
  /** Up to 30 ids per call; unknown ids are skipped. */
  getBooksByIds(ids: string[]): Promise<Book[]>;
  getBookCounts(): Promise<{ borrowed: number; returnPending: number }>;
  /** Accepts LIB1:ACC-n, ACC-n, n and demo ids; one document read. */
  getBookById(id: string): Promise<Book | null>;
  addBook(input: BookInput): Promise<Book>;
  updateBook(id: string, input: BookInput): Promise<Book>;
  updateBookStatus(
    id: string,
    status: Book['status'],
    unavailableUntil?: string,
    currentOwner?: Book['currentOwner'],
    historyEntry?: BookHistoryEntry
  ): Promise<Book>;
  deleteBook(id: string): Promise<void>;
}

export interface ILendingRepository {
  subscribe(listener: () => void): () => void;
  submitBorrowRequest(book: Book, studentId?: string, studentName?: string): Promise<ActiveRequest>;
  approveBorrowRequest(requestId: string): Promise<StudentLoan | null>;
  declineBorrowRequest(requestId: string): Promise<boolean>;
  submitReturnRequest(loanId: string): Promise<ActiveRequest | null>;
  confirmReturnRequest(requestId: string, adminName?: string): Promise<boolean>;
  declineReturnRequest(requestId: string): Promise<boolean>;
  getUserActiveLoans(studentId?: string): Promise<StudentLoan[]>;
  getUserPendingReturns(studentId?: string): Promise<StudentLoan[]>;
  getUserBorrowingHistory(studentId?: string): Promise<StudentLoan[]>;
  getUserPendingBorrowRequests(studentId?: string): Promise<ActiveRequest[]>;
  getRequestForBook(bookId: string): Promise<ActiveRequest | null>;
  getPendingBorrowRequests(): Promise<ActiveRequest[]>;
  getPendingReturnRequests(): Promise<ActiveRequest[]>;
  getAllActiveRequests(): Promise<ActiveRequest[]>;
}


