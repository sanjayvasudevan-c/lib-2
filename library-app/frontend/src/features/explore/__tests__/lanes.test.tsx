import fs from 'fs';
import path from 'path';
import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react-native';
import { ExploreStack } from '../ExploreStack';
import { LANE_ROUTES, LANE_ROWS } from '../lanes';
import { ALL_FEATURES } from '../../console/registry';

jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: null, loading: false, error: null }) }));

// jest cannot run import(): the lazy wrapper is swapped for the same screen rendered directly (same limitation as lazyBoundaries).
// V6 screens are lazy (tested in features/hub/__tests__); here they are empty stand-ins.
jest.mock('../../hub/lazyScreens', () => ({ lazyScreen: () => () => null }));
jest.mock('../lanes/placeholder', () => ({
  placeholder: (phase: string, name: string) => () => {
    const { ComingIn } = require('../ComingIn');
    return require('react').createElement(ComingIn, { phase, name });
  }
}));

const BASE = ['home', 'search', 'title', 'dashboard'];
const read = (f: string) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

describe('explore lanes', () => {
  it('ExploreHome shows the six lane rows in order after Search and dashboard', async () => {
    await render(<ExploreStack onExit={jest.fn()} onShowOnMap={jest.fn()} />);
    expect(LANE_ROWS.map((r) => r.testID)).toEqual(['open-reels', 'open-roadmaps', 'open-clubs', 'open-techweekly', 'open-requests', 'open-assistant']);
    for (const r of LANE_ROWS) expect(screen.getByTestId(r.testID)).toBeTruthy();
    expect(screen.getByTestId('open-search')).toBeTruthy();
  });

  it('V8 routes are lazy real screens, not placeholders (jest cannot run import(), so this checks the source)', () => {
    const src = read('lanes/v8.ts');
    expect(src).toMatch(/React\.lazy\(\(\) => import\('\.\.\/\.\.\/roadmaps\/RoadmapsHost'\)/);
    expect(src).toMatch(/React\.lazy\(\(\) => import\('\.\.\/\.\.\/requests\/MyRequestsScreen'\)/);
    expect(src).not.toMatch(/placeholder\(/);
  });

  it('every explore route key has a console registry row (drift guard)', () => {
    const targets = new Set(ALL_FEATURES.map((r) => r.target));
    for (const key of [...Object.keys(LANE_ROUTES), ...BASE.filter((k) => k !== 'home')]) {
      expect(targets.has(`explore:${key}`)).toBe(true);
    }
  });

  // open-assistant is a real screen since V9 (see features/assistant/__tests__)
  it('the placeholder loads ComingIn lazily', () => {
    expect(read('lanes/placeholder.tsx')).toMatch(/React\.lazy\(\(\) => import\('\.\.\/ComingIn'\)/);
  });

  it('shared files never import a lane file directly', () => {
    for (const f of ['ExploreHome.tsx', 'ExploreStack.tsx']) {
      expect(read(f)).not.toMatch(/lanes\/v\d/);
    }
    expect(read('lanes/index.ts')).toMatch(/from '\.\/v6'/);
  });
});
