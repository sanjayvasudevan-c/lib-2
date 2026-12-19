import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react-native';
import { NotificationsScreen, timeAgo } from '../NotificationsScreen';
import { unreadCount } from '../../../services/notificationRepository';

const mk = (id: string, readAt: string | null) => ({
  id, type: 'due_soon', title: `Title ${id}`, body: 'body', loanId: 'L1', createdAt: '2026-12-12T04:00:00.000Z', readAt
});

it('timeAgo buckets', () => {
  const now = new Date('2026-12-12T04:00:00.000Z');
  expect(timeAgo('2026-12-12T03:59:40.000Z', now)).toBe('just now');
  expect(timeAgo('2026-12-12T03:15:00.000Z', now)).toBe('45 min ago');
  expect(timeAgo('2026-12-12T01:00:00.000Z', now)).toBe('3 h ago');
  expect(timeAgo('2026-12-09T04:00:00.000Z', now)).toBe('3 d ago');
  expect(timeAgo('garbage', now)).toBe('');
});

it('unreadCount counts only unread', () => {
  expect(unreadCount([mk('a', null), mk('b', 'x'), mk('c', null)])).toBe(2);
});

it('lists notices, marks an unread one read on tap, ignores taps on read ones', async () => {
  const onRead = jest.fn();
  await render(<NotificationsScreen items={[mk('a', null), mk('b', '2026-12-12')]} loading={false} error={false}
    onRead={onRead} onRefresh={jest.fn()} onClose={jest.fn()} />);
  expect(screen.getAllByTestId('unread-dot')).toHaveLength(1);
  await fireEvent.press(screen.getByTestId('notice-b'));
  expect(onRead).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByTestId('notice-a'));
  expect(onRead).toHaveBeenCalledWith('a');
});

it('empty and error states', async () => {
  await render(<NotificationsScreen items={[]} loading={false} error={false} onRead={jest.fn()} onRefresh={jest.fn()} onClose={jest.fn()} />);
  expect(screen.getByText('You are all caught up.')).toBeTruthy();
  await render(<NotificationsScreen items={[]} loading={false} error onRead={jest.fn()} onRefresh={jest.fn()} onClose={jest.fn()} />);
  expect(screen.getByText('Could not load notifications.')).toBeTruthy();
});
