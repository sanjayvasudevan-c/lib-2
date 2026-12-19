import {
  countDone, customStageError, decodeRoadmap, decodeRoadmapsPack, getProgress, loadRoadmaps, mergeStages, resetRoadmapsForTests, setStageStatus,
  stageTitleIds
} from '../roadmapRepository';

const mockFetch = jest.fn();
jest.mock('../apiClient', () => ({ apiFetch: (...a: unknown[]) => mockFetch(...a) }));

const stage = (id: string, extra: Record<string, unknown> = {}) => ({ id, title: id.toUpperCase(), topics: ['t'], coverage: 'good', ...extra });
const pack = (rows: unknown[]) => JSON.stringify({ schema: 1, rows });

beforeEach(() => { jest.clearAllMocks(); resetRoadmapsForTests(); });

describe('decode', () => {
  it('decodes rows defensively: id falls back to slug, unknown coverage becomes none, http links are dropped', () => {
    const r = decodeRoadmap({ slug: 'devops', title: 'DevOps', isMock: true, sample: true, stages: [
      stage('a', { coverage: 'weird', freeResources: [{ label: 'ok', url: 'https://x.org' }, { label: 'bad', url: 'http://x.org' }] }), { id: 5 }
    ] })!;
    expect(r.id).toBe('devops');
    expect(r.sample).toBe(true);
    expect(r.stages).toHaveLength(1);
    expect(r.stages[0].coverage).toBe('none');
    expect(r.stages[0].freeResources).toEqual([{ label: 'ok', url: 'https://x.org' }]);
  });
  it('drops rows without title or stages and rejects an unsupported pack', () => {
    expect(decodeRoadmap({ id: 'x', stages: [] })).toBeNull();
    expect(decodeRoadmapsPack(pack([{ id: 'x', title: 'X', stages: [] }, { nope: 1 }]))).toHaveLength(1);
    expect(() => decodeRoadmapsPack(JSON.stringify({ schema: 2, rows: [] }))).toThrow();
  });
  it('loads the pack once and does not cache a failure', async () => {
    const ok = jest.fn().mockResolvedValue(pack([{ id: 'x', title: 'X', stages: [] }]));
    await loadRoadmaps({ loadPack: ok });
    await loadRoadmaps({ loadPack: ok });
    expect(ok).toHaveBeenCalledTimes(1);
    resetRoadmapsForTests();
    await expect(loadRoadmaps({ loadPack: () => Promise.reject(new Error('x')) })).rejects.toThrow();
    await expect(loadRoadmaps({ loadPack: ok })).resolves.toHaveLength(1);
  });
});

describe('stage helpers', () => {
  const lib = ['a', 'b'].map((id) => decodeRoadmap({ id: 'r', title: 'R', stages: [stage(id)] })!.stages[0]);
  const c = (id: string, afterStageId: string | null) => ({ id, title: id, afterStageId, topics: [], suggestedTitleIds: [], coverage: 'none' as const, freeResources: [] });
  it('places custom stages after their stage, unknown anchors and null at the end', () => {
    const rows = mergeStages(lib, [c('c1', 'a'), c('c2', null), c('c3', 'gone')]);
    expect(rows.map((r) => r.id)).toEqual(['a', 'c1', 'b', 'c3', 'c2']);
    expect(rows.filter((r) => r.custom).map((r) => r.id)).toEqual(['c1', 'c3', 'c2']);
  });
  it('lists pinned titles first without repeats and counts done stages', () => {
    expect(stageTitleIds({ pinnedTitleIds: ['T2', 'T1'], suggestedTitleIds: ['T1', 'T3'] })).toEqual(['T2', 'T1', 'T3']);
    expect(countDone([{ id: 'a' }, { id: 'b' }], { a: 'done', b: 'doing' })).toEqual({ done: 1, total: 2 });
  });
  it('maps API error codes to text', () => {
    expect(customStageError({ code: 'custom_stage_limit' })).toMatch(/at most 5/);
    expect(customStageError(new Error('x'))).toMatch(/Could not add/);
  });
});

describe('progress', () => {
  it('reads status and custom stages of one roadmap from users/{uid}/private/roadmapProgress', async () => {
    mockFetch.mockResolvedValue({ roadmaps: { r: { progress: { a: 'done', b: 'weird' }, custom: [{ id: 'c1', title: 'Mine', afterStageId: 'a', coverage: 'thin', suggestedTitleIds: ['T1'] }, { nope: 1 }] }, other: {} } });
    const p = await getProgress('r');
    expect(mockFetch).toHaveBeenCalledWith('/v1/users/me/private/roadmapProgress');
    expect(p.status).toEqual({ a: 'done' });
    expect(p.custom).toHaveLength(1);
    expect(p.custom[0]).toMatchObject({ id: 'c1', afterStageId: 'a', coverage: 'thin', suggestedTitleIds: ['T1'] });
  });
  it('returns empty progress when the doc is missing', async () => {
    mockFetch.mockResolvedValue({});
    expect(await getProgress('r')).toEqual({ status: {}, custom: [] });
  });
  it('merge-writes only the one stage status (never the server-written custom list)', async () => {
    mockFetch.mockResolvedValue({});
    await setStageStatus('r', 'a', 'done', new Date('2026-01-01T00:00:00Z'));
    const [path, init] = mockFetch.mock.calls[0];
    expect(path).toBe('/v1/users/me/private/roadmapProgress?merge=true');
    expect(init.method).toBe('PUT');
    expect(JSON.parse(init.body)).toEqual({ roadmaps: { r: { progress: { a: 'done' }, lastActiveAt: '2026-01-01T00:00:00.000Z' } } });
  });
});
