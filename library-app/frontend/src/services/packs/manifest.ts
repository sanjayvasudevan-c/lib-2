import { apiFetch } from '../apiClient';

export interface PackEntry {
  v: number;
  url: string;
  sha256: string;
  bytes: number;
  rows: number;
  publishedAt: string;
}
export interface Manifest {
  packs: Record<string, PackEntry>;
}
export interface ManifestSource {
  get(): Promise<Manifest | null>;
}

/** One request: GET /v1/packs/manifest. (The name predates the move to the API.) */
export const firestoreManifestSource: ManifestSource = {
  async get() {
    return apiFetch<Manifest>('/v1/packs/manifest');
  }
};
