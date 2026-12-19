import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react-native';
import { MyRequestsScreen } from '../MyRequestsScreen';
import { RequestForm } from '../RequestForm';
import * as repo from '../../../services/requestRepository';

jest.mock('../../../services/requestRepository', () => ({
  ...jest.requireActual('../../../services/requestRepository'),
  listMyRequests: jest.fn(), listTopRequests: jest.fn(), voteRequest: jest.fn(), createRequest: jest.fn()
}));
const m = repo as jest.Mocked<typeof repo>;
const req = (id: string, extra: Partial<repo.BookRequest> = {}): repo.BookRequest => ({ id, title: `Book ${id}`, status: 'open', voteCount: 1, ...extra });

beforeEach(() => {
  jest.clearAllMocks();
  m.listMyRequests.mockResolvedValue([req('a', { status: 'ordered', adminNote: 'Ordered for January' })]);
  m.listTopRequests.mockResolvedValue([req('a', { voteCount: 4 }), req('b', { voteCount: 3, author: 'Some Author' })]);
});

describe('MyRequestsScreen', () => {
  it('shows own requests with status and note, and top requests without repeating own ones', async () => {
    await render(<MyRequestsScreen />);
    expect(await screen.findByText('Book a')).toBeTruthy();
    expect(screen.getByText('Ordered · 1 vote')).toBeTruthy();
    expect(screen.getByText('Librarian: Ordered for January')).toBeTruthy();
    expect(screen.getAllByText('Book a')).toHaveLength(1);
    expect(screen.getByText('Book b')).toBeTruthy();
    expect(screen.queryByTestId('vote-a')).toBeNull();
    expect(screen.getByTestId('vote-b')).toBeTruthy();
  });

  it('votes once: the count updates and the button turns to Voted', async () => {
    m.voteRequest.mockResolvedValue({ id: 'b', voteCount: 4 });
    await render(<MyRequestsScreen />);
    await fireEvent.press(await screen.findByTestId('vote-b'));
    expect(m.voteRequest).toHaveBeenCalledWith('b');
    expect(await screen.findByText('Open · 4 votes')).toBeTruthy();
    expect(screen.getByText('Voted')).toBeTruthy();
  });

  it('an already-voted refusal marks it Voted and says so', async () => {
    m.voteRequest.mockRejectedValue({ code: 'already_voted' });
    await render(<MyRequestsScreen />);
    await fireEvent.press(await screen.findByTestId('vote-b'));
    expect((await screen.findByTestId('requests-error')).props.children).toMatch(/already voted/);
    expect(screen.getByText('Voted')).toBeTruthy();
  });

  it('empty states and total failure', async () => {
    m.listMyRequests.mockResolvedValue([]);
    m.listTopRequests.mockResolvedValue([]);
    await render(<MyRequestsScreen />);
    expect(await screen.findByTestId('mine-empty')).toBeTruthy();
    expect(screen.getByTestId('top-empty')).toBeTruthy();
  });
  it('reports when nothing can be loaded', async () => {
    m.listMyRequests.mockRejectedValue(new Error('x'));
    m.listTopRequests.mockRejectedValue(new Error('x'));
    await render(<MyRequestsScreen />);
    expect(await screen.findByTestId('requests-error')).toBeTruthy();
  });

  it('opens the form and sends a request', async () => {
    m.createRequest.mockResolvedValue({ id: 'n', duplicate: false, voteCount: 1 });
    await render(<MyRequestsScreen />);
    await fireEvent.press(await screen.findByTestId('new-request'));
    await fireEvent.changeText(screen.getByTestId('request-title'), 'Rust in Action');
    await fireEvent.press(screen.getByTestId('request-submit'));
    expect(m.createRequest).toHaveBeenCalledWith({ title: 'Rust in Action' });
  });
});

describe('RequestForm', () => {
  it('needs a title, trims it, includes the author and says when it counted as a vote', async () => {
    m.createRequest.mockResolvedValue({ id: 'n', duplicate: true, voteCount: 5 });
    await render(<RequestForm />);
    await fireEvent.press(screen.getByTestId('request-submit'));
    expect(m.createRequest).not.toHaveBeenCalled();
    await fireEvent.changeText(screen.getByTestId('request-title'), '  Clean Code ');
    await fireEvent.changeText(screen.getByTestId('request-author'), 'Martin');
    await fireEvent.press(screen.getByTestId('request-submit'));
    expect(m.createRequest).toHaveBeenCalledWith({ title: 'Clean Code', author: 'Martin' });
    expect(await screen.findByText(/Your vote was added/)).toBeTruthy();
  });
  it('shows the library-holds-it refusal in plain words', async () => {
    m.createRequest.mockRejectedValue({ code: 'already_in_library' });
    await render(<RequestForm initialTitle="Think Python" />);
    await fireEvent.press(screen.getByTestId('request-submit'));
    expect(await screen.findByText(/already has this book/)).toBeTruthy();
  });
});
