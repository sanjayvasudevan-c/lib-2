import { Book, BookReview } from '../types';
import { apiGet, apiPut, qs, seg } from './api.helpers';
import { requireUid } from './session';

const REVIEW_LIMIT = 50;

/** Reviews belong to the title; legacy demo copies without a titleId review under their own id. */
export function reviewKey(book: Pick<Book, 'id' | 'titleId'>): string {
  return book.titleId ?? book.id;
}

function toReview(uid: string, d: Record<string, any>): BookReview {
  return {
    id: uid,
    studentId: d.studentId ?? uid,
    studentName: d.studentName ?? 'Student',
    rating: d.rating,
    comment: d.comment ?? '',
    createdAt: d.createdAt ?? '',
    moderationStatus: 'approved'
  };
}

export interface ReviewSummary {
  reviews: BookReview[];
  averageRating: number;
  ratingsCount: number;
}

const base = (titleKey: string) => `/v1/titles/${seg(titleKey)}/reviews`;

/**
 * One review per student per title (so copy 1 and copy 2 share it).
 * The average is computed from up to 50 visible reviews.
 */
export const ReviewRepository = {
  async getReviews(titleKey: string, max = REVIEW_LIMIT): Promise<ReviewSummary> {
    const rows = await apiGet<Record<string, any>[]>(`${base(titleKey)}${qs({ limit: Math.min(max, REVIEW_LIMIT) })}`);
    const reviews = rows.map((d) => toReview(d.uid, d)).sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    const sum = reviews.reduce((n, r) => n + r.rating, 0);
    return {
      reviews,
      ratingsCount: reviews.length,
      averageRating: reviews.length ? Number((sum / reviews.length).toFixed(1)) : 0
    };
  },

  async getMyReview(titleKey: string): Promise<BookReview | null> {
    const uid = requireUid();
    const d = await apiGet<Record<string, any> | null>(`${base(titleKey)}/me`);
    return d ? toReview(uid, d) : null;
  },

  /** The server takes the author from the session, so `studentId` and `studentName` are not sent. */
  async upsertMyReview(
    titleKey: string,
    input: { studentId: string; studentName: string; rating: number; comment: string }
  ): Promise<BookReview> {
    const uid = requireUid();
    const rating = Math.min(5, Math.max(1, Math.round(input.rating)));
    const comment = input.comment.trim().slice(0, 1000);
    return toReview(uid, await apiPut<Record<string, any>>(`${base(titleKey)}/me`, { rating, comment }));
  },

  async getMyReviews(): Promise<{ titleKey: string; review: BookReview }[]> {
    const uid = requireUid();
    const rows = await apiGet<Record<string, any>[]>('/v1/reviews/mine');
    return rows
      .map((d) => ({ titleKey: String(d.titleId), review: toReview(uid, d) }))
      .sort((a, b) => b.review.createdAt.localeCompare(a.review.createdAt));
  }
};

/** In-memory reviews for the local mock data provider (no server). */
const localReviews = new Map<string, BookReview>(); // `${titleKey}|${uid}`
const LOCAL_UID = 'local-user';
export const LocalReviewRepository: typeof ReviewRepository = {
  async getReviews(titleKey) {
    const reviews = [...localReviews.entries()].filter(([k]) => k.startsWith(`${titleKey}|`)).map(([, v]) => v);
    const sum = reviews.reduce((n, r) => n + r.rating, 0);
    return { reviews, ratingsCount: reviews.length, averageRating: reviews.length ? Number((sum / reviews.length).toFixed(1)) : 0 };
  },
  async getMyReview(titleKey) {
    return localReviews.get(`${titleKey}|${LOCAL_UID}`) ?? null;
  },
  async upsertMyReview(titleKey, input) {
    const prev = localReviews.get(`${titleKey}|${LOCAL_UID}`);
    const review: BookReview = {
      id: LOCAL_UID,
      studentId: input.studentId,
      studentName: input.studentName,
      rating: Math.min(5, Math.max(1, Math.round(input.rating))),
      comment: input.comment.trim(),
      createdAt: prev?.createdAt ?? new Date().toISOString(),
      moderationStatus: 'approved'
    };
    localReviews.set(`${titleKey}|${LOCAL_UID}`, review);
    return review;
  },
  async getMyReviews() {
    return [...localReviews.entries()]
      .filter(([k]) => k.endsWith(`|${LOCAL_UID}`))
      .map(([k, review]) => ({ titleKey: k.split('|')[0], review }));
  }
};
