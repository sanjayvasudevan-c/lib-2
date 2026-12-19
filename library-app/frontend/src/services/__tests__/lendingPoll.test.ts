jest.mock('../api.helpers', () => ({ ...jest.requireActual('../api.helpers'), apiGet: jest.fn() }));

import { apiGet } from '../api.helpers';
import { FirestoreLendingRepository, LENDING_POLL_MS } from '../firestoreAdapter';

it('shares one poller between all subscribers and asks only for what shows a change', async () => {
  jest.useFakeTimers();
  let rows = [{ id: 'r1' }];
  (apiGet as jest.Mock).mockImplementation(async (path: string) => (path.includes('requests') ? rows : []));
  const repo = new FirestoreLendingRepository();
  const a = jest.fn();
  const b = jest.fn();
  const offA = repo.subscribe(a);
  await jest.advanceTimersByTimeAsync(0);
  const offB = repo.subscribe(b);
  await jest.advanceTimersByTimeAsync(0);
  expect(a).toHaveBeenCalledTimes(1);
  expect(b).toHaveBeenCalledTimes(1); // a late subscriber is told the current state without a new request
  expect((apiGet as jest.Mock).mock.calls.map((c) => c[0])).toEqual([
    '/v1/lending/requests?status=pending',
    '/v1/lending/loans?limit=1'
  ]);
  rows = [];
  await jest.advanceTimersByTimeAsync(LENDING_POLL_MS);
  expect(apiGet).toHaveBeenCalledTimes(4);
  expect([a.mock.calls.length, b.mock.calls.length]).toEqual([2, 2]);
  offA();
  offB();
  await jest.advanceTimersByTimeAsync(LENDING_POLL_MS * 3);
  expect(apiGet).toHaveBeenCalledTimes(4); // stopped with the last subscriber
  jest.useRealTimers();
});
