export type PushStatus =
  | 'registered'
  | 'unsupported_web'
  | 'unsupported_simulator'
  | 'unsupported_expo_go'
  | 'no_project_id'
  | 'permission_denied'
  | 'error';

export interface PushDeps {
  platform: string;
  isDevice: boolean;
  /** True inside Expo Go, where remote push does not work (an EAS development build is needed). */
  isExpoGo: boolean;
  projectId?: string;
  getPermission(): Promise<'granted' | 'denied' | 'undetermined'>;
  requestPermission(): Promise<'granted' | 'denied' | 'undetermined'>;
  getToken(projectId: string): Promise<string>;
  saveToken(token: string): Promise<void>;
}

/** Asks for permission once and saves the Expo push token on the student's profile. Never throws. */
export async function registerForPush(d: PushDeps): Promise<PushStatus> {
  if (d.platform === 'web') return 'unsupported_web';
  if (!d.isDevice) return 'unsupported_simulator';
  if (d.isExpoGo) return 'unsupported_expo_go';
  if (!d.projectId) return 'no_project_id';
  try {
    let status = await d.getPermission();
    if (status !== 'granted') status = await d.requestPermission();
    if (status !== 'granted') return 'permission_denied';
    await d.saveToken(await d.getToken(d.projectId));
    return 'registered';
  } catch {
    return 'error';
  }
}

/** Keeps the newest tokens, at most 5 (the rules reject more), without duplicates. */
export function mergeTokens(existing: string[], token: string, max = 5): string[] {
  return [...existing.filter((t) => t !== token), token].slice(-max);
}
