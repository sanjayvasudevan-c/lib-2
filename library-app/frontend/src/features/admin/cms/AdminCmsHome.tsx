import React, { useEffect, useRef, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { SPECS } from '../../../cms/specs';
import { ContentType } from '../../../cms/types';
import { SimpleStack, useStack } from '../../nav/SimpleStack';
import { cmsRepository } from '../../../services/cms/cmsRepository';
import { cmsApi, PackStatus } from '../../../services/cms/cmsApi';
import { CmsSession, CmsSessionProvider, errText, typesFor, useCmsSession } from './session';
import { ContentListScreen } from './ContentListScreen';
import { ContentEditorScreen } from './ContentEditorScreen';
import { BulkImportScreen } from './BulkImportScreen';
import { TitleTopicsScreen } from './TitleTopicsScreen';
import { SettingsScreen } from './SettingsScreen';
import { TeamScreen } from './TeamScreen';
import { PacksScreen } from './PacksScreen';
// --- V6 --- Tech Weekly editor
import { TechWeeklyEditor } from './TechWeeklyEditor';
// --- V8 begin ---
import { V8_SCREENS, V8_TITLES, V8Links } from './v8';
// --- V8 end ---

type Counts = { draft: number; published: number; needs_review: number };

const Tile: React.FC<{ type: ContentType }> = ({ type }) => {
  const stack = useStack();
  const [counts, setCounts] = useState<Counts | null>(null);
  useEffect(() => {
    let live = true;
    cmsRepository.counts(type).then((c) => live && setCounts(c)).catch(() => live && setCounts(null));
    return () => {
      live = false;
    };
  }, [type]);
  return (
    <Pressable testID={`tile-${type}`} onPress={() => stack.push('list', { type })} className="bg-white rounded-xl p-3 mb-2">
      <Text className="text-sm font-bold text-slate-900">{SPECS[type].label}</Text>
      <Text className="text-xs text-slate-500 mt-0.5">
        {counts ? `${counts.draft} draft, ${counts.published} published, ${counts.needs_review} to review` : 'Counting...'}
      </Text>
    </Pressable>
  );
};

const Link: React.FC<{ id: string; label: string; onPress: () => void }> = ({ id, label, onPress }) => (
  <Pressable testID={id} onPress={onPress} className="bg-white rounded-xl p-3 mb-2">
    <Text className="text-sm font-bold text-sky-700">{label}</Text>
  </Pressable>
);

const HomeScreen: React.FC = () => {
  const stack = useStack();
  const { role } = useCmsSession();
  const [status, setStatus] = useState<PackStatus | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirmSamples, setConfirmSamples] = useState(false);
  const busy = useRef(false);
  const isAdmin = role === 'admin';
  const staff = role !== 'club_owner';

  const loadStatus = () => {
    if (!staff) return;
    cmsApi.packStatus().then(setStatus).catch(() => setStatus(null));
  };
  useEffect(loadStatus, [staff]);

  const run = async (fn: () => Promise<string>) => {
    if (busy.current) return;
    busy.current = true;
    try {
      setMessage(await fn());
      loadStatus();
    } catch (e) {
      setMessage(errText(e));
    } finally {
      busy.current = false;
    }
  };

  const versions = status ? Object.entries(status.packs).map(([n, p]) => `${n} v${p.current?.v ?? 0}`).join(', ') : null;

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 100 }}>
      <Text className="text-lg font-black text-slate-900 mb-1">Content and settings</Text>
      <Text className="text-xs text-slate-500 mb-3">
        {role === 'club_owner' ? 'Your club posts: articles, podcasts and events.' : 'Everything students see is managed here. Changes reach students after you publish.'}
      </Text>

      {typesFor(role).map((t) => <Tile key={t} type={t} />)}

      {staff ? (
        <View className="mt-3">
          <Link id="link-import" label="Bulk import" onPress={() => stack.push('import')} />
          <Link id="link-topics" label="Topics of a book" onPress={() => stack.push('titleTopics')} />
          {/* --- V6 --- */}
          <Link id="link-techweekly" label="Tech Weekly editor" onPress={() => stack.push('techWeekly')} />
          {isAdmin ? <Link id="link-settings" label="Settings" onPress={() => stack.push('settings')} /> : null}
          {isAdmin ? <Link id="link-team" label="Team and club accounts" onPress={() => stack.push('team')} /> : null}
          {isAdmin ? <Link id="link-packs" label="Published versions and rollback" onPress={() => stack.push('packs')} /> : null}
          {/* --- V8 begin --- */}
          <V8Links />
          {/* --- V8 end --- */}
        </View>
      ) : null}

      {staff ? (
        <View className="mt-3 bg-white rounded-xl p-3">
          <Text className="text-xs font-bold text-slate-700 mb-1">Student data</Text>
          <Text testID="pack-line" className="text-xs text-slate-500 mb-1">{versions ? `Published: ${versions}` : 'Versions unavailable.'}</Text>
          {status?.dirty?.length ? <Text className="text-xs text-amber-700 mb-1">{`Waiting to publish: ${status.dirty.join(', ')}`}</Text> : null}
          {isAdmin ? (
            <Pressable testID="publish-pending" onPress={() => void run(async () => `Published ${(await cmsApi.publishPending()).published.length} pack(s).`)} className="mt-1 py-2.5 rounded-full bg-emerald-600 items-center">
              <Text className="text-sm font-bold text-white">Publish all pending</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}

      {isAdmin ? (
        <View className="mt-3 bg-white rounded-xl p-3">
          <Text className="text-xs font-bold text-slate-700 mb-1">Sample content</Text>
          {!confirmSamples ? (
            <Pressable testID="remove-samples" onPress={() => setConfirmSamples(true)} className="py-2.5 rounded-full bg-slate-200 items-center">
              <Text className="text-sm font-bold text-slate-700">Remove all sample content</Text>
            </Pressable>
          ) : (
            <View>
              <Text className="text-xs text-red-700 mb-2">This hides every sample item from students. Your own content is not touched.</Text>
              <Pressable testID="confirm-remove-samples" onPress={() => { setConfirmSamples(false); void run(async () => `Removed ${(await cmsApi.removeSamples()).archived} sample item(s).`); }} className="py-2.5 rounded-full bg-red-600 items-center mb-2">
                <Text className="text-sm font-bold text-white">Yes, remove sample content</Text>
              </Pressable>
              <Pressable testID="cancel-remove-samples" onPress={() => setConfirmSamples(false)} className="py-2 items-center">
                <Text className="text-xs text-slate-500">Cancel</Text>
              </Pressable>
            </View>
          )}
        </View>
      ) : null}

      {message ? <Text testID="home-message" className="text-sm text-slate-800 mt-3">{message}</Text> : null}
    </ScrollView>
  );
};

export const SCREENS: Record<string, React.ComponentType<any>> = {
  home: HomeScreen,
  list: ContentListScreen,
  editor: ContentEditorScreen,
  import: BulkImportScreen,
  titleTopics: TitleTopicsScreen,
  settings: SettingsScreen,
  team: TeamScreen,
  packs: PacksScreen,
  techWeekly: TechWeeklyEditor, // --- V6 ---
  // --- V8 begin ---
  ...V8_SCREENS
  // --- V8 end ---
};
const TITLES: Record<string, string> = {
  home: 'Content and settings', list: 'Content', editor: 'Edit', import: 'Bulk import',
  titleTopics: 'Topics of a book', settings: 'Settings', team: 'Team', packs: 'Published versions',
  techWeekly: 'Tech Weekly editor', // --- V6 ---
  // --- V8 begin ---
  ...V8_TITLES
  // --- V8 end ---
};

export interface AdminCmsHomeProps extends CmsSession {
  onExit: () => void;
}

/** Entry point of the content screens. Loaded lazily from the admin profile tab, so students never download it. */
export const AdminCmsHome: React.FC<AdminCmsHomeProps> = ({ onExit, uid, role, clubId }) => (
  <CmsSessionProvider value={{ uid, role, clubId }}>
    <SimpleStack initial={{ name: 'home' }} screens={SCREENS} titles={TITLES} onExit={onExit} />
  </CmsSessionProvider>
);
