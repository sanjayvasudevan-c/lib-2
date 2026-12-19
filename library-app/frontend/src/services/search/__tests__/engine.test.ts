import { CatalogTitle, indexOf } from '../../catalogRepository';
import { buildSearchEngine } from '../engine';
import { parseQuery } from '../queryParse';

const t = (id: string, title: string, o: Partial<CatalogTitle> = {}): CatalogTitle => ({
  id, title, authors: ['A. Author'], departments: ['CSE'], copies: 2, issuable: 2, hasContent: false,
  acc0: 100, section: 'SH-CS-1', topics: [], ...o
});
const titles = [
  t('T0001', 'Operating System Concepts', { authors: ['Silberschatz'], topics: ['operating-systems'], callNo: '005.43', acc0: 11 }),
  t('T0002', 'Database System Concepts', { authors: ['Korth'], callNo: '005.74', acc0: 22 }),
  t('T0003', 'Thermodynamics', { departments: ['Mech'], issuable: 0, callNo: '621.4', acc0: 33 })
];
const engine = buildSearchEngine(indexOf(titles, ['CSE', 'Mech']));

describe('parseQuery', () => {
  it('detects exact patterns', () => {
    expect(parseQuery('t0001')).toEqual({ kind: 'titleId', value: 'T0001' });
    expect(parseQuery('LIB1:ACC-19903')).toEqual({ kind: 'accNo', value: 19903 });
    expect(parseQuery('005.43')).toEqual({ kind: 'callNo', value: '005.43' });
    expect(parseQuery('linux basics')).toEqual({ kind: 'text', value: 'linux basics' });
  });
});

describe('search engine', () => {
  it('finds by prefix and typo', () => {
    expect(engine.search('operat').map((x) => x.id)).toEqual(['T0001']);
    expect(engine.search('thermodynmics').map((x) => x.id)).toEqual(['T0003']);
  });
  it('finds by author and topic text', () => {
    expect(engine.search('korth')[0].id).toBe('T0002');
    expect(engine.search('operating systems')[0].id).toBe('T0001');
  });
  it('exact lookups', () => {
    expect(engine.search('T0002')[0].id).toBe('T0002');
    expect(engine.search('ACC-33')[0].id).toBe('T0003');
    expect(engine.search('005.74')[0].id).toBe('T0002');
  });
  it('filters and empty query', () => {
    expect(engine.search('concepts', { dept: 'Mech' })).toEqual([]);
    expect(engine.search('t', { availableOnly: true }).every((x) => x.issuable > 0)).toBe(true);
    expect(engine.search('  ')).toEqual([]);
  });
});
