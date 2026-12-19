jest.mock('../apiClient', () => ({ apiFetch: jest.fn() }));

import { apiFetch } from '../apiClient';
import { listMyRequests } from '../requestRepository';

describe('listMyRequests', () => {
  it('reads the caller\'s requests from the API, without naming the requester', async () => {
    (apiFetch as jest.Mock).mockResolvedValue({ requests: [{ id: 'a', title: 'Clean Code', status: 'ordered', voteCount: 2, adminNote: 'PO 4' }] });
    const rs = await listMyRequests();
    expect(apiFetch).toHaveBeenCalledWith('/v1/requests/mine');
    expect(rs).toEqual([{ id: 'a', title: 'Clean Code', author: undefined, topic: undefined, status: 'ordered', voteCount: 2, adminNote: 'PO 4' }]);
    expect(JSON.stringify(rs)).not.toContain('requestedBy');
  });
});
