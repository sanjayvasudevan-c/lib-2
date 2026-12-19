import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockApi = { packStatus: jest.fn(), rollback: jest.fn(), rebuild: jest.fn(), publishPending: jest.fn() };
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: {
    packStatus: (...a: unknown[]) => mockApi.packStatus(...a),
    rollback: (...a: unknown[]) => mockApi.rollback(...a),
    rebuild: (...a: unknown[]) => mockApi.rebuild(...a),
    publishPending: (...a: unknown[]) => mockApi.publishPending(...a)
  }
}));

const status = {
  packs: {
    hub: { current: { v: 5, rows: 3, bytes: 2048, publishedAt: '2026-12-01' }, history: [{ v: 5 }, { v: 4 }, { v: 3 }] },
    catalog: { current: null, history: [] }
  },
  dirty: ['catalog']
};
beforeEach(() => {
  jest.clearAllMocks();
  mockApi.packStatus.mockResolvedValue(status);
});
afterEach(() => cleanup());

describe('Packs', () => {
  it('lists packs, older versions with Roll back, and none for an empty history', async () => {
    const ui = await renderAt({ name: 'packs' }, ADMIN);
    expect(await ui.findByText(/v5, 3 rows, 2 KB/)).toBeTruthy();
    expect(ui.getByTestId('rollback-hub-4')).toBeTruthy();
    expect(ui.getByTestId('rollback-hub-3')).toBeTruthy();
    expect(ui.queryByTestId('rollback-hub-5')).toBeNull();
    expect(ui.getByText('Not published')).toBeTruthy();
    expect(ui.queryByTestId('rollback-catalog-1')).toBeNull();
  });

  it('rolls back only after confirm, once, then refreshes', async () => {
    mockApi.rollback.mockResolvedValue({ v: 6 });
    const ui = await renderAt({ name: 'packs' }, ADMIN);
    await fireEvent.press(await ui.findByTestId('rollback-hub-4'));
    expect(mockApi.rollback).not.toHaveBeenCalled();
    await fireEvent.press(ui.getByTestId('confirm-rollback-hub-4'));
    await waitFor(() => expect(mockApi.rollback).toHaveBeenCalledTimes(1));
    expect(mockApi.rollback).toHaveBeenCalledWith('hub', 4);
    await waitFor(() => expect(mockApi.packStatus).toHaveBeenCalledTimes(2));
  });
});
