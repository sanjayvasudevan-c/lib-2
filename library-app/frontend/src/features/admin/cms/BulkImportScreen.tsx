import React, { useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { IMPORT_MAPS, ImportableType, RowIssue, detectFormat, mapRows, parseJsonFile, validateRows } from '../../../cms/importMaps';
import { SPECS } from '../../../cms/specs';
import { issueMessage } from '../../../cms/messages';
import { cmsApi, ImportReport } from '../../../services/cms/cmsApi';
import { parseCsv } from '../../../services/cms/csv';
import { pickTextFile } from '../../../services/cms/filePicker';
import { loadValidationCtx } from './validationCtx';
import { errText } from './session';

type Mode = ImportableType | 'register';
const MODES: Mode[] = ['topic', 'club', 'article', 'podcast', 'event', 'titleContent', 'reel', 'roadmap', 'weeklyIssue', 'register'];
const SHOW = 50;

interface RowsState { kind: 'rows'; name: string; docs: Record<string, any>[]; mapErrors: { row: number; message: string }[]; issues: RowIssue[] }
interface BooksState { kind: 'books-json'; name: string; entries: any[]; counts: Record<string, number> }
type Parsed = RowsState | BooksState | null;

const Chip: React.FC<{ id: string; label: string; on: boolean; onPress: () => void }> = ({ id, label, on, onPress }) => (
  <Pressable testID={id} onPress={onPress} className={`px-3 py-1.5 mr-2 mb-2 rounded-full ${on ? 'bg-sky-600' : 'bg-slate-200'}`}>
    <Text className={`text-xs font-bold ${on ? 'text-white' : 'text-slate-700'}`}>{label}</Text>
  </Pressable>
);
const Action: React.FC<{ id: string; label: string; onPress: () => void; disabled?: boolean; tone?: 'primary' | 'ok' }> = ({ id, label, onPress, disabled, tone = 'primary' }) => (
  <Pressable testID={id} disabled={disabled} onPress={onPress} className={`mb-2 py-2.5 rounded-full items-center ${disabled ? 'bg-slate-300' : tone === 'ok' ? 'bg-emerald-600' : 'bg-sky-600'}`}>
    <Text className="text-sm font-bold text-white">{label}</Text>
  </Pressable>
);

export const ReportView: React.FC<{ report: ImportReport }> = ({ report }) => (
  <View testID="import-report" className="bg-white rounded-xl p-3 mt-3">
    <Text className="text-sm font-bold text-slate-900 mb-1">Import result</Text>
    <Text className="text-xs text-slate-700">{`Created ${report.created.length}, updated ${report.updated.length}, unchanged ${report.unchanged.length}, skipped ${report.skipped.length}, rejected ${report.rejected.length}, published ${report.published.length}`}</Text>
    {report.skipped.slice(0, SHOW).map((s) => (
      <Text key={s.key} className="text-xs text-amber-700 mt-1">{`${s.key}: skipped, ${s.reason === 'admin_edited' ? 'edited by an admin since the last import' : s.reason}`}</Text>
    ))}
    {report.rejected.slice(0, SHOW).map((r, i) => (
      <Text key={i} className="text-xs text-red-700 mt-1">{`Row ${r.row + 1}${r.key ? ` (${r.key})` : ''}: ${r.issues.map(([f, c]) => `${f || 'row'} ${issueMessage(c)}`).join(' ')}`}</Text>
    ))}
    {report.rejected.length > SHOW ? <Text className="text-xs text-slate-500 mt-1">{`and ${report.rejected.length - SHOW} more rejected rows`}</Text> : null}
    {report.publishFailed.slice(0, SHOW).map((p) => (
      <Text key={p.key} className="text-xs text-red-700 mt-1">{`${p.key}: not published. ${p.issues.map(([f, c]) => `${f} ${issueMessage(c)}`).join(' ')}`}</Text>
    ))}
    {report.verificationCounts ? (
      <Text className="text-xs text-slate-600 mt-1">{`Verified ${(report.verificationCounts as any).verified}, partial ${(report.verificationCounts as any).partial}, unverified ${(report.verificationCounts as any).unverified}. Partial and unverified items are in Needs review.`}</Text>
    ) : null}
  </View>
);

export const BulkImportScreen: React.FC = () => {
  const [mode, setMode] = useState<Mode>('topic');
  const [parsed, setParsed] = useState<Parsed>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showTemplate, setShowTemplate] = useState(false);
  const [reg, setReg] = useState<{ titles?: any[]; copies?: any[]; diff?: Record<string, number>; applied?: boolean; needsAllow?: boolean }>({});

  const reset = (m: Mode) => {
    setMode(m);
    setParsed(null);
    setReport(null);
    setMessage(null);
    setReg({});
    setShowTemplate(false);
  };

  const readRows = async (text: string, name: string): Promise<Record<string, any>[]> => {
    if (/\.csv$/i.test(name) || (!/\.json$/i.test(name) && !/^\s*[[{]/.test(text))) {
      const { rows, errors } = await parseCsv(text);
      if (errors.length) setMessage(errors.slice(0, 3).join(' '));
      return rows;
    }
    const json = parseJsonFile(text) as any;
    return Array.isArray(json) ? json : Array.isArray(json?.rows) ? json.rows : [];
  };

  const choose = async () => {
    setMessage(null);
    setReport(null);
    try {
      const file = await pickTextFile();
      if (!file) return;
      const isJson = /\.json$/i.test(file.name) || /^\s*[[{]/.test(file.text);
      if (isJson) {
        const json = parseJsonFile(file.text);
        const fmt = detectFormat(json);
        if (fmt === 'books-json') {
          setMode('titleContent');
          const entries = json as any[];
          const counts = { verified: 0, partial: 0, unverified: 0 } as Record<string, number>;
          for (const e of entries) if (counts[e?.verification] !== undefined) counts[e.verification]++;
          return setParsed({ kind: 'books-json', name: file.name, entries, counts });
        }
        if (fmt === 'register') {
          setMode('register');
          const o = json as { titles: any[]; copies: any[] };
          return setReg({ titles: o.titles, copies: o.copies });
        }
        if (mode === 'register') return setMessage('For the register, choose a JSON file with "titles" and "copies".');
        if (fmt === 'unknown') return setMessage('This file does not look like rows, books.json or a register export.');
      }
      if (mode === 'register') return setMessage('For the register, choose a JSON file with "titles" and "copies", or pick the two files above.');
      const raw = await readRows(file.text, file.name);
      const { docs, errors } = mapRows(mode as ImportableType, raw);
      const ctx = await loadValidationCtx();
      setParsed({ kind: 'rows', name: file.name, docs, mapErrors: errors, issues: validateRows(mode as ImportableType, docs, ctx) });
    } catch (e) {
      setMessage(errText(e));
    }
  };

  const chooseRegister = async (which: 'titles' | 'copies') => {
    setMessage(null);
    try {
      const file = await pickTextFile();
      if (!file) return;
      const rows = await readRows(file.text, file.name);
      setReg((r) => ({ ...r, [which]: rows, diff: undefined, applied: false }));
    } catch (e) {
      setMessage(errText(e));
    }
  };

  const importRows = async (publish: boolean) => {
    if (busy || !parsed) return;
    setBusy(true);
    setMessage(null);
    try {
      if (parsed.kind === 'books-json') {
        setReport(await cmsApi.importRows('titleContent', parsed.entries, publish ? 'publish' : 'draft', 'books-json'));
      } else {
        const bad = new Set(parsed.issues.map((i) => i.row));
        const valid = parsed.docs.filter((_, i) => !bad.has(i + 1));
        setReport(await cmsApi.importRows(mode as ImportableType, valid, publish ? 'publish' : 'draft', 'rows'));
      }
    } catch (e) {
      setMessage(errText(e));
    } finally {
      setBusy(false);
    }
  };

  const registerCall = async (apply: boolean, allowMissing = false) => {
    if (busy || !reg.titles || !reg.copies) return;
    setBusy(true);
    setMessage(null);
    try {
      const r = await cmsApi.registerImport(reg.titles, reg.copies, apply, allowMissing);
      setReg((cur) => ({ ...cur, diff: r.summary, applied: r.applied, needsAllow: false }));
    } catch (e) {
      if ((e as { code?: string }).code === 'too_many_missing') setReg((cur) => ({ ...cur, needsAllow: true }));
      setMessage(errText(e));
    } finally {
      setBusy(false);
    }
  };

  const validCount = parsed?.kind === 'rows' ? parsed.docs.length - new Set(parsed.issues.map((i) => i.row)).size : 0;

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 100 }}>
      <Text className="text-lg font-black text-slate-900 mb-2">Bulk import</Text>
      <Text className="text-xs text-slate-500 mb-3">Choose what you are importing, then pick a CSV or JSON file. Nothing is saved until you press an import button.</Text>
      <View className="flex-row flex-wrap">
        {MODES.map((m) => (
          <Chip key={m} id={`mode-${m}`} label={m === 'register' ? 'Accession register' : SPECS[m].label} on={mode === m} onPress={() => reset(m)} />
        ))}
      </View>

      {mode === 'register' ? (
        <View>
          <Action id="pick-titles" label={reg.titles ? `Titles file: ${reg.titles.length} rows` : 'Choose titles file (CSV or JSON)'} onPress={() => void chooseRegister('titles')} />
          <Action id="pick-copies" label={reg.copies ? `Copies file: ${reg.copies.length} rows` : 'Choose copies file (CSV or JSON)'} onPress={() => void chooseRegister('copies')} />
          <Pressable testID="pick-register-json" onPress={() => void choose().then(() => undefined)} className="mb-3"><Text className="text-xs text-sky-700 font-bold">Or choose one JSON file with both lists</Text></Pressable>
          <Action id="register-check" label="Check changes" disabled={busy || !reg.titles || !reg.copies} onPress={() => void registerCall(false)} />
          {reg.diff ? (
            <View testID="register-diff" className="bg-white rounded-xl p-3 mb-2">
              <Text className="text-sm font-bold text-slate-900 mb-1">{reg.applied ? 'Applied' : 'What would change'}</Text>
              {Object.entries(reg.diff).map(([k, v]) => <Text key={k} className="text-xs text-slate-700">{`${k.replace(/_/g, ' ')}: ${v}`}</Text>)}
              <Text className="text-[11px] text-slate-500 mt-1">Copies that are in the system but missing from the file are only reported, never deleted.</Text>
            </View>
          ) : null}
          {reg.diff && !reg.applied ? <Action id="register-apply" tone="ok" label="Apply" disabled={busy} onPress={() => void registerCall(true)} /> : null}
          {reg.needsAllow ? <Action id="register-apply-missing" tone="ok" label="Apply anyway (many copies are missing from the file)" disabled={busy} onPress={() => void registerCall(true, true)} /> : null}
        </View>
      ) : (
        <View>
          <Action id="pick-file" label="Choose file" onPress={() => void choose()} />
          <Pressable testID="toggle-template" onPress={() => setShowTemplate((v) => !v)} className="mb-2">
            <Text className="text-xs text-sky-700 font-bold">{showTemplate ? 'Hide CSV template' : 'Show CSV template'}</Text>
          </Pressable>
          {showTemplate ? <Text testID="template-text" selectable className="text-[11px] bg-white p-2 rounded-lg text-slate-700 mb-3">{IMPORT_MAPS[mode].template()}</Text> : null}
        </View>
      )}

      {message ? <Text testID="import-message" className="text-sm text-red-700 mb-2">{message}</Text> : null}

      {parsed?.kind === 'rows' ? (
        <View>
          <Text testID="rows-summary" className="text-sm text-slate-800 mb-1">{`${parsed.name}: ${parsed.docs.length} rows, ${validCount} valid, ${parsed.docs.length - validCount} with errors`}</Text>
          {parsed.mapErrors.slice(0, SHOW).map((e, i) => <Text key={i} className="text-xs text-red-700">{e.row ? `Row ${e.row}: ${e.message}` : e.message}</Text>)}
          {parsed.issues.slice(0, SHOW).map((i, k) => <Text key={k} testID="issue-row" className="text-xs text-red-700">{`Row ${i.row}, ${i.field || 'row'}: ${issueMessage(i.code)}`}</Text>)}
          {parsed.issues.length > SHOW ? <Text className="text-xs text-slate-500">{`and ${parsed.issues.length - SHOW} more problems`}</Text> : null}
          <View className="mt-3">
                            <Action id="import-draft" label={`Import ${validCount} valid rows as drafts`} disabled={busy || validCount === 0} onPress={() => void importRows(false)} />
              <Action id="import-publish" tone="ok" label={`Import ${validCount} valid rows and publish`} disabled={busy || validCount === 0} onPress={() => void importRows(true)} />
          </View>
        </View>
      ) : null}

      {parsed?.kind === 'books-json' ? (
        <View>
          <Text testID="books-counts" className="text-sm text-slate-800 mb-1">{`${parsed.name}: ${parsed.entries.length} books. Verified ${parsed.counts.verified}, partial ${parsed.counts.partial}, unverified ${parsed.counts.unverified}.`}</Text>
          <Text className="text-xs text-slate-500 mb-2">Only verified books can be published. Partial and unverified books go to Needs review for you to check.</Text>
                        <Action id="import-draft" label="Import as drafts and review" disabled={busy} onPress={() => void importRows(false)} />
            <Action id="import-publish" tone="ok" label="Import and publish the verified books" disabled={busy} onPress={() => void importRows(true)} />
        </View>
      ) : null}

      {report ? <ReportView report={report} /> : null}
    </ScrollView>
  );
};
