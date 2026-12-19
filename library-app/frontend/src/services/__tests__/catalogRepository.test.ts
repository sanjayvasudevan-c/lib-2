import { decodeCatalogPack, loadCatalog, resetCatalogForTests } from '../catalogRepository';
import { memoryPackStore } from '../packs/packStore';
import { sha256Hex } from '../packs/sha256';
import { getAvailability, invalidateAvailability } from '../availabilityRepository';

const mockManifest = { get: jest.fn() };
jest.mock('../packs/manifest', () => ({ get firestoreManifestSource() { return mockManifest; } }));
jest.mock('../../config/env', () => ({ APP_CONFIG: { DATA_PROVIDER: 'api' } }));

const COLS = ['id', 'title', 'authors', 'year', 'depts', 'callNo', 'copies', 'issuable', 'hasContent', 'acc0', 'sec'];
const pack = {
  schema: 1,
  depts: ['CSE', 'ECE', 'Mech'],
  sections: ['SH-CS-1', 'SH-EC-1', 'SH-ME-1'],
  cols: COLS,
  rows: [
    ['T1', 'Introduction to Algorithms', 'Cormen T; Leiserson C', 2009, [0], '005.1 COR', 4, 4, 1, 10, 0],
    ['T2', 'Heat and Mass Transfer', 'Kothandaraman C P', 2018, [2], null, 190, 190, 0, 100, 2],
    ['T3', 'Digital Circuits', 'Morris Mano', null, [1, 0], '621.38', 2, 1, 0, 300, 1],
    ['T4', 'Algorithms Unlocked', 'Cormen T', 2013, [0], null, 1, 1, 0, 400, -1],
    ['T5', 'Operating System Concepts', 'Silberschatz', 2012, [0], '005.43', 3, 3, 1, 500, 0],
    ['T6', 'Analog Electronics', 'Razavi', 2015, [1], null, 2, 2, 0, 600, 1]
  ]
};
const text = JSON.stringify(pack);

describe('decodeCatalogPack', () => {
  const c = decodeCatalogPack(text);
  it('indexes titles', () => {
    expect(c.total).toBe(6);
    expect(c.copyTotal).toBe(4 + 190 + 2 + 1 + 3 + 2);
    expect(c.getTitle('T3')).toMatchObject({ departments: ['ECE', 'CSE'], section: 'SH-EC-1', year: undefined, callNo: '621.38' });
    expect(c.getTitle('T4')?.section).toBe('SH-REF-1');
    expect(c.getTitle('T2')?.authors).toEqual(['Kothandaraman C P']);
    expect(c.availDeptOf(c.getTitle('T3')!)).toBe('ece');
  });
  it('searches ranked, limited and by department', () => {
    expect(c.search('algo').map((t) => t.id)).toEqual(['T4', 'T1']);
    expect(c.search('cormen').length).toBe(2);
    expect(c.search('heat transfer')[0].id).toBe('T2');
    expect(c.search('zzzz')).toEqual([]);
    expect(c.search('', { limit: 3 })).toHaveLength(3);
    expect(c.search('', { dept: 'ECE' }).map((t) => t.id).sort()).toEqual(['T3', 'T6']);
    expect(c.search('621').map((t) => t.id)).toEqual(['T3']);
  });
  it('decodes packs published before V4 (no topics column) as empty topics', () => {
    expect(c.getTitle('T1')?.topics).toEqual([]);
    expect(c.getTitle('T4')?.topics).toEqual([]);
  });
  it('decodes the V4 topics column (indices into the pack topic list), schema still 1', () => {
    const v4 = {
      ...pack,
      topics: ['calculus', 'operating-systems'],
      cols: [...COLS, 'topics'],
      rows: pack.rows.map((r, i) => [...r, i === 0 ? [0, 1] : i === 4 ? [1] : []])
    };
    const d = decodeCatalogPack(JSON.stringify(v4));
    expect(d.getTitle('T1')?.topics).toEqual(['calculus', 'operating-systems']);
    expect(d.getTitle('T5')?.topics).toEqual(['operating-systems']);
    expect(d.getTitle('T2')?.topics).toEqual([]);
    expect(d.search('algo').map((t) => t.id)).toEqual(['T4', 'T1']);
  });
  it('rejects an unknown schema', () => {
    expect(() => decodeCatalogPack(JSON.stringify({ ...pack, schema: 2 }))).toThrow(/schema/);
  });
});

describe('loadCatalog', () => {
  beforeEach(() => {
    resetCatalogForTests();
    mockManifest.get.mockReset();
  });
  const entry = (body: string) => ({
    packs: { catalog: { v: 1, url: 'u', sha256: sha256Hex(body), bytes: Buffer.byteLength(body), rows: 6, publishedAt: 't' } }
  });

  it('downloads the pack once and memoises the index', async () => {
    mockManifest.get.mockResolvedValue(entry(text));
    const fetchText = jest.fn(async () => text);
    const store = memoryPackStore();
    const a = await loadCatalog({ store, fetchText });
    const b = await loadCatalog({ store, fetchText });
    expect(a).toBe(b);
    expect(fetchText).toHaveBeenCalledTimes(1);
    expect(mockManifest.get).toHaveBeenCalledTimes(1);
  });

  it('drops an unreadable cached pack and downloads again', async () => {
    mockManifest.get.mockResolvedValue(entry(text));
    const store = memoryPackStore();
    await store.write('catalog', 1, '{not json');
    const fetchText = jest.fn(async () => text);
    const c = await loadCatalog({ store, fetchText });
    expect(c.total).toBe(6);
    expect(fetchText).toHaveBeenCalledTimes(1);
  });
});

describe('getAvailability memo', () => {
  beforeEach(() => invalidateAvailability());
  it('reads once per department per 2 minutes', async () => {
    const read = jest.fn(async () => ({ counts: { T1: 2 }, backOn: {} }));
    await getAvailability('cse', 1_000, read);
    await getAvailability('cse', 60_000, read);
    expect(read).toHaveBeenCalledTimes(1);
    await getAvailability('cse', 1_000 + 121_000, read);
    expect(read).toHaveBeenCalledTimes(2);
    await getAvailability('ece', 1_000, read);
    expect(read).toHaveBeenCalledTimes(3);
  });
  it('invalidate forces a read', async () => {
    const read = jest.fn(async () => ({ counts: {}, backOn: {} }));
    await getAvailability('cse', 1, read);
    invalidateAvailability('cse');
    await getAvailability('cse', 2, read);
    expect(read).toHaveBeenCalledTimes(2);
  });
});
