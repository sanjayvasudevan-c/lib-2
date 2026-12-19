import React, { useCallback, useEffect, useState } from 'react';
import { FlatList, Linking, Pressable, Text, TextInput, View } from 'react-native';
import { useStack } from '../nav/SimpleStack';
import { flushSearchMisses, noteNotHeld } from '../../services/searchMisses';
import { LANE_ROUTES } from '../explore/lanes';
import { AnswerView } from './AnswerView';
import {
  AskContext,
  AskResponse,
  ChipAction,
  EMPTY_CONTEXT,
  FALLBACK_MESSAGE,
  ask,
  isLocalFallback,
  runConfirmed
} from '../../services/assistantClient';

type Msg = { id: number; role: 'user' | 'bot' | 'note'; text?: string; resp?: AskResponse };

const ROUTE_FOR: Record<string, string> = { open_roadmap: 'roadmaps', open_post: 'clubs', open_weekly: 'techweekly' };

/** Plain chat list. History lives in component state only: closing the screen forgets everything (nothing is stored). */
export const AssistantScreen: React.FC = () => {
  const stack = useStack();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [ctx, setCtx] = useState<AskContext>(EMPTY_CONTEXT);

  const push = useCallback((m: Omit<Msg, 'id'>) => setMsgs((l) => [...l, { ...m, id: l.length + 1 }]), []);

  const send = useCallback(
    async (q: string) => {
      const t = q.trim();
      if (!t || busy) return;
      setText('');
      push({ role: 'user', text: t });
      setBusy(true);
      const r = await ask(t, ctx);
      setBusy(false);
      if (isLocalFallback(r)) {
        push({ role: 'note', text: FALLBACK_MESSAGE[r.reason] });
        return;
      }
      setCtx(r.context);
      if (r.notHeld) noteNotHeld(r.notHeld);
      push({ role: 'bot', resp: r });
    },
    [busy, ctx, push]
  );

  const onAction = useCallback(
    (a: ChipAction) => {
      if (a.type === 'ask') return void send(a.q);
      if (a.type === 'open_title' || a.type === 'show_on_map') {
        if ('titleId' in a && a.titleId) stack.push('title', { id: a.titleId });
        else push({ role: 'note', text: 'Open Search to browse this section.' });
        return;
      }
      if (a.type === 'search_catalog') return stack.push('search');
      if (a.type === 'open_url') return void Linking.openURL(a.url);
      if (a.type === 'open_loans') return push({ role: 'note', text: 'Your loans are in the Collections tab of the map.' });
      const key = ROUTE_FOR[a.type];
      if (key && LANE_ROUTES[key]) return stack.push(key);
      push({ role: 'note', text: 'That screen is not available yet.' });
    },
    [push, send, stack]
  );

  const onConfirm = useCallback(
    async (a: ChipAction) => {
      try {
        await runConfirmed(a);
        push({ role: 'note', text: a.type === 'request_book' ? 'Request sent to the librarians.' : 'Stage added.' });
      } catch {
        push({ role: 'note', text: 'Could not save that right now. Try again later.' });
      }
    },
    [push]
  );

  useEffect(() => () => void flushSearchMisses(), []);

  return (
    <View className="flex-1 bg-white">
      <FlatList
        data={msgs}
        keyExtractor={(m) => String(m.id)}
        contentContainerClassName="p-4"
        ListEmptyComponent={
          <View>
            <Text className="text-slate-500 mb-2">Ask about books, shelves, roadmaps, clubs or Tech Weekly. Answers come from the library's own data.</Text>
            {['Books on operating systems', 'Where is Engineering Thermodynamics', 'Any events this week'].map((q) => (
              <Pressable key={q} onPress={() => send(q)} className="px-3 py-1 mb-2 rounded-full border border-slate-300 self-start">
                <Text className="text-xs font-semibold text-slate-700">{q}</Text>
              </Pressable>
            ))}
          </View>
        }
        renderItem={({ item }) =>
          item.role === 'user' ? (
            <View className="self-end bg-sky-600 rounded-2xl px-3 py-2 mb-2 max-w-[85%]">
              <Text className="text-white text-sm">{item.text}</Text>
            </View>
          ) : item.role === 'note' ? (
            <Text className="text-xs text-slate-500 mb-2">{item.text}</Text>
          ) : (
            <View className="self-start bg-slate-100 rounded-2xl px-3 py-2 mb-2 max-w-[95%]">
              <AnswerView resp={item.resp!} onAction={onAction} onConfirm={onConfirm} />
            </View>
          )
        }
      />
      {busy ? <Text className="px-4 text-slate-500">Thinking...</Text> : null}
      <View className="flex-row p-3 border-t border-slate-200">
        <TextInput
          testID="assistant-input"
          value={text}
          onChangeText={setText}
          onSubmitEditing={() => send(text)}
          maxLength={300}
          placeholder="Ask the librarian..."
          className="flex-1 border border-slate-300 rounded-xl px-3 py-2 text-base text-slate-900"
        />
        <Pressable testID="assistant-send" onPress={() => send(text)} className="ml-2 px-4 justify-center rounded-xl bg-sky-600">
          <Text className="text-white font-semibold">Ask</Text>
        </Pressable>
      </View>
    </View>
  );
};
