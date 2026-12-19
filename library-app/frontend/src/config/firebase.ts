/**
 * Legacy compatibility shim replacing Firebase config.
 * Hard-coded Firebase credentials and SDK imports have been removed.
 * All data and auth traffic now flows through `services/apiClient.ts` (`config/api.ts`).
 */
export const firebaseConfig = null;
export const firebaseApp = null;
export const analyticsPromise: Promise<null> = Promise.resolve(null);
export const auth: any = { currentUser: null };
export const db: any = null;
