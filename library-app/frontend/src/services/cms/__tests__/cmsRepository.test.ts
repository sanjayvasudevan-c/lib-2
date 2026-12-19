const mockFetch = jest.fn();
jest.mock('../../apiClient', () => ({ ...jest.requireActual('../../apiClient'), apiFetch: (...a: unknown[]) => mockFetch(...a) }));

import { ApiError } from '../../apiClient';
import { cmsRepository } from '../cmsRepository';

const actor = { uid: 'u1' };
const missing = () => Promise.reject(new ApiError(404, 'not_found'));
const sent = (i: number) => {
  const [path, init] = mockFetch.mock.calls[i];
  return { path, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(init.body) : undefined };
};

beforeEach(() => mockFetch.mockReset());

describe('cmsRepository', () => {
  it('creates with the natural key as id and never sends server-owned fields', async () => {
    mockFetch.mockImplementation((_p: string, init?: { method?: string }) => (init?.method === 'POST' ? Promise.resolve({ id: 'linux' }) : missing()));
    await cmsRepository.saveDraft('topic', null, { slug: 'linux', name: 'Linux', status: 'published', version: 9 }, actor);
    expect(sent(0).path).toBe('/v1/cms/topics/linux');
    expect(sent(1)).toEqual({ path: '/v1/cms/topics', method: 'POST', body: { id: 'linux', slug: 'linux', name: 'Linux' } });
  });

  it('posts carry their kind and let the server pick the id', async () => {
    mockFetch.mockResolvedValue({ id: 'auto1' });
    await cmsRepository.saveDraft('article', null, { title: 'A' }, actor);
    expect(sent(0)).toEqual({ path: '/v1/cms/posts', method: 'POST', body: { title: 'A', kind: 'article' } });
  });

  it('updates an existing doc with PUT, without status or version', async () => {
    mockFetch.mockResolvedValue({ id: 'tech' });
    await cmsRepository.saveDraft('club', 'tech', { slug: 'tech', name: 'Tech 2', status: 'draft', version: 0, publishedAt: 'X' }, actor);
    expect(sent(1)).toEqual({ path: '/v1/cms/clubs/tech', method: 'PUT', body: { slug: 'tech', name: 'Tech 2' } });
  });

  it('pages 50 at most with the cursor, status and kind filters', async () => {
    mockFetch.mockResolvedValue({ items: [], next: null });
    await cmsRepository.listPage('article', { status: 'draft', after: 'c 1', limit: 500 });
    expect(sent(0).path).toBe('/v1/cms/posts?kind=article&status=draft&after=c%201&limit=50');
  });

  it('counts per status, deletes drafts, treats a missing doc and an empty config as null', async () => {
    mockFetch.mockResolvedValue({ draft: 2, published: 1, needs_review: 1 });
    expect(await cmsRepository.counts('reel')).toEqual({ draft: 2, published: 1, needs_review: 1 });
    await cmsRepository.deleteDraft('reel', 'a');
    expect(sent(1)).toMatchObject({ path: '/v1/cms/reels/a', method: 'DELETE' });
    mockFetch.mockImplementation(missing);
    expect(await cmsRepository.getDoc('reel', 'a')).toBeNull();
    mockFetch.mockResolvedValue({});
    expect(await cmsRepository.loadConfig()).toBeNull();
  });
});
