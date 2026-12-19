jest.mock('../../../config/api', () => ({ API_URL: 'http://api.test' }));

import { cmsApi } from '../cmsApi';
import { ApiError } from '../../apiClient';

const reply = (body: unknown, status = 200) => ({ ok: status < 300, status, json: async () => body });
const call = (i = 0) => {
  const [url, init] = (global.fetch as jest.Mock).mock.calls[i];
  return { url: url as string, method: init.method as string, body: init.body ? JSON.parse(init.body) : undefined };
};

beforeEach(() => {
  (global as any).fetch = jest.fn().mockResolvedValue(reply({ ok: true }));
});

describe('cmsApi', () => {
  it('uses POST (never PUT/DELETE) with the right urls and bodies', async () => {
    await cmsApi.publish('article', 'a 1', { defer: true });
    await cmsApi.unpublish('reel', 'r1');
    await cmsApi.approve('titleContent', ['T1', 'T2']);
    await cmsApi.importRows('topic', [{ slug: 'x' }], 'draft', 'csv');
    await cmsApi.registerImport([{ a: 1 }], [{ b: 2 }], true, true);
    await cmsApi.rollback('hub', 3);
    await cmsApi.rollback('hub');
    await cmsApi.rebuild('hub');
    await cmsApi.publishPending();
    await cmsApi.saveSettings({ a: 1 });
    await cmsApi.setTitleTopics('T1', ['x'], ['y']);
    await cmsApi.setRole({ email: 'a@b.c', role: 'club_owner', clubId: 'c1' });
    await cmsApi.removeSamples();
    await cmsApi.runDue();
    await cmsApi.validateRemote('club', { slug: 'a' }, true);
    const calls = (global.fetch as jest.Mock).mock.calls.map((_c, i) => call(i));
    expect(calls.every((c) => c.method === 'POST')).toBe(true);
    expect(calls[0]).toMatchObject({ url: 'http://api.test/v1/admin/content/article/a%201/publish?defer=true' });
    expect(calls[1].url).toBe('http://api.test/v1/admin/content/reel/r1/unpublish');
    expect(calls[2].body).toEqual({ ids: ['T1', 'T2'] });
    expect(calls[3]).toMatchObject({ url: 'http://api.test/v1/admin/import/topic', body: { rows: [{ slug: 'x' }], mode: 'draft', format: 'csv' } });
    expect(calls[4].body).toEqual({ titles: [{ a: 1 }], copies: [{ b: 2 }], apply: true, allowMissing: true });
    expect(calls[5].body).toEqual({ toVersion: 3 });
    expect(calls[6].body).toEqual({});
    expect(calls[10]).toMatchObject({ url: 'http://api.test/v1/admin/titles/T1/topics', body: { add: ['x'], remove: ['y'] } });
    expect(calls[11].body).toEqual({ email: 'a@b.c', role: 'club_owner', clubId: 'c1' });
    expect(calls[14].body).toEqual({ value: { slug: 'a' }, publishing: true });
  });

  it('packStatus is a GET', async () => {
    await cmsApi.packStatus();
    expect((global.fetch as jest.Mock).mock.calls[0][1].method).toBeUndefined();
  });

  it('maps 422 content_invalid to ApiError with issues', async () => {
    (global.fetch as jest.Mock).mockResolvedValue(reply({ detail: 'content_invalid', issues: [['title', 'required'], ['topics', 'too_few']] }, 422));
    const e: any = await cmsApi.publish('article', 'a1').catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e).toMatchObject({ status: 422, code: 'content_invalid' });
    expect(e.issues).toEqual([['title', 'required'], ['topics', 'too_few']]);
  });

  it('keeps extra fields such as unknown topic slugs and plain errors have no issues', async () => {
    (global.fetch as jest.Mock).mockResolvedValue(reply({ detail: 'unknown_topic', slugs: ['zz'] }, 422));
    const e: any = await cmsApi.setTitleTopics('T1', ['zz'], []).catch((x) => x);
    expect(e.code).toBe('unknown_topic');
    expect(e.extra).toEqual({ slugs: ['zz'] });
    expect(e.issues).toEqual([]);
  });
});
