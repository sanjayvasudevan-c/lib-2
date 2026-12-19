import { apiFetch } from '../apiClient';
import { apiGet } from '../api.helpers';

/** `url` is an https address or a path on the API (`/v1/packs/ambient/<file>`), which needs the session token. */
export interface AmbientTrack { id: string; label?: string; url?: string; path?: string }

let cache: AmbientTrack[] | null = null;

/** The registered loops (config/ambient, one read on the first unmute, then kept for the app run). */
export async function loadAmbientTracks(): Promise<AmbientTrack[]> {
  if (cache) return cache;
  const tracks = (await apiGet<{ tracks?: AmbientTrack[] }>('/v1/config/ambient')).tracks ?? [];
  cache = tracks.filter((t) => t && typeof t.id === 'string');
  return cache;
}

/** Turns clip bytes into a playable uri: a cache file on native, a Blob URL on web. Injectable for tests. */
export interface ClipSink {
  /** A uri if this clip is already cached on the device (then no read is needed). */
  cached(id: string): string | null;
  save(id: string, bytes: Uint8Array, contentType: string): string;
}

const SAFE_ID = /^[A-Za-z0-9_-]+$/;

export function defaultClipSink(): ClipSink {
  const { Platform } = require('react-native') as typeof import('react-native');
  if (Platform.OS === 'web') {
    const urls = new Map<string, string>();
    return {
      cached: (id) => urls.get(id) ?? null,
      save(id, bytes, contentType) {
        const url = URL.createObjectURL(new Blob([bytes as BlobPart], { type: contentType }));
        urls.set(id, url);
        return url;
      }
    };
  }
  const { File, Paths } = require('expo-file-system') as typeof import('expo-file-system');
  const file = (id: string) => new File(Paths.cache, `ambient-${id}.m4a`);
  return {
    cached(id) {
      const f = file(id);
      return f.exists ? f.uri : null;
    },
    save(id, bytes) {
      const f = file(id);
      if (!f.exists) f.create();
      f.write(bytes);
      return f.uri;
    }
  };
}

/** Downloads an API clip on the first unmute; the file (or Blob URL) is reused after that. */
export async function resolveClip(track: AmbientTrack, sink: ClipSink = defaultClipSink()): Promise<string | null> {
  if (!SAFE_ID.test(track.id) || !track.url?.startsWith('/v1/packs/ambient/')) return null;
  const hit = sink.cached(track.id);
  if (hit) return hit;
  const bytes = await apiFetch<Uint8Array>(track.url, { as: 'bytes', timeoutMs: 30000 });
  return sink.save(track.id, bytes, 'audio/mp4');
}

/** Registered track id to a playable source (https URL as is; API clips become a local file or Blob URL). */
export async function resolveAmbientSource(trackId: string, sink?: ClipSink): Promise<string | null> {
  try {
    const t = (await loadAmbientTracks()).find((x) => x.id === trackId) ?? null;
    if (!t?.url) return null;
    return t.url.startsWith('/') ? await resolveClip(t, sink) : t.url;
  } catch {
    return null;
  }
}
export function resetAmbientForTests(): void {
  cache = null;
}
