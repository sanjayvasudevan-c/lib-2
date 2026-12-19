import { loadReels } from '../reelsRepository';

const pack = (rows: unknown[], schema = 1) => JSON.stringify({ schema, kind: 'reels', rows });

describe('loadReels', () => {
  it('keeps valid rows and drops malformed ones', async () => {
    const cards = await loadReels({
      loadPack: async () => pack([{ id: 'a', type: 'hook', headline: 'h', topics: ['x'] }, { id: 'b', type: 'nope', headline: 'h' }, { type: 'fact' }])
    });
    expect(cards.map((c) => c.id)).toEqual(['a']);
  });
  it('defaults missing topics to an empty list', async () => {
    const [c] = await loadReels({ loadPack: async () => pack([{ id: 'a', type: 'fact', headline: 'h' }]) });
    expect(c.topics).toEqual([]);
  });
  it('rejects an unsupported schema and a missing pack', async () => {
    await expect(loadReels({ loadPack: async () => pack([], 2) })).rejects.toThrow();
    await expect(loadReels({ loadPack: async () => { throw new Error('none'); } })).rejects.toThrow();
  });
});
