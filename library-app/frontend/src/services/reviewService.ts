import { APP_CONFIG } from '../config/env';
import { LocalReviewRepository, ReviewRepository } from './reviewRepository';

export { reviewKey } from './reviewRepository';
export type { ReviewSummary } from './reviewRepository';

/** Firestore reviews for the live provider, in-memory ones for the mock provider. */
export const ReviewService = APP_CONFIG.DATA_PROVIDER === 'api' ? ReviewRepository : LocalReviewRepository;
