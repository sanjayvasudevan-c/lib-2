/** API-backed pack source replacing Firestore bytes documents and Firebase Storage. */
import { apiFetch } from '../apiClient';
import { API_URL } from '../../config/api';
import { getAccessToken } from '../tokenStore';

export interface ApiPackEntry {
  name: string;
  version: number;
  sha256: string;
  size: number;
  contentType: string;
  updatedAt: string;
}

export interface ApiPackManifest {
  schemaVersion: number;
  updatedAt: string | null;
  packs: Record<string, ApiPackEntry>;
  ambient: Record<string, Omit<ApiPackEntry, 'version'>>;
}

export async function fetchApiManifest(): Promise<ApiPackManifest> {
  return apiFetch<ApiPackManifest>('/v1/packs/manifest');
}

export async function fetchApiPackBytes(name: string): Promise<ArrayBuffer> {
  const token = await getAccessToken();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API_URL}/v1/packs/${encodeURIComponent(name).replace(/%2F/g, '/')}`, { headers });
  if (!res.ok) {
    throw new Error(`pack_fetch_failed:${res.status}`);
  }
  return res.arrayBuffer();
}

export async function fetchApiPackJson<T = unknown>(name: string): Promise<T> {
  return apiFetch<T>(`/v1/packs/${encodeURIComponent(name).replace(/%2F/g, '/')}`);
}
