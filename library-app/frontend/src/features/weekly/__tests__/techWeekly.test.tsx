import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react-native';
import { SimpleStack } from '../../nav/SimpleStack';
import { TechWeeklyScreen } from '../TechWeeklyScreen';

const mockIssue = (week: string, title: string) => ({
  week, title, intro: 'Intro text', sample: week === '2026-W50',
  items: [
    { kind: 'news', title: 'A read', url: 'https://example.org/n', source: 'Src', note: 'Why it matters', topics: [], linkedTitleIds: ['T1'] },
    { kind: 'repo', title: 'A repo', url: 'https://example.org/r', source: 'GitHub', note: 'Try it', topics: [], linkedTitleIds: [], repoStars: 12, repoLanguage: 'Go' }
  ]
});
let mockWeeks: string[] = ['2026-W49', '2026-W50'];
jest.mock('../../../services/weeklyRepository', () => ({
  listWeeks: async () => [...mockWeeks].sort().reverse(),
  loadIssue: async (w: string) => (mockWeeks.includes(w) ? mockIssue(w, `Issue ${w}`) : null)
}));

const mount = (props: object = {}) =>
  render(<SimpleStack initial={{ name: 'home' }} screens={{ home: () => <TechWeeklyScreen {...props} />, title: () => null }} onExit={jest.fn()} />);

it('shows the latest issue first with an archive of earlier weeks', async () => {
  mockWeeks = ['2026-W49', '2026-W50'];
  await mount();
  expect(await screen.findByText('Issue 2026-W50')).toBeTruthy();
  expect(screen.getByText('2026-W50 - sample issue')).toBeTruthy();
  expect(screen.getByText('A read')).toBeTruthy();
  expect(screen.getByText('A repo')).toBeTruthy();
  expect(screen.getByText('Go - 12 stars'.replace('Go - 12 stars', 'GitHub - Go - 12 stars'))).toBeTruthy();
  await fireEvent.press(screen.getByTestId('archive-2026-W49'));
  expect(await screen.findByText('Issue 2026-W49')).toBeTruthy();
});

it('says so when nothing has been published', async () => {
  mockWeeks = [];
  await mount();
  expect(await screen.findByTestId('empty')).toBeTruthy();
});

it('opens a requested week', async () => {
  mockWeeks = ['2026-W49', '2026-W50'];
  await mount({ week: '2026-W49' });
  expect(await screen.findByText('Issue 2026-W49')).toBeTruthy();
});
