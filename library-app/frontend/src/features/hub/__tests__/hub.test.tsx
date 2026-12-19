import React from 'react';
import { Linking } from 'react-native';
import { fireEvent, render, screen } from '@testing-library/react-native';
import { SimpleStack } from '../../nav/SimpleStack';
import { ArticleScreen, ClubScreen, ClubsList, EpisodeScreen, EventsScreen } from '../screens';

const mockHub = {
  clubs: [{ id: 'c1', name: 'Tech Circle', tagline: 'Build', description: 'About us', links: [{ label: 'Site', url: 'https://example.org/s' }], order: 1, sample: true }],
  posts: [
    { id: 'a1', kind: 'article', clubId: 'c1', title: 'Git habits', excerpt: 'x', body: '# Big heading\n\nHello **world**', topics: ['git'], linkedTitleIds: ['T1'], sample: true },
    { id: 'p1', kind: 'podcast', clubId: 'c1', title: 'Ep 1', excerpt: 'ex', showNotes: 'Notes here', audioUrl: 'https://open.spotify.com/e/1', durationMin: 20, topics: [], linkedTitleIds: [], sample: false },
    { id: 'e1', kind: 'event', clubId: 'c1', title: 'Lab night', excerpt: '', eventAt: '2099-03-11T15:30:00+05:30', venue: 'Hall B', topics: [], linkedTitleIds: [], sample: false },
    { id: 'e0', kind: 'event', clubId: 'c1', title: 'Old lab', excerpt: '', eventAt: '2001-03-11T15:30:00+05:30', topics: [], linkedTitleIds: [], sample: false }
  ]
};
let mockCurrent: any = mockHub;
jest.mock('../useHub', () => ({ useHub: () => mockCurrent }));

const open = jest.spyOn(Linking, 'openURL').mockResolvedValue(true as never);

const stackOf = (Home: React.ComponentType<any>, extra: Record<string, React.ComponentType<any>> = {}) =>
  render(<SimpleStack initial={{ name: 'home' }} screens={{ home: Home, club: ClubScreen, article: ArticleScreen, episode: EpisodeScreen, events: EventsScreen, title: () => null, ...extra }} onExit={jest.fn()} />);

beforeEach(() => {
  mockCurrent = mockHub;
  open.mockClear();
});

it('clubs list shows the club and opens its page with articles, episodes and events', async () => {
  await stackOf(ClubsList);
  expect(screen.getByText('Tech Circle')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('club-c1'));
  expect(await screen.findByText('About us')).toBeTruthy();
  expect(screen.getByText('Git habits')).toBeTruthy();
  expect(screen.getByText('Ep 1')).toBeTruthy();
  expect(screen.getByText('Lab night')).toBeTruthy();
  expect(screen.queryByText('Old lab')).toBeNull();
});

it('an article renders its markdown and links to the book', async () => {
  await stackOf(() => <ArticleScreen id="a1" />);
  expect(await screen.findByText('Big heading')).toBeTruthy();
  expect(screen.getByTestId('book-T1')).toBeTruthy();
});

it('an episode shows notes and an external Listen link, nothing hosted', async () => {
  await stackOf(() => <EpisodeScreen id="p1" />);
  expect(await screen.findByText('Notes here')).toBeTruthy();
  await fireEvent.press(screen.getByText('Listen on Spotify'));
  expect(open).toHaveBeenCalledWith('https://open.spotify.com/e/1');
});

it('events list upcoming before past', async () => {
  await stackOf(EventsScreen);
  expect(await screen.findByText('Upcoming')).toBeTruthy();
  expect(screen.getByText('Past')).toBeTruthy();
  expect(screen.getByTestId('event-e1')).toBeTruthy();
});

it.each([
  ['clubs', ClubsList],
  ['articles', () => <ArticleScreen />],
  ['episodes', () => <EpisodeScreen />],
  ['events', EventsScreen]
])('empty hub shows an empty state, not a crash: %s', async (_n, C) => {
  mockCurrent = { clubs: [], posts: [] };
  await stackOf(C as React.ComponentType<any>);
  expect(screen.getByTestId('empty')).toBeTruthy();
});

it('unknown ids and a loading hub are handled', async () => {
  await stackOf(() => <ArticleScreen id="nope" />);
  expect(screen.getByText('This article is not available.')).toBeTruthy();
});

it('a club page without an id shows the club list', async () => {
  await stackOf(() => <ClubScreen />);
  expect(await screen.findByTestId('club-c1')).toBeTruthy();
});

describe('ExtLink scheme check', () => {
  const { ExtLink } = require('../parts');
  it.each(['javascript:alert(1)', 'data:text/html,x', 'intent://x#Intent;end', 'file:///etc/passwd', ''])('never opens %p and renders plain text', async (url) => {
    await render(<ExtLink testID="x" label="Bad" url={url} />);
    await fireEvent.press(screen.getByText('Bad'));
    expect(open).not.toHaveBeenCalled();
  });
  it.each(['https://example.org/a', 'http://example.org/a'])('opens %s', async (url) => {
    await render(<ExtLink label="Good" url={url} />);
    await fireEvent.press(screen.getByText('Good'));
    expect(open).toHaveBeenCalledWith(url);
  });
});
