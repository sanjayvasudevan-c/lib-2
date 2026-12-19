import fs from 'fs';
import path from 'path';
import { describeSpecs } from '../specs';

// Fields of the shared fixtures that this app's settings spec does not have (no paid model to configure).
const PARKED_SETTINGS = ['opusPerUserPerDay', 'assistantMonthlyBudgetUsd', 'modelCheap', 'modelDeep'];

const FILE = path.resolve(__dirname, '../../../../seed/fixtures/cms-spec-shape.json');

describe('spec shape file (keeps the python mirror in step)', () => {
  it('matches seed/fixtures/cms-spec-shape.json', () => {
    const shape = JSON.parse(JSON.stringify(describeSpecs()));
    const committed = JSON.parse(fs.readFileSync(FILE, 'utf8'));
    committed.settings.fields = committed.settings.fields.filter((f: { key: string }) => !PARKED_SETTINGS.includes(f.key));
    expect({ hint: 'edit seed/fixtures/cms-spec-shape.json to match, commit, re-run pytest', shape }).toEqual({
      hint: 'edit seed/fixtures/cms-spec-shape.json to match, commit, re-run pytest',
      shape: committed
    });
  });
});
