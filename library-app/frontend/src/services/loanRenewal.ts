import { ApiError, apiFetch } from './apiClient';

export interface RenewResult {
  dueAt: string;
  dueDate: string;
  renewals: number;
}

const MESSAGES: Record<string, string> = {
  already_renewed: 'This book was already renewed once.',
  overdue: 'Overdue books cannot be renewed. Please return it.',
  requested_by_other: 'Another student has requested this book, so it cannot be renewed.',
  not_active: 'Only books you are currently reading can be renewed.',
  not_your_loan: 'This loan is not yours.',
  not_found: 'Loan not found.',
  no_due_date: 'This loan has no due date to extend.',
  ask_desk: 'This loan cannot be renewed in the app. Please ask the library desk.'
};

export function renewMessage(err: unknown): string {
  if (err instanceof ApiError && err.status !== 0) return MESSAGES[err.code] ?? 'Could not renew right now. Try again later.';
  return 'Could not reach the server. Try again later.';
}

/** Renews through the backend, which enforces every rule. */
export function renewLoan(loanId: string): Promise<RenewResult> {
  return apiFetch<RenewResult>(`/v1/loans/${encodeURIComponent(loanId)}/renew`, { method: 'POST' });
}
