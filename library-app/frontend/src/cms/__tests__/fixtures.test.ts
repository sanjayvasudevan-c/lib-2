import fs from 'fs';
import path from 'path';
import { SPECS } from '../specs';
import { sortIssues, validate } from '../validate';
import { ContentType, Issue, ValidationCtx } from '../types';

// Fields of the shared fixtures that this app's settings spec does not have (no paid model to configure).
const PARKED_SETTINGS = ['opusPerUserPerDay', 'assistantMonthlyBudgetUsd', 'modelCheap', 'modelDeep'];

const DIR = path.resolve(__dirname, '../../../../seed/fixtures');
const toCtx = (c: any): ValidationCtx => {
  const set = (a?: string[]) => (a ? new Set(a) : null);
  return {
    titleIds: set(c.titleIds), topicSlugs: set(c.topicSlugs), clubIds: set(c.clubIds), postIds: set(c.postIds),
    stageIds: set(c.stageIds), issueIds: set(c.issueIds), now: c.now, publishing: !!c.publishing
  };
};

for (const kind of ['cms-valid', 'cms-invalid']) {
  const files = fs.readdirSync(path.join(DIR, kind)).filter((f) => f.endsWith('.json')).sort();
  describe(`shared fixtures ${kind}`, () => {
    it('has fixtures', () => {
      expect(files.length).toBeGreaterThanOrEqual(kind === 'cms-valid' ? 10 : 15);
    });
    it.each(files)('%s', (f) => {
      const fx = JSON.parse(fs.readFileSync(path.join(DIR, kind, f), 'utf8'));
      const spec = SPECS[fx.type as ContentType];
      expect(spec).toBeDefined();
      let expected: Issue[] = sortIssues(fx.expect);
      if (fx.type === 'settings') expected = expected.filter((i) => !PARKED_SETTINGS.includes(i.field));
      if (kind === 'cms-valid') expect(expected).toEqual([]);
      expect(validate(spec, fx.value, toCtx(fx.ctx))).toEqual(expected);
    });
  });
}
