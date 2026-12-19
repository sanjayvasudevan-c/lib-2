import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native';
import { SPECS } from '../../../cms/specs';
import { validate } from '../../../cms/validate';
import { issueMessage } from '../../../cms/messages';
import {
  addCandidate, Candidate, isInIssue, IssueItem, issueValue, manualItem, MAX_ITEMS, MIN_ITEMS, moveItem, removeItem, setNote
} from '../../../cms/techWeekly';
import { cmsApi } from '../../../services/cms/cmsApi';
import { CmsDoc, cmsRepository } from '../../../services/cms/cmsRepository';
import { techWeeklyApi } from '../../../services/cms/techWeeklyApi';
import { errText, useCmsSession } from './session';

const Btn: React.FC<{ id: string; label: string; onPress: () => void; tone?: 'green' | 'slate' | 'red'; disabled?: boolean }> = ({ id, label, onPress, tone = 'slate', disabled }) => (
  <Pressable testID={id} disabled={disabled} onPress={onPress} className={`px-3 py-2 rounded-full mr-2 mb-2 ${disabled ? 'opacity-40' : ''} ${tone === 'green' ? 'bg-emerald-600' : tone === 'red' ? 'bg-red-600' : 'bg-slate-200'}`}>
    <Text className={`text-xs font-bold ${tone === 'slate' ? 'text-slate-700' : 'text-white'}`}>{label}</Text>
  </Pressable>
);

/** Candidates of the job to an issue: pick, edit notes, reorder, add by hand, save, publish. Admins and editors only. */
export const TechWeeklyEditor: React.FC = () => {
  const session = useCmsSession();
  const [weeks, setWeeks] = useState<CmsDoc[]>([]);
  const [doc, setDoc] = useState<CmsDoc | null>(null);
  const [items, setItems] = useState<IssueItem[]>([]);
  const [title, setTitle] = useState('');
  const [intro, setIntro] = useState('');
  const [manual, setManual] = useState({ title: '', url: '', note: '' });
  const [message, setMessage] = useState<string | null>(null);
  const [issues, setIssues] = useState<string[]>([]);
  const busy = useRef(false);

  const refresh = useCallback(async () => {
    const page = await cmsRepository.listPage('weeklyIssue', { limit: 20 });
    setWeeks(page.items);
    return page.items;
  }, []);
  useEffect(() => {
    refresh().catch((e) => setMessage(errText(e)));
  }, [refresh]);

  const open = (d: CmsDoc) => {
    setDoc(d);
    setItems(Array.isArray(d.items) ? (d.items as IssueItem[]) : []);
    setTitle(String(d.title ?? ''));
    setIntro(String(d.intro ?? ''));
    setIssues([]);
    setMessage(null);
  };

  const run = async (fn: () => Promise<string | void>) => {
    if (busy.current) return;
    busy.current = true;
    try {
      const m = await fn();
      if (m) setMessage(m);
    } catch (e) {
      const list = (e as { issues?: [string, string][] }).issues ?? [];
      setMessage(list.length ? `${errText(e)} ${list.map(([f, c]) => `${f}: ${issueMessage(c)}`).join('; ')}` : errText(e));
    } finally {
      busy.current = false;
    }
  };

  const reopen = async (id: string) => {
    const fresh = (await refresh()).find((d) => d.id === id);
    if (fresh) open(fresh);
  };

  const draft = () =>
    run(async () => {
      const r = await techWeeklyApi.draftThisWeek();
      if (r.status === 'skipped') return `${r.week} is already published; nothing changed.`;
      await reopen(r.week);
      return `${r.week}: ${r.candidates} candidates (${r.status}). Nothing is published.`;
    });

  const value = () => (doc ? issueValue(doc, items, title, intro) : {});
  const check = (publishing: boolean) => {
    const found = validate(SPECS.weeklyIssue, value(), { publishing });
    setIssues(found.map((i) => `${i.field}: ${issueMessage(i.code)}`));
    return found.length === 0;
  };

  const save = () =>
    run(async () => {
      if (!doc) return;
      await cmsRepository.saveDraft('weeklyIssue', doc.id, value(), { uid: session.uid });
      await reopen(doc.id);
      return 'Saved.';
    });

  const publish = () =>
    run(async () => {
      if (!doc) return;
      if (!check(true)) return 'Fix the listed problems before publishing.';
      await cmsRepository.saveDraft('weeklyIssue', doc.id, value(), { uid: session.uid });
      const r = await cmsApi.publish('weeklyIssue', doc.id);
      await reopen(doc.id);
      return r.ok ? `Published ${doc.id}. Students see it now.` : 'Not published.';
    });

  const unpublish = () =>
    run(async () => {
      if (!doc) return;
      await cmsApi.unpublish('weeklyIssue', doc.id);
      await reopen(doc.id);
      return 'Unpublished (back to draft).';
    });

  const candidates: Candidate[] = doc && Array.isArray(doc.candidates) ? (doc.candidates as Candidate[]) : [];
  const isAdmin = session.role === 'admin' || session.role === 'editor';

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 100 }}>
      <Text className="text-lg font-black text-slate-900 mb-1">Tech Weekly editor</Text>
      <Text className="text-xs text-slate-500 mb-3">The job only drafts candidates. You choose the items and publish; nothing goes out on its own.</Text>
      {isAdmin ? <Btn id="draft-week" label="Draft this week" onPress={() => void draft()} tone="green" /> : null}

      <Text className="text-xs font-bold text-slate-700 mt-2 mb-1">Weeks</Text>
      {weeks.length === 0 ? <Text className="text-xs text-slate-500">No issues yet. Tap "Draft this week".</Text> : null}
      {weeks.map((w) => (
        <Pressable key={w.id} testID={`week-${w.id}`} onPress={() => open(w)} className={`bg-white rounded-xl p-3 mb-2 ${doc?.id === w.id ? 'border border-sky-600' : ''}`}>
          <Text className="text-sm font-bold text-slate-900">{w.id}</Text>
          <Text className="text-xs text-slate-500">{`${w.status}, ${Array.isArray(w.items) ? w.items.length : 0} items, ${Array.isArray(w.candidates) ? w.candidates.length : 0} candidates`}</Text>
        </Pressable>
      ))}

      {doc ? (
        <View className="mt-3">
          <Text className="text-xs font-bold text-slate-700 mb-1">Issue</Text>
          <TextInput testID="issue-title" value={title} onChangeText={setTitle} placeholder="Title" className="bg-white rounded-lg px-3 py-2 text-sm mb-2" />
          <TextInput testID="issue-intro" value={intro} onChangeText={setIntro} placeholder="Intro" multiline className="bg-white rounded-lg px-3 py-2 text-sm mb-2" />
          <Text className="text-xs text-slate-500 mb-1">{`${items.length} of ${MIN_ITEMS} to ${MAX_ITEMS} items`}</Text>
          {items.map((it, i) => (
            <View key={`${it.url}-${i}`} testID={`item-${i}`} className="bg-white rounded-xl p-3 mb-2">
              <Text className="text-sm font-bold text-slate-900">{`${it.kind === 'repo' ? '[repo] ' : ''}${it.title}`}</Text>
              <Text className="text-xs text-slate-500">{it.url}</Text>
              <TextInput testID={`note-${i}`} value={it.note} onChangeText={(t) => setItems(setNote(items, i, t))} multiline className="bg-slate-50 rounded-lg px-2 py-1 text-xs mt-1" />
              <Text className="text-[10px] text-slate-400">{`${it.note.length}/240`}</Text>
              <View className="flex-row mt-1">
                <Btn id={`up-${i}`} label="Up" onPress={() => setItems(moveItem(items, i, i - 1))} />
                <Btn id={`down-${i}`} label="Down" onPress={() => setItems(moveItem(items, i, i + 1))} />
                <Btn id={`remove-${i}`} label="Remove" tone="red" onPress={() => setItems(removeItem(items, i))} />
              </View>
            </View>
          ))}

          <Text className="text-xs font-bold text-slate-700 mt-2 mb-1">Candidates</Text>
          {candidates.length === 0 ? <Text className="text-xs text-slate-500 mb-2">None. Tap "Draft this week" to fetch some.</Text> : null}
          {candidates.map((c, i) => (
            <View key={c.url} testID={`candidate-${i}`} className="bg-white rounded-xl p-3 mb-2">
              <Text className="text-sm font-bold text-slate-900">{c.title}</Text>
              <Text className="text-xs text-slate-500">{`${c.kind} - ${c.source} - score ${c.score ?? 0}`}</Text>
              <Text className="text-xs text-slate-700 mt-1">{c.note}</Text>
              <Btn id={`add-${i}`} label={isInIssue(items, c) ? 'In issue' : 'Add to issue'} disabled={isInIssue(items, c) || items.length >= MAX_ITEMS} onPress={() => setItems(addCandidate(items, c))} />
            </View>
          ))}

          <Text className="text-xs font-bold text-slate-700 mt-2 mb-1">Add by hand</Text>
          <TextInput testID="manual-title" value={manual.title} onChangeText={(t) => setManual({ ...manual, title: t })} placeholder="Title" className="bg-white rounded-lg px-3 py-2 text-sm mb-1" />
          <TextInput testID="manual-url" value={manual.url} onChangeText={(t) => setManual({ ...manual, url: t })} placeholder="https://..." autoCapitalize="none" className="bg-white rounded-lg px-3 py-2 text-sm mb-1" />
          <TextInput testID="manual-note" value={manual.note} onChangeText={(t) => setManual({ ...manual, note: t })} placeholder="Why it matters (2 lines)" multiline className="bg-white rounded-lg px-3 py-2 text-sm mb-1" />
          <Btn id="manual-add" label="Add item" onPress={() => {
            const it = manualItem(manual.title, manual.url, manual.note);
            if (!it.title || !it.url || !it.note) return setMessage('Title, https link and note are needed.');
            if (items.length >= MAX_ITEMS || isInIssue(items, it)) return setMessage('Already in the issue, or the issue is full.');
            setItems([...items, it]);
            setManual({ title: '', url: '', note: '' });
          }} />

          <View className="flex-row flex-wrap mt-2">
            <Btn id="check" label="Check" onPress={() => { check(true); }} />
            <Btn id="save" label="Save draft" onPress={() => void save()} />
            <Btn id="publish" label="Publish" tone="green" onPress={() => void publish()} />
            {doc.status === 'published' ? <Btn id="unpublish" label="Unpublish" tone="red" onPress={() => void unpublish()} /> : null}
          </View>
          {issues.map((m) => <Text key={m} className="text-xs text-red-700">{m}</Text>)}
        </View>
      ) : null}
      {message ? <Text testID="weekly-message" className="text-sm text-slate-800 mt-3">{message}</Text> : null}
    </ScrollView>
  );
};
