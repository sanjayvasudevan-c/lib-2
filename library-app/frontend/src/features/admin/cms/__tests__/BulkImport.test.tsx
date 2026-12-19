import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockApi = { importRows: jest.fn(), registerImport: jest.fn() };
const mockPick = { pickTextFile: jest.fn() };
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: { importRows: (...a: unknown[]) => mockApi.importRows(...a), registerImport: (...a: unknown[]) => mockApi.registerImport(...a) }
}));
jest.mock('../../../../services/cms/filePicker', () => ({ pickTextFile: (...a: unknown[]) => mockPick.pickTextFile(...a) }));
jest.mock('../../../../services/cms/cmsRepository', () => ({ cmsRepository: { allIds: jest.fn(async () => []) } }));
jest.mock('../../../../services/catalogRepository', () => ({ loadCatalog: jest.fn(async () => ({ titles: [] })) }));

const report = (over: Record<string, unknown> = {}) => ({ created: [], updated: [], unchanged: [], skipped: [], rejected: [], published: [], publishFailed: [], ...over });
const open = () => renderAt({ name: 'import' }, ADMIN);

beforeEach(() => jest.clearAllMocks());
afterEach(() => cleanup());

describe('BulkImportScreen', () => {
  it('a CSV with 3 topic rows, one invalid: shows 1 error row and imports the 2 valid ones as drafts', async () => {
    mockPick.pickTextFile.mockResolvedValue({ name: 'topics.csv', text: 'slug,name\nlinux,Linux\nBad Slug,Oops\nos,Operating systems\n' });
    mockApi.importRows.mockResolvedValue(report({ created: ['linux', 'os'] }));
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    expect(await ui.findByText('topics.csv: 3 rows, 2 valid, 1 with errors')).toBeTruthy();
    expect(ui.getAllByTestId('issue-row')).toHaveLength(1);
    expect(ui.getByText(/Row 2, slug/)).toBeTruthy();
    await fireEvent.press(ui.getByText('Import 2 valid rows as drafts'));
    await waitFor(() => expect(mockApi.importRows).toHaveBeenCalledTimes(1));
    const [type, rows, mode, format] = mockApi.importRows.mock.calls[0];
    expect([type, mode, format]).toEqual(['topic', 'draft', 'rows']);
    expect(rows.map((r: any) => r.slug)).toEqual(['linux', 'os']);
    expect(await ui.findByTestId('import-report')).toBeTruthy();
    expect(ui.getByText(/Created 2, updated 0/)).toBeTruthy();
  });

  it('the publish button sends mode publish', async () => {
    mockPick.pickTextFile.mockResolvedValue({ name: 't.csv', text: 'slug,name\nlinux,Linux\n' });
    mockApi.importRows.mockResolvedValue(report({ created: ['linux'], published: ['linux'] }));
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    await fireEvent.press(await ui.findByText('Import 1 valid rows and publish'));
    await waitFor(() => expect(mockApi.importRows).toHaveBeenCalled());
    expect(mockApi.importRows.mock.calls[0][2]).toBe('publish');
  });

  it('a books.json file shows the three-way counts and sends the raw entries in books-json format', async () => {
    const entries = [{ title_id: 'T1', verification: 'verified' }, { title_id: 'T2', verification: 'partial' }, { title_id: 'T3', verification: 'unverified' }, { title_id: 'T4', verification: 'verified' }];
    mockPick.pickTextFile.mockResolvedValue({ name: 'books.json', text: JSON.stringify(entries) });
    mockApi.importRows.mockResolvedValue(report({ created: ['T1'], published: ['T1'], verificationCounts: { verified: 2, partial: 1, unverified: 1 } }));
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    expect(await ui.findByText('books.json: 4 books. Verified 2, partial 1, unverified 1.')).toBeTruthy();
    expect(ui.getByText(/Partial and unverified books go to Needs review/)).toBeTruthy();
    await fireEvent.press(ui.getByTestId('import-publish'));
    await waitFor(() => expect(mockApi.importRows).toHaveBeenCalledWith('titleContent', entries, 'publish', 'books-json'));
    expect(await ui.findByText(/Partial and unverified items are in Needs review/)).toBeTruthy();
  });

  it('a re-import result shows why items were skipped', async () => {
    mockPick.pickTextFile.mockResolvedValue({ name: 't.csv', text: 'slug,name\nlinux,Linux\n' });
    mockApi.importRows.mockResolvedValue(report({ skipped: [{ key: 'linux', reason: 'admin_edited' }] }));
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    await fireEvent.press(await ui.findByTestId('import-draft'));
    expect(await ui.findByText('linux: skipped, edited by an admin since the last import')).toBeTruthy();
  });

  it('renders a 60 problem file without crashing and caps the list at 50', async () => {
    const csv = ['slug,name', ...Array.from({ length: 60 }, (_, i) => `Bad ${i},x`)].join('\n');
    mockPick.pickTextFile.mockResolvedValue({ name: 'many.csv', text: csv });
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    expect(await ui.findByText('many.csv: 60 rows, 0 valid, 60 with errors')).toBeTruthy();
    expect(ui.getAllByTestId('issue-row')).toHaveLength(50);
    expect(ui.getByText('and 10 more problems')).toBeTruthy();
    expect(ui.getByTestId('import-draft').props.accessibilityState?.disabled ?? ui.getByTestId('import-draft').props.disabled).toBeTruthy();
  });

  it('a server rejection table with 60 rows is capped too', async () => {
    mockPick.pickTextFile.mockResolvedValue({ name: 't.csv', text: 'slug,name\nlinux,Linux\n' });
    mockApi.importRows.mockResolvedValue(report({ rejected: Array.from({ length: 60 }, (_, i) => ({ row: i, key: `k${i}`, issues: [['title', 'required']] })) }));
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    await fireEvent.press(await ui.findByTestId('import-draft'));
    expect(await ui.findByText('and 10 more rejected rows')).toBeTruthy();
  });

  it('shows and hides the CSV template for the chosen type', async () => {
    const ui = await open();
    await fireEvent.press(ui.getByTestId('toggle-template'));
    expect(ui.getByTestId('template-text').props.children).toMatch(/^slug,name,/);
    await fireEvent.press(ui.getByTestId('mode-club'));
    expect(ui.queryByTestId('template-text')).toBeNull();
  });

  it('a bad file gives a message, not a crash', async () => {
    mockPick.pickTextFile.mockResolvedValue({ name: 'x.json', text: '{nope' });
    const ui = await open();
    await fireEvent.press(ui.getByTestId('pick-file'));
    expect(await ui.findByText('This file is not valid JSON.')).toBeTruthy();
  });

  it('register: check shows the diff, apply writes, and a too-many-missing refusal offers an explicit override', async () => {
    mockPick.pickTextFile
      .mockResolvedValueOnce({ name: 'titles.csv', text: 'Title_ID,Title\nT1,A\n' })
      .mockResolvedValueOnce({ name: 'copies.csv', text: 'Accession,Title_ID\n1,T1\n2,T1\n' });
    mockApi.registerImport
      .mockResolvedValueOnce({ applied: false, summary: { copies_new: 2, copies_missing: 0 } })
      .mockRejectedValueOnce(Object.assign(new Error('x'), { code: 'too_many_missing' }))
      .mockResolvedValueOnce({ applied: true, summary: { copies_new: 2, copies_missing: 9 } });
    const ui = await open();
    await fireEvent.press(ui.getByTestId('mode-register'));
    await fireEvent.press(ui.getByTestId('pick-titles'));
    await fireEvent.press(ui.getByTestId('pick-copies'));
    expect(await ui.findByText('Copies file: 2 rows')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('register-check'));
    expect(await ui.findByText('copies new: 2')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('register-apply'));
    expect(await ui.findByTestId('register-apply-missing')).toBeTruthy();
    expect(mockApi.registerImport).toHaveBeenLastCalledWith(expect.any(Array), expect.any(Array), true, false);
    await fireEvent.press(ui.getByTestId('register-apply-missing'));
    await waitFor(() => expect(mockApi.registerImport).toHaveBeenLastCalledWith(expect.any(Array), expect.any(Array), true, true));
    expect(await ui.findByText('Applied')).toBeTruthy();
  });
});
