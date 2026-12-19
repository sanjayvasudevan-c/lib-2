jest.mock('../shelfRepository', () => ({ confirmPlacement: jest.fn() }));

import { diffAudit } from '../shelfAudit';

const exp = [1, 2, 3].map((n) => ({ id: `LIB1:ACC-${n}`, title: `Book ${n}` }));

describe('diffAudit', () => {
  it('splits present, missing, extra and invalid, keeping order stable', () => {
    const d = diffAudit(exp, ['2', 'acc-1', 'LIB1:ACC-9', 'LIB1:ACC-abc']);
    expect(d.present).toEqual(['LIB1:ACC-1', 'LIB1:ACC-2']);
    expect(d.missing).toEqual(['LIB1:ACC-3']);
    expect(d.extra).toEqual(['LIB1:ACC-9']);
    expect(d.invalid).toEqual(['LIB1:ACC-abc']);
    expect(d.duplicates).toEqual([]);
  });

  it.each([
    ['acc-19903', 'LIB1:ACC-19903'],
    ['19903', 'LIB1:ACC-19903'],
    [' LIB1:ACC-19903 ', 'LIB1:ACC-19903'],
    ['{"id":"LIB1:ACC-19903"}', 'LIB1:ACC-19903']
  ])('accepts the scanner payload %j', (raw, id) => {
    expect(diffAudit([{ id, title: 't' }], [raw]).present).toEqual([id]);
  });

  it('puts unparseable input in invalid', () => {
    const d = diffAudit([], ['LIB1:ACC-', 'LIB1:ACC-abc', '', '{bad json}']);
    expect(d.invalid).toEqual(['LIB1:ACC-', 'LIB1:ACC-abc', '', '{bad json}']);
  });

  it('a copy scanned twice counts once and is reported as a duplicate', () => {
    const d = diffAudit(exp, ['1', 'acc-1', '1']);
    expect(d.present).toEqual(['LIB1:ACC-1']);
    expect(d.duplicates).toEqual(['LIB1:ACC-1']);
  });

  it('an empty scan list makes everything missing; an empty slot makes everything extra', () => {
    expect(diffAudit(exp, []).missing).toEqual(['LIB1:ACC-1', 'LIB1:ACC-2', 'LIB1:ACC-3']);
    expect(diffAudit([], ['5', '6']).extra).toEqual(['LIB1:ACC-5', 'LIB1:ACC-6']);
  });
});
