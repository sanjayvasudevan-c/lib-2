// Edition flag retired after dropping Firebase Spark limits: all features run against the local/deployed backend.
export type Edition = 'free' | 'full';

export function parseEdition(raw: string | undefined): { edition: Edition; error?: string } {
  if (raw === 'free') return { edition: 'free' };
  if (raw === undefined || raw === '' || raw === 'full') return { edition: 'full' };
  return { edition: 'full', error: `Unknown EXPO_PUBLIC_EDITION ${JSON.stringify(raw)}; using full.` };
}

const parsed = parseEdition(process.env.EXPO_PUBLIC_EDITION);
if (parsed.error) console.error(parsed.error);

export const EDITION: Edition = parsed.edition;
export const isFull = (): boolean => EDITION === 'full';
export const isFree = (): boolean => EDITION === 'free';
