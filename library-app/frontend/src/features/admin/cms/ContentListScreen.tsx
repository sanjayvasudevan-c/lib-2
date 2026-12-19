import React, { useRef, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { SPECS } from '../../../cms/specs';
import { ContentType } from '../../../cms/types';
import { useStack } from '../../nav/SimpleStack';
import { CmsDoc } from '../../../services/cms/cmsRepository';
import { cmsApi } from '../../../services/cms/cmsApi';
import { StatusFilter, useCmsList } from './useCmsList';
import { errText, useCmsSession } from './session';

const FILTERS: { key: StatusFilter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'draft', label: 'Draft' },
  { key: 'published', label: 'Published' },
  { key: 'needs_review', label: 'Needs review' },
  { key: 'archived', label: 'Archived' }
];

const titleOf = (type: ContentType, d: CmsDoc) => String(d[SPECS[type].titleKey] ?? d.id);
const changedSincePublish = (d: CmsDoc) => d.status === 'published' && !!d.publishedAt && d.updatedAt > d.publishedAt;

const Badge: React.FC<{ text: string; tone?: 'amber' | 'sky' | 'slate' }> = ({ text, tone = 'slate' }) => (
  <View className={`px-2 py-0.5 mr-1 rounded-full ${tone === 'amber' ? 'bg-amber-100' : tone === 'sky' ? 'bg-sky-100' : 'bg-slate-200'}`}>
    <Text className={`text-[10px] font-bold ${tone === 'amber' ? 'text-amber-800' : tone === 'sky' ? 'text-sky-800' : 'text-slate-600'}`}>{text}</Text>
  </View>
);

export const ContentListScreen: React.FC<{ type: ContentType }> = ({ type }) => {
  const stack = useStack();
  const { role } = useCmsSession();
  const list = useCmsList(type);
  const [selected, setSelected] = useState<string[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const busy = useRef(false);
  const spec = SPECS[type];
  const canPublish = role !== 'club_owner' || ['article', 'podcast', 'event'].includes(type);

  const run = async (fn: () => Promise<unknown>, done: string) => {
    if (busy.current) return; // double taps while a request is in flight do nothing
    busy.current = true;
    setMessage(null);
    try {
      await fn();
      setMessage(done);
      setSelected([]);
      await list.refresh();
    } catch (e) {
      const issues = (e as { issues?: [string, string][] }).issues ?? [];
      setMessage(issues.length ? `${errText(e)} ${issues.map(([f]) => f).join(', ')}` : errText(e));
    } finally {
      busy.current = false;
    }
  };

  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 80 }}>
      <View className="flex-row items-center justify-between mb-3">
        <Text className="text-lg font-black text-slate-900">{spec.label}</Text>
        <Pressable testID="list-new" onPress={() => stack.push('editor', { type })} className="px-4 py-2 rounded-full bg-sky-600">
          <Text className="text-xs font-bold text-white">New</Text>
        </Pressable>
      </View>

      <View className="flex-row flex-wrap mb-2">
        {FILTERS.map((f) => (
          <Pressable
            key={f.key}
            testID={`filter-${f.key}`}
            onPress={() => {
              setSelected([]);
              list.setFilter(f.key);
            }}
            className={`px-3 py-1.5 mr-2 mb-2 rounded-full ${list.filter === f.key ? 'bg-sky-600' : 'bg-slate-200'}`}
          >
            <Text className={`text-xs font-bold ${list.filter === f.key ? 'text-white' : 'text-slate-700'}`}>{f.label}</Text>
          </Pressable>
        ))}
      </View>

      {message ? <Text testID="list-message" className="text-xs text-slate-700 mb-2">{message}</Text> : null}
      {list.error ? <Text className="text-xs text-red-600 mb-2">{list.error}</Text> : null}

      {list.filter === 'needs_review' && canPublish && list.items.length > 0 ? (
        <Pressable
          testID="approve-selected"
          disabled={selected.length === 0}
          onPress={() => void run(() => cmsApi.approve(type, selected), `Approved ${selected.length}.`)}
          className={`mb-3 py-2.5 rounded-full items-center ${selected.length ? 'bg-emerald-600' : 'bg-slate-300'}`}
        >
          <Text className="text-sm font-bold text-white">{`Approve selected (${selected.length})`}</Text>
        </Pressable>
      ) : null}

      {list.items.map((d) => (
        <View key={d.id} className="bg-white rounded-xl p-3 mb-2">
          <View className="flex-row items-center">
            {list.filter === 'needs_review' && canPublish ? (
              <Pressable testID={`select-${d.id}`} onPress={() => toggle(d.id)} className="mr-3">
                <Text className="text-xs font-bold text-sky-700">{selected.includes(d.id) ? '[x]' : '[ ]'}</Text>
              </Pressable>
            ) : null}
            <Text className="flex-1 text-sm font-bold text-slate-900" numberOfLines={2}>{titleOf(type, d)}</Text>
          </View>
          <View className="flex-row flex-wrap mt-1">
            <Badge text={d.status.replace('_', ' ')} tone={d.status === 'published' ? 'sky' : 'slate'} />
            {d.isMock ? <Badge text="Sample" tone="amber" /> : null}
            {changedSincePublish(d) ? <Badge text="Changed since publish" tone="amber" /> : null}
            {d.publishAt && d.status !== 'published' ? <Badge text={`Scheduled ${d.publishAt}`} /> : null}
          </View>
          <View className="flex-row mt-2">
            <Pressable testID={`edit-${d.id}`} onPress={() => stack.push('editor', { type, id: d.id })} className="px-3 py-1.5 mr-2 rounded-full bg-slate-100">
              <Text className="text-xs font-bold text-slate-700">Edit</Text>
            </Pressable>
            {canPublish && d.status !== 'published' && d.status !== 'archived' ? (
              <Pressable testID={`publish-${d.id}`} onPress={() => void run(() => cmsApi.publish(type, d.id), 'Published.')} className="px-3 py-1.5 mr-2 rounded-full bg-emerald-600">
                <Text className="text-xs font-bold text-white">Publish</Text>
              </Pressable>
            ) : null}
            {canPublish && d.status === 'published' ? (
              <Pressable testID={`unpublish-${d.id}`} onPress={() => void run(() => cmsApi.unpublish(type, d.id), 'Unpublished.')} className="px-3 py-1.5 mr-2 rounded-full bg-slate-700">
                <Text className="text-xs font-bold text-white">Unpublish</Text>
              </Pressable>
            ) : null}
          </View>
        </View>
      ))}

      {!list.loading && list.items.length === 0 && !list.error ? <Text className="text-sm text-slate-500">Nothing here yet.</Text> : null}
      {list.loading ? <Text className="text-xs text-slate-500">Loading...</Text> : null}
      {list.hasMore ? (
        <Pressable testID="load-more" onPress={() => void list.loadMore()} className="mt-2 py-2.5 rounded-full bg-slate-200 items-center">
          <Text className="text-sm font-bold text-slate-700">Load more</Text>
        </Pressable>
      ) : null}
    </ScrollView>
  );
};
