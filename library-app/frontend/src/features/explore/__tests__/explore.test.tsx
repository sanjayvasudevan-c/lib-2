import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react-native';
import { ExploreStack } from '../ExploreStack';
import { indexOf, CatalogTitle } from '../../../services/catalogRepository';

jest.mock('../../../services/availabilityRepository', () => ({
  availableFor: jest.fn().mockResolvedValue({ available: 1, backOn: undefined })
}));
const mk = (id: string, title: string): CatalogTitle => ({
  id, title, authors: ['Kernighan'], departments: ['CSE'], copies: 3, issuable: 2, hasContent: false,
  acc0: 1, section: 'SH-CS-1', topics: ['c-programming']
});
const mockCatalog = indexOf([mk('T0001', 'The C Programming Language'), mk('T0002', 'Linux Basics')], ['CSE']);
jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: mockCatalog, loading: false, error: null }) }));

it('search, open a title, show on map', async () => {
  jest.useFakeTimers();
  const onShow = jest.fn();
  await render(<ExploreStack onExit={jest.fn()} onShowOnMap={onShow} />);
  await fireEvent.press(screen.getByTestId('open-search'));
  await fireEvent.changeText(screen.getByTestId('search-input'), 'programming');
  await act(async () => { jest.advanceTimersByTime(200); });
  await fireEvent.press(screen.getByTestId('result-T0001'));
  expect(await screen.findByText('1 of 3 copies on the shelf')).toBeTruthy();
  await fireEvent.press(screen.getByTestId('show-on-map'));
  expect(onShow).toHaveBeenCalledWith('SH-CS-1');
  jest.useRealTimers();
});
