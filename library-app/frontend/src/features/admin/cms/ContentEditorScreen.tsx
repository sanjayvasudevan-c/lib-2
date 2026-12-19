import React, { useState } from 'react';
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native';
import { ContentForm } from '../../../cms/ContentForm';
import { ContentType } from '../../../cms/types';
import { issueMessage } from '../../../cms/messages';
import { useCmsEditor } from './useCmsEditor';
import { useCmsSession } from './session';
import { PreviewModal } from './PreviewModal';
import { useStack } from '../../nav/SimpleStack';
import { AdminServerNote, adminServerAvailable } from './adminServer';
import { GenerateFromBook } from '../../reels/GenerateFromBook';

const Btn: React.FC<{ id: string; label: string; onPress: () => void; tone?: 'primary' | 'ok' | 'dark' | 'plain'; disabled?: boolean }> = ({ id, label, onPress, tone = 'plain', disabled }) => (
  <Pressable
    testID={id}
    disabled={disabled}
    onPress={onPress}
    className={`px-4 py-2.5 mr-2 mb-2 rounded-full ${disabled ? 'opacity-40' : ''} ${tone === 'primary' ? 'bg-sky-600' : tone === 'ok' ? 'bg-emerald-600' : tone === 'dark' ? 'bg-slate-800' : 'bg-slate-200'}`}
  >
    <Text className={`text-xs font-bold ${tone === 'plain' ? 'text-slate-700' : 'text-white'}`}>{label}</Text>
  </Pressable>
);

export const ContentEditorScreen: React.FC<{ type: ContentType; id?: string }> = ({ type, id }) => {
  const ed = useCmsEditor(type, id);
  const { role } = useCmsSession();
  const stack = useStack();
  const [preview, setPreview] = useState(false);
  const serverOk = adminServerAvailable();
  const canPublishHere = serverOk && (role !== 'club_owner' || ['article', 'podcast', 'event'].includes(type));
  const publishAtIssue = ed.issues.find((i) => i.field === 'publishAt');
  const lockedKeys = ed.ownClub !== null && ['article', 'podcast', 'event'].includes(type) ? ['clubId'] : [];

  if (!ed.loaded) return <Text className="p-4 text-sm text-slate-500">{ed.message ?? 'Loading...'}</Text>;

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 120 }} keyboardShouldPersistTaps="handled">
      <Text className="text-lg font-black text-slate-900 mb-1">{`${id || ed.id ? 'Edit' : 'New'} ${ed.spec.label.toLowerCase()}`}</Text>
      {ed.status ? <Text testID="editor-status" className="text-xs text-slate-500 mb-3">{`Status: ${ed.status.replace('_', ' ')}`}</Text> : null}
      {ed.doc?.isMock ? <Text className="text-xs text-amber-700 mb-2">Sample content</Text> : null}

      {type === 'reel' ? (
        <View className="mb-3">
          <GenerateFromBook onDraft={(draft) => ed.change({ ...ed.value, ...draft })} />
        </View>
      ) : null}

      <ContentForm spec={ed.spec} value={ed.value} onChange={ed.change} errors={ed.issues} ctx={ed.ctx} lockedKeys={lockedKeys} />

      {type !== 'settings' && type !== 'loanRules' ? (
        <View className="mb-4">
          <Text className="text-xs font-bold text-slate-700 mb-1">Publish at (optional)</Text>
          <TextInput
            testID="field-publishAt"
            value={typeof ed.value.publishAt === 'string' ? ed.value.publishAt : ''}
            onChangeText={(t) => {
              const next = { ...ed.value };
              if (t) next.publishAt = t;
              else delete next.publishAt;
              ed.change(next);
            }}
            autoCapitalize="none"
            placeholder="2027-01-15T10:00:00Z"
            placeholderTextColor="#94a3b8"
            className="bg-slate-100 text-slate-900 px-3 py-2 rounded-lg text-sm"
          />
          {publishAtIssue ? <Text testID="error-publishAt" className="text-xs text-red-600 mt-1">{issueMessage(publishAtIssue.code)}</Text> : null}
          <Text className="text-[11px] text-slate-400 mt-1">A draft with a date is published automatically after that time (UTC unless you add a zone).</Text>
        </View>
      ) : null}

      {ed.message ? <Text testID="editor-message" className="text-sm text-slate-800 mb-3">{ed.message}</Text> : null}

      <View className="flex-row flex-wrap">
        <Btn id="act-save" label="Save draft" tone="primary" disabled={ed.busy} onPress={() => void ed.act.saveDraft()} />
        {serverOk ? <Btn id="act-validate" label="Validate on server" disabled={ed.busy} onPress={() => void ed.act.validateRemote()} /> : null}
        <Btn id="act-preview" label="Preview" onPress={() => setPreview(true)} />
        {canPublishHere && ed.canPublish ? <Btn id="act-publish" label={ed.status === 'published' ? 'Republish' : 'Publish'} tone="ok" disabled={ed.busy} onPress={() => void ed.act.publish()} /> : null}
        {canPublishHere && ed.canUnpublish ? <Btn id="act-unpublish" label="Unpublish" tone="dark" disabled={ed.busy} onPress={() => void ed.act.unpublish()} /> : null}
        {ed.id ? <Btn id="act-copy" label="Save as copy" disabled={ed.busy} onPress={() => void ed.act.saveAsCopy()} /> : null}
        {ed.canDelete ? <Btn id="act-delete" label="Delete draft" disabled={ed.busy} onPress={() => void ed.act.deleteDraft().then(() => stack.pop())} /> : null}
      </View>

      <PreviewModal visible={preview} type={type} value={ed.value} onClose={() => setPreview(false)} />
    </ScrollView>
  );
};
