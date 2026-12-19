import React from 'react';
import { render, screen } from '@testing-library/react-native';
import { TitleInfoScreen } from '../TitleInfoScreen';
import { indexOf, CatalogTitle } from '../../../services/catalogRepository';
import * as content from '../../../services/contentRepository';

jest.mock('../../../services/availabilityRepository', () => ({
  availableFor: jest.fn().mockResolvedValue({ available: 2, backOn: undefined })
}));
jest.mock('../../../services/contentRepository', () => ({ getTitleContent: jest.fn(), getTopicNames: jest.fn() }));
const m = content as jest.Mocked<typeof content>;

const t: CatalogTitle = {
  id: 'T1', title: 'The C Programming Language', authors: ['Kernighan'], departments: ['CSE'], copies: 3, issuable: 2,
  hasContent: true, acc0: 1, section: 'SH-CS-1', topics: ['c-programming']
};
const mockCatalog = indexOf([t], ['CSE']);
jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: mockCatalog, loading: false, error: null }) }));

beforeEach(() => m.getTopicNames.mockResolvedValue({ 'c-programming': 'C programming' }));

it('shows summary, hook, best-for, key topics and the chapter list', async () => {
  m.getTitleContent.mockResolvedValue({
    summary: 'A compact tour of C.', hook: 'Small book, big ideas.', bestFor: 'First-year CSE', difficulty: 'Beginner',
    keyTopics: ['pointers', 'structs'], chapters: ['1. Intro', '2. Types'], coverage: 'full'
  });
  await render(<TitleInfoScreen id="T1" />);
  expect(await screen.findByText('A compact tour of C.')).toBeTruthy();
  expect(screen.getByText('Small book, big ideas.')).toBeTruthy();
  expect(screen.getByText(/First-year CSE/)).toBeTruthy();
  expect(screen.getByText('pointers')).toBeTruthy();
  expect(screen.getByText('1. Intro')).toBeTruthy();
  expect(screen.getByText('2. Types')).toBeTruthy();
  expect(screen.getByText('C programming')).toBeTruthy(); // topic name from the topics pack
  expect(screen.queryByTestId('coverage')).toBeNull();
});

it('summary without chapters says the contents list is not imported yet', async () => {
  m.getTitleContent.mockResolvedValue({ summary: 'Only a summary.', chapters: [], coverage: 'summary' });
  await render(<TitleInfoScreen id="T1" />);
  expect(await screen.findByText('Only a summary.')).toBeTruthy();
  expect(screen.getByTestId('coverage').props.children).toMatch(/Contents list not yet imported/);
});

it('no content row shows the catalog-only coverage line and still shows availability', async () => {
  m.getTitleContent.mockResolvedValue({ chapters: [], coverage: 'catalog' });
  await render(<TitleInfoScreen id="T1" />);
  expect(await screen.findByTestId('coverage')).toBeTruthy();
  expect(screen.getByTestId('coverage').props.children).toMatch(/Catalog details only/);
  expect(await screen.findByText('2 of 3 copies on the shelf')).toBeTruthy();
});

it('a failing content load falls back to the catalog-only line without crashing', async () => {
  m.getTitleContent.mockRejectedValue(new Error('x'));
  await render(<TitleInfoScreen id="T1" />);
  expect(await screen.findByTestId('coverage')).toBeTruthy();
});
