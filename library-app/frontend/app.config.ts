import type { ConfigContext, ExpoConfig } from 'expo/config';

// Expo's config loader transpiles only this file (relative TS imports do not resolve),
// so the tiny env parser is mirrored here. __tests__/appConfig.test.ts asserts it
// stays identical to src/config/devLoginFlag.ts#parseAppEnv.
export function parseAppEnv(raw: string | undefined): 'development' | 'preview' | 'production' {
  if (raw === 'development' || raw === 'preview' || raw === 'production') return raw;
  return 'production';
}

/** Build-time guard: a production build must never ship with dev quick-login on. */
export function assertSafeBuild(env: NodeJS.ProcessEnv): void {
  if (env.EXPO_PUBLIC_TEST_CONSOLE === 'true' && parseAppEnv(env.EXPO_PUBLIC_APP_ENV) === 'production') {
    throw new Error(
      'Refusing to build: the test console (EXPO_PUBLIC_TEST_CONSOLE=true) is enabled while EXPO_PUBLIC_APP_ENV is production or unset.'
    );
  }
  if (env.EXPO_PUBLIC_ALLOW_DEV_QUICK_LOGIN !== 'true') return;
  const appEnv = parseAppEnv(env.EXPO_PUBLIC_APP_ENV);
  if (appEnv === 'production') {
    throw new Error(
      'Refusing to build: dev quick-login (EXPO_PUBLIC_ALLOW_DEV_QUICK_LOGIN=true) is enabled while EXPO_PUBLIC_APP_ENV is production or unset.'
    );
  }
  if (appEnv === 'preview') {
    console.warn('WARNING: dev quick-login is enabled in a preview build.');
  }
}

assertSafeBuild(process.env);

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: 'Library Navigator',
  slug: 'library-navigator',
  version: '1.0.0',
  sdkVersion: '58.0.0',
  orientation: 'portrait',
  userInterfaceStyle: 'light',
  splash: {
    resizeMode: 'contain',
    backgroundColor: '#0f172a'
  },
  ios: {
    supportsTablet: true
  },
  android: {
    adaptiveIcon: {
      backgroundColor: '#0f172a'
    }
  },
  plugins: ['expo-asset', 'expo-notifications']
} as ExpoConfig); // cast: legacy top-level `splash` is kept verbatim from app.json
