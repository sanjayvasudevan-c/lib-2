import fs from 'fs';
import path from 'path';
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';

jest.mock('../../../config/env', () => ({ APP_CONFIG: { BACKEND_URL: 'http://api.test' } }));
const mockPush = jest.fn();
jest.mock('../../nav/SimpleStack', () => ({ useStack: () => ({ push: mockPush, pop: jest.fn(), replace: jest.fn(), params: {}, canGoBack: true }) }));
jest.mock('../../explore/lanes', () => ({ LANE_ROUTES: {} }));
jest.mock('../../../services/assistantClient', () => {
  const real = jest.requireActual('../../../services/assistantClient');
  return { ...real, ask: jest.fn(), runConfirmed: jest.fn().mockResolvedValue({}) };
});

import { AssistantScreen } from '../AssistantScreen';
import { AnswerView } from '../AnswerView';
import * as client from '../../../services/assistantClient';
import { V9_ROWS } from '../../console/registry/v9';

const RESP: client.AskResponse = {
  model: 'local-1', index: 'x', intent: 'find_books', confidence: 0.9, fallback: false, clarify: false, decline: false,
  answer: [
    { type: 'text', template: 'find.found', text: 'Here are library books.', cites: [] },
    { type: 'titles', cites: ['title:T0001'], items: [{ titleId: 'T0001', title: 'Operating System Concepts', authors: 'Silberschatz A', section: 'SH-CS-1', callNo: '005.43 SIL', coverage: 'summary', reason: 'chapter 7 Deadlocks' }] }
  ],
  citations: [], context: { titleId: 'T0001', topic: null, roadmapId: null, intent: 'find_books' }, notHeld: null,
  chips: [
    { label: 'Request this book', action: { type: 'request_book', title: 'Clean Code', confirm: true } },
    { label: 'Open title', action: { type: 'open_title', titleId: 'T0001' } }
  ]
};
const askMock = client.ask as jest.Mock;

beforeEach(() => {
  jest.clearAllMocks();
  (client.runConfirmed as jest.Mock).mockResolvedValue({});
});

describe('AnswerView', () => {
  it('renders title cards and maps chips to actions; a write chip needs Confirm first', async () => {
    const onAction = jest.fn();
    const onConfirm = jest.fn();
    await render(<AnswerView resp={RESP} onAction={onAction} onConfirm={onConfirm} />);
    expect(screen.getByText('Operating System Concepts')).toBeTruthy();
    expect(screen.getByText('Matches: chapter 7 Deadlocks')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('answer-title-T0001'));
    expect(onAction).toHaveBeenCalledWith({ type: 'open_title', titleId: 'T0001' });
    await fireEvent.press(screen.getByTestId('chip-request_book'));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByTestId('confirm-box')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('confirm-no'));
    expect(onConfirm).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('chip-request_book'));
    await fireEvent.press(screen.getByTestId('confirm-yes'));
    expect(onConfirm).toHaveBeenCalledWith({ type: 'request_book', title: 'Clean Code', confirm: true });
  });
});

describe('AssistantScreen', () => {
  it('asks, shows the answer and sends the returned context back on the next question', async () => {
    askMock.mockResolvedValue(RESP);
    await render(<AssistantScreen />);
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'books on os');
    await fireEvent.press(screen.getByTestId('assistant-send'));
    expect(await screen.findByText('Here are library books.')).toBeTruthy();
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'is it available?');
    await fireEvent.press(screen.getByTestId('assistant-send'));
    await waitFor(() => expect(askMock).toHaveBeenCalledTimes(2));
    expect(askMock.mock.calls[1][1]).toEqual(RESP.context);
  });

  it('offline: shows the fallback note, no crash', async () => {
    askMock.mockResolvedValue({ fallback: 'local', reason: 'network' });
    await render(<AssistantScreen />);
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'hello');
    await fireEvent.press(screen.getByTestId('assistant-send'));
    expect(await screen.findByText(client.FALLBACK_MESSAGE.network)).toBeTruthy();
  });

  it('a confirmed chip calls the write only after Confirm; history is forgotten on unmount', async () => {
    askMock.mockResolvedValue(RESP);
    const view = await render(<AssistantScreen />);
    await fireEvent.changeText(screen.getByTestId('assistant-input'), 'buy clean code');
    await fireEvent.press(screen.getByTestId('assistant-send'));
    await screen.findByText('Here are library books.');
    await fireEvent.press(screen.getByTestId('chip-request_book'));
    expect(client.runConfirmed).not.toHaveBeenCalled();
    await fireEvent.press(screen.getByTestId('confirm-yes'));
    await waitFor(() => expect(client.runConfirmed).toHaveBeenCalledTimes(1));
    expect(await screen.findByText('Request sent to the librarians.')).toBeTruthy();
    await act(async () => view.unmount());
    await render(<AssistantScreen />);
    expect(screen.queryByText('Here are library books.')).toBeNull();
  });
});

describe('lane wiring', () => {
  it('the explore lane lazily loads the screen and the console row is built', () => {
    const lane = fs.readFileSync(path.join(__dirname, '..', '..', 'explore', 'lanes', 'v9.ts'), 'utf8');
    expect(lane).toMatch(/React\.lazy\(\(\) => import\('\.\.\/\.\.\/assistant\/AssistantScreen'\)/);
    expect(V9_ROWS[0]).toMatchObject({ target: 'explore:assistant', status: 'built' });
    expect(V9_ROWS[0].howToTry.length).toBeGreaterThan(100);
  });
});
