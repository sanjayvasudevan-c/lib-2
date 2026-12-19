/** Pack text from the API. A manifest url is a path on the API (`/v1/packs/{name}?v=N`); fetch inflates the gzip body. */
import { apiFetch } from '../apiClient';

export const isApiPackUrl = (url: string): boolean => url.startsWith('/v1/packs/');

export function fetchApiPackText(url: string): Promise<string> {
  if (!isApiPackUrl(url)) return Promise.reject(new Error(`bad pack url: ${url}`));
  return apiFetch<string>(url, { as: 'text', timeoutMs: 60000 });
}
