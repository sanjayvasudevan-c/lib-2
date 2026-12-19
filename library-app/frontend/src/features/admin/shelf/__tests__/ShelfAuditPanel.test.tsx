import React from 'react';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react-native';
import { Book } from '../../../../types';

const mockCopies = [{ id: 'LIB1:ACC-1', title: 'Algorithms' }, { id: 'LIB1:ACC-2', title: 'Networks' }] as unknown as Book[];
const mockAudit = {
  loadSlotCopies: jest.fn(async () => mockCopies),
  commitAudit: jest.fn(async () => ({ seen: 1, moved: ['LIB1:ACC-9'], failed: [] as { id: string; reason: string }[] }))
};
jest.mock('../../../../services/shelf/shelfAudit', () => {
  const real = jest.requireActual('../../../../services/shelf/shelfAudit');
  return { ...real, loadSlotCopies: (...a: unknown[]) => (mockAudit.loadSlotCopies as any)(...a), commitAudit: (...a: unknown[]) => (mockAudit.commitAudit as any)(...a) };
});
jest.mock('../../../../services/shelf/shelfRepository', () => ({
  confirmPlacement: jest.fn(),
  loadSetupSummary: jest.fn(async () => ({ shelves: [{ id: 'SH-CS-1', label: 'North Shelf 1', bays: 17, rows: 7, slotCapacity: 35, placed: 0, capacity: 1, fillPct: 0 }], suggestions: [], lastRun: null }))
}));

import { ShelfAuditPanel } from '../ShelfAuditPanel';

beforeEach(() => jest.clearAllMocks());
afterEach(() => cleanup());

async function loaded() {
  const ui = await render(<ShelfAuditPanel />);
  await fireEvent.press(await ui.findByText('Load shelf'));
  await ui.findByText(/2 copies recorded/);
  return ui;
}

describe('ShelfAuditPanel', () => {
  it('lists present, missing and not-recorded copies after Compare', async () => {
    const ui = await loaded();
    await fireEvent.changeText(ui.getByPlaceholderText('Scan or type accession numbers, one per line'), '1\n9\nzzz');
    await fireEvent.press(ui.getByText('Compare'));
    expect(await ui.findByText('Present (1)')).toBeTruthy();
    expect(ui.getByText('Missing (1)')).toBeTruthy();
    expect(ui.getByText('Not recorded here (1)')).toBeTruthy();
    expect(ui.getByText('Networks')).toBeTruthy();
    expect(ui.getByText(/Not understood: zzz/)).toBeTruthy();
  });

  it('Move record here then Save audit commits once with that copy', async () => {
    const ui = await loaded();
    await fireEvent.changeText(ui.getByPlaceholderText('Scan or type accession numbers, one per line'), '1\n9');
    await fireEvent.press(ui.getByText('Compare'));
    await fireEvent.press(await ui.findByText('Move record here'));
    await fireEvent.press(ui.getByText('Save audit'));
    await waitFor(() => expect(mockAudit.commitAudit).toHaveBeenCalledTimes(1));
    const [slot, diff, opts] = mockAudit.commitAudit.mock.calls[0] as any[];
    expect(slot).toMatchObject({ shelfId: 'SH-CS-1', bay: 1, row: 1 });
    expect(diff.present).toEqual(['LIB1:ACC-1']);
    expect(opts.moveExtras).toEqual(['LIB1:ACC-9']);
    expect(await ui.findByText(/Saved: 1 seen, 1 moved/)).toBeTruthy();
  });

  it('shows failed moves by id', async () => {
    mockAudit.commitAudit.mockResolvedValueOnce({ seen: 0, moved: [], failed: [{ id: 'LIB1:ACC-9', reason: 'Slot is full' }] });
    const ui = await loaded();
    await fireEvent.changeText(ui.getByPlaceholderText('Scan or type accession numbers, one per line'), '9');
    await fireEvent.press(ui.getByText('Compare'));
    await fireEvent.press(await ui.findByText('Move record here'));
    await fireEvent.press(ui.getByText('Save audit'));
    expect(await ui.findByText(/LIB1:ACC-9: Slot is full/)).toBeTruthy();
  });
});
