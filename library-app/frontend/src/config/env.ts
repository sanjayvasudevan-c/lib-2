// Frontend Configuration & Environment Extension
import { parseAppEnv, resolveDevQuickLogin } from './devLoginFlag';
import { resolveTestConsole } from './testConsoleFlag';

// Expo inlines only literal `process.env.EXPO_PUBLIC_X` accesses; do not use dynamic lookup.
const APP_ENV = parseAppEnv(process.env.EXPO_PUBLIC_APP_ENV);
const devLogin = resolveDevQuickLogin({
  flag: process.env.EXPO_PUBLIC_ALLOW_DEV_QUICK_LOGIN,
  appEnv: APP_ENV,
  isDev: typeof __DEV__ !== 'undefined' && __DEV__
});
if (devLogin.error) console.error(devLogin.error);
if (devLogin.warning) console.warn(devLogin.warning);
const testConsole = resolveTestConsole({
  flag: process.env.EXPO_PUBLIC_TEST_CONSOLE,
  appEnv: APP_ENV,
  isDev: typeof __DEV__ !== 'undefined' && __DEV__
});
if (testConsole.error) console.error(testConsole.error);

export type DataProviderType = 'mock' | 'api';

export const APP_CONFIG = {
  // 'api' = the FastAPI backend; 'mock' = bundled JSON and memory (tests)
  DATA_PROVIDER: 'api' as DataProviderType,
  APP_ENV,
  // Quick demo account switches; only ever true in a development build running under __DEV__
  ALLOW_DEV_QUICK_LOGIN: devLogin.enabled,
  // Dev-only test console (entry button, admin row). Same fail-closed rules as dev quick-login.
  TEST_CONSOLE: testConsole.enabled,
  COLLEGE_DOMAIN: process.env.EXPO_PUBLIC_COLLEGE_DOMAIN || '',
  DEFAULT_MAX_SHELVES: 10,
  DEFAULT_MAX_BOOKS_PER_SHELF: 50,
  INITIAL_CATEGORIES: [
    "Computer Science",
    "Electronics",
    "Physics",
    "Mechanical Engineering",
    "Civil Engineering"
  ]
};
