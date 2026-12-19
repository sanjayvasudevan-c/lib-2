import React from 'react';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react-native';

const mockApi = {
  devHealth: jest.fn(),
  loadStep: jest.fn(),
  clearSamples: jest.fn(),
  runJob: jest.fn()
};
const mockAuth = { signOut: jest.fn(), signInWithEmail: jest.fn() };
const mockManifest = { get: jest.fn() };
jest.mock('../consoleApi', () => ({
  SAMPLE_STEPS: ['content', 'packs', 'loans'],
  consoleApi: {
    devHealth: (...a: unknown[]) => mockApi.devHealth(...a),
    loadStep: (...a: unknown[]) => mockApi.loadStep(...a),
    clearSamples: (...a: unknown[]) => mockApi.clearSamples(...a),
    runJob: (...a: unknown[]) => mockApi.runJob(...a)
  }
}));
jest.mock('../../../services/authService', () => ({
  AuthService: { signOut: (...a: unknown[]) => mockAuth.signOut(...a), signInWithEmail: (...a: unknown[]) => mockAuth.signInWithEmail(...a) }
}));
const mockNotices = jest.fn();
const mockStats = jest.fn();
jest.mock('../../../services/notificationRepository', () => ({ listMyNotifications: (...a: unknown[]) => mockNotices(...a) }));
jest.mock('../../../services/statsRepository', () => ({ getMyStats: (...a: unknown[]) => mockStats(...a) }));
jest.mock('../../../services/packs/manifest', () => ({ firestoreManifestSource: { get: () => mockManifest.get() } }));

import { TestConsoleScreen } from '../TestConsoleScreen';
import { ALL_FEATURES } from '../registry';

const user = (role: string) => ({ uid: 'u1', email: 'librarian@college.edu', name: 'x', studentId: 's', department: 'd', role, createdAt: '' }) as never;
const ui = async (role = 'admin', host: 'student' | 'admin' = 'admin') => {
  const onOpen = jest.fn();
  const r = await render(<TestConsoleScreen user={user(role)} host={host} onClose={jest.fn()} onOpen={onOpen} />);
  return { ...r, onOpen };
};

beforeEach(() => {
  jest.clearAllMocks();
  mockApi.loadStep.mockImplementation(async (n: string) => ({ step: n, result: { ok: n } }));
  mockApi.clearSamples.mockResolvedValue({ loans: 6 });
  mockApi.runJob.mockResolvedValue({ dueSoon: 1 });
});
afterEach(() => cleanup());

describe('TestConsoleScreen', () => {
  it('renders one row per registry entry', async () => {
    const r = await ui();
    expect(r.getAllByTestId(/^feature-/)).toHaveLength(ALL_FEATURES.length);
  });

  it('Open calls onOpen for a host-matching row, and is disabled for wrong host and not built rows', async () => {
    const r = await ui('admin', 'admin');
    await fireEvent.press(r.getByTestId('open-cms'));
    expect(r.onOpen).toHaveBeenCalledWith('admin:cms');
    await fireEvent.press(r.getByTestId('open-notices'));
    await fireEvent.press(r.getByTestId('open-reels'));
    expect(r.onOpen).toHaveBeenCalledTimes(1);
  });

  it('switches identity: sign out, then sign in with the seeded password', async () => {
    const r = await ui();
    await fireEvent.press(r.getByTestId('identity-editor'));
    await waitFor(() => expect(mockAuth.signInWithEmail).toHaveBeenCalledWith('editor@cit.edu.in', 'DemoPass123!'));
    expect(mockAuth.signOut).toHaveBeenCalled();
  });

  it('loads the steps in order and shows each result', async () => {
    const r = await ui();
    await fireEvent.press(r.getByTestId('load-samples'));
    await waitFor(() => expect(r.getByText('Sample data loaded.')).toBeTruthy());
    expect(mockApi.loadStep.mock.calls.map((c) => c[0])).toEqual(['content', 'packs', 'loans']);
  });

  it('stops at the first failing step and shows the error', async () => {
    mockApi.loadStep.mockImplementation(async (n: string) => {
      if (n === 'packs') throw new Error('boom');
      return { step: n, result: {} };
    });
    const r = await ui();
    await fireEvent.press(r.getByTestId('load-samples'));
    await waitFor(() => expect(r.getByText('Failed: boom')).toBeTruthy());
    expect(mockApi.loadStep).toHaveBeenCalledTimes(2);
  });

  it('clear needs a second tap', async () => {
    const r = await ui();
    await fireEvent.press(r.getByTestId('clear-samples'));
    expect(mockApi.clearSamples).not.toHaveBeenCalled();
    await fireEvent.press(r.getByTestId('confirm-clear'));
    await waitFor(() => expect(mockApi.clearSamples).toHaveBeenCalledTimes(1));
  });

  describe('jobs', () => {
    it('job buttons call the job routes', async () => {
      const r = await ui();
      await fireEvent.press(r.getByTestId('job-morning'));
      await waitFor(() => expect(mockApi.runJob).toHaveBeenCalledWith('morning'));
      expect(r.getByText('Run morning job')).toBeTruthy();
    });
  });

  it('a student sees no data or job buttons', async () => {
    const r = await ui('student', 'student');
    expect(r.queryByTestId('load-samples')).toBeNull();
    expect(r.queryByTestId('job-nightly')).toBeNull();
    expect(r.getByTestId('admin-only-note')).toBeTruthy();
  });

  it('health shows a passing and a failing probe', async () => {
    mockApi.devHealth.mockResolvedValue({ appEnv: 'dev', database: { ok: true, detail: 'reachable' }, packs: { ok: false, detail: 'down' } });
    mockManifest.get.mockResolvedValue({ packs: { catalog: { v: 3 } } });
    const r = await ui();
    await fireEvent.press(r.getByTestId('run-health'));
    await waitFor(() => expect(r.getByText(/Packs manifest: ok \(catalog v3\)/)).toBeTruthy());
    expect(r.getByText(/Database: ok/)).toBeTruthy();
    expect(r.getByText(/FAIL down/)).toBeTruthy();
  });
});
