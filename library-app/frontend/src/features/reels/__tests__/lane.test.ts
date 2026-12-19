import fs from 'fs';
import path from 'path';
import { LANE } from '../../explore/lanes/v7';
import { V7_ROWS } from '../../console/registry/v7';
import { KINDS_V7 } from '../../../services/search/kinds/v7';

describe('lane V7 wiring', () => {
  it('the Reels route is a lazy screen, not the placeholder and not a static import', () => {
    const src = fs.readFileSync(path.join(__dirname, '..', '..', 'explore', 'lanes', 'v7.ts'), 'utf8');
    expect(src).toMatch(/React\.lazy\(\(\) => import\('\.\.\/\.\.\/reels\/ReelsScreen'\)/);
    expect(src).not.toMatch(/placeholder/);
    expect(src).not.toMatch(/^import .*ReelsScreen/m);
    expect(LANE.rows.map((r) => r.key)).toEqual(['reels']);
    expect(Object.keys(LANE.routes)).toEqual(['reels']);
  });

  it('the console row points at the route and is no longer "not built"', () => {
    const row = V7_ROWS.find((r) => r.target === 'explore:reels');
    expect(row?.status).toBe('built');
  });

  it('a reel search result opens the Reels route', () => {
    expect(KINDS_V7.map((k) => k.kind)).toEqual(['reel']);
    expect(KINDS_V7[0].open({ kind: 'reel', id: 'r1', title: 't', text: 't', topics: [] })).toEqual({ route: 'reels', params: { reelId: 'r1' } });
  });
});
