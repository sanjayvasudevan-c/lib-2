/** Cross-platform JWT & refresh token storage (localStorage on web, AsyncStorage on native). */
import { Platform } from 'react-native';

const ACCESS_KEY = 'libnav.accessToken';
const REFRESH_KEY = 'libnav.refreshToken';

let memAccess: string | null = null;
let memRefresh: string | null = null;

function getWebStorage(): Storage | null {
  try {
    if (Platform.OS === 'web' && typeof window !== 'undefined' && window.localStorage) {
      return window.localStorage;
    }
  } catch {
    // ignore
  }
  return null;
}

function getAsyncStorage(): { getItem(k: string): Promise<string | null>; setItem(k: string, v: string): Promise<void>; removeItem(k: string): Promise<void> } | null {
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    return require('@react-native-async-storage/async-storage').default ?? null;
  } catch {
    return null;
  }
}

// On web nothing is cached in memory: every tab shares localStorage, and refresh tokens are single use, so a tab
// holding an old one would get the whole session revoked.
export async function getAccessToken(): Promise<string | null> {
  const ws = getWebStorage();
  if (ws) return ws.getItem(ACCESS_KEY);
  if (memAccess) return memAccess;
  const as = getAsyncStorage();
  if (as) {
    memAccess = await as.getItem(ACCESS_KEY);
    return memAccess;
  }
  return null;
}

export async function getRefreshToken(): Promise<string | null> {
  const ws = getWebStorage();
  if (ws) return ws.getItem(REFRESH_KEY);
  if (memRefresh) return memRefresh;
  const as = getAsyncStorage();
  if (as) {
    memRefresh = await as.getItem(REFRESH_KEY);
    return memRefresh;
  }
  return null;
}

export async function setTokens(accessToken: string, refreshToken: string): Promise<void> {
  memAccess = accessToken;
  memRefresh = refreshToken;
  const ws = getWebStorage();
  if (ws) {
    ws.setItem(ACCESS_KEY, accessToken);
    ws.setItem(REFRESH_KEY, refreshToken);
    return;
  }
  const as = getAsyncStorage();
  if (as) {
    await as.setItem(ACCESS_KEY, accessToken);
    await as.setItem(REFRESH_KEY, refreshToken);
  }
}

export async function clearTokens(): Promise<void> {
  memAccess = null;
  memRefresh = null;
  const ws = getWebStorage();
  if (ws) {
    ws.removeItem(ACCESS_KEY);
    ws.removeItem(REFRESH_KEY);
    return;
  }
  const as = getAsyncStorage();
  if (as) {
    await as.removeItem(ACCESS_KEY);
    await as.removeItem(REFRESH_KEY);
  }
}
