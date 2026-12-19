import { AuthService } from './authService';

/** The signed-in user's uid; throws the same message the screens already show. */
export function requireUid(): string {
  const uid = AuthService.getCurrentUser()?.uid;
  if (!uid) throw new Error('Please sign in again.');
  return uid;
}
