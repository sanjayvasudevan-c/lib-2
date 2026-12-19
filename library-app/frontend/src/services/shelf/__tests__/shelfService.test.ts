
import { indexOf, CatalogTitle } from '../../catalogRepository';
import { neighboursFrom } from '../shelfService';

const t = (id: string, callNo?: string): CatalogTitle => ({ id, title: `Title ${id}`, authors: [], departments: ['CSE'], callNo, copies: 1, issuable: 1, hasContent: false, acc0: 1, section: 'SH-CS-1', topics: [] });

describe('neighboursFrom', () => {
  const idx = indexOf([t('T1', '005.10'), t('T2', '005.12'), t('T3', '005.14'), t('T4', '005.20'), t('T5', '005.30'), t('T6', '900'), t('T7'), t('T8', 'QA76'), t('SELF', '005.13')], ['CSE']);
  it('returns the 5 nearest valid call numbers excluding the title itself', () => {
    const n = neighboursFrom(idx, '005.13', 5, 'SELF');
    expect(n.map((x) => x.titleId)).toEqual(['T2', 'T3', 'T1', 'T4', 'T5']);
    expect(n[0]).toEqual({ titleId: 'T2', callNoClean: '005.12', title: 'Title T2' });
  });
  it('handles empty and invalid input', () => {
    expect(neighboursFrom(idx, 'QA76')).toEqual([]);
    expect(neighboursFrom(idx, undefined)).toEqual([]);
    expect(neighboursFrom(indexOf([], []), '005.1')).toEqual([]);
  });
});
