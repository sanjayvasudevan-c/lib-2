const mockFetch = jest.fn();
jest.mock('../../apiClient', () => ({ apiFetch: (...a: unknown[]) => mockFetch(...a) }));

import { fetchPackText } from '../../catalogRepository';
import { fetchApiPackText, isApiPackUrl } from '../apiPackSource';

describe('API pack urls', () => {
  it('recognises them', () => {
    expect(isApiPackUrl('/v1/packs/catalog?v=12')).toBe(true);
    expect(isApiPackUrl('https://x/y')).toBe(false);
  });
  it('reads an API path through apiFetch as text', async () => {
    mockFetch.mockResolvedValue('plain');
    await expect(fetchPackText('/v1/packs/hub?v=1')).resolves.toBe('plain');
    expect(mockFetch).toHaveBeenCalledWith('/v1/packs/hub?v=1', expect.objectContaining({ as: 'text' }));
    await expect(fetchApiPackText('/v1/admin/x')).rejects.toThrow(/bad pack url/);
  });
  it('leaves http urls to fetch', async () => {
    mockFetch.mockClear();
    const f = jest.spyOn(globalThis as any, 'fetch').mockResolvedValue({ ok: true, text: async () => 'web' } as any);
    await expect(fetchPackText('https://example.invalid/p.json')).resolves.toBe('web');
    expect(mockFetch).not.toHaveBeenCalled();
    f.mockRestore();
  });
});
