import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';

jest.mock('../../config/env', () => ({ APP_CONFIG: { BACKEND_URL: 'http://api.test' } }));

let mockFlag = false;
const mockAsk = jest.fn();
jest.mock('../../services/assistantClient', () => {
  const real = jest.requireActual('../../services/assistantClient');
  const m = { ...real, ask: (...a: unknown[]) => mockAsk(...a) };
  Object.defineProperty(m, 'ASSISTANT_IN_MODAL', { get: () => mockFlag });
  return m;
});
import { LibrarianModal } from '../LibrarianModal';

const RESP = {
  model: 'local-1', index: 'x', intent: 'find_books', confidence: 0.9, fallback: false, clarify: false, decline: false,
  answer: [{ type: 'text', template: 't', text: 'Answer card text', cites: [] }], chips: [], citations: [],
  context: { titleId: null, topic: null, roadmapId: null, intent: null }, notHeld: null
};

const books: any[] = [{ id: 'T1', title: 'Operating Systems', author: 'A', category: 'CSE', isAvailable: true }];
const props = { visible: true, books, layout: null, onClose: jest.fn(), onSelectBook: jest.fn() };

describe('LibrarianModal assistant card', () => {
  beforeEach(() => {
    mockAsk.mockReset().mockResolvedValue(RESP);
  });

  it('flag off (default): never calls the assistant and renders no card', async () => {
    mockFlag = false;
    const ask = mockAsk;
    const ui = await render(<LibrarianModal {...props} />);
    await fireEvent.changeText(ui.getByPlaceholderText(/Search all books/), 'where is operating systems?');
    await act(async () => { await new Promise((r) => setTimeout(r, 1000)); });
    expect(ask).not.toHaveBeenCalled();
    expect(ui.queryByTestId('assistant-card')).toBeNull();
  });

  it('flag on: a question shows one card above the unchanged list; a keyword search does not', async () => {
    mockFlag = true;
    const ask = mockAsk;
    const ui = await render(<LibrarianModal {...props} />);
    const box = ui.getByPlaceholderText(/Search all books/);
    await fireEvent.changeText(box, 'thermo');
    await act(async () => { await new Promise((r) => setTimeout(r, 1000)); });
    expect(ask).not.toHaveBeenCalled();
    await fireEvent.changeText(box, 'where is operating systems?');
    await act(async () => { await new Promise((r) => setTimeout(r, 1000)); });
    expect(ask).toHaveBeenCalledTimes(1);
    expect(await ui.findByText('Answer card text')).toBeTruthy();
  });
});
