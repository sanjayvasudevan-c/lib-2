import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { cmsApi, PackStatus } from '../../../services/cms/cmsApi';
import { errText } from './session';

const kb = (n?: number) => (n === undefined ? '' : n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.round(n / 1024)} KB`);

export const PacksScreen: React.FC = () => {
  const [status, setStatus] = useState<PackStatus | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<{ name: string; v: number } | null>(null);
  const busy = useRef(false);

  const load = useCallback(async () => {
    try {
      setStatus(await cmsApi.packStatus());
    } catch (e) {
      setMessage(errText(e));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const run = async (fn: () => Promise<string>) => {
    if (busy.current) return;
    busy.current = true;
    setMessage(null);
    try {
      setMessage(await fn());
      await load();
    } catch (e) {
      setMessage(errText(e));
    } finally {
      busy.current = false;
    }
  };

  const names = status ? Object.keys(status.packs).sort() : [];
  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 100 }}>
      <Text className="text-lg font-black text-slate-900 mb-1">Published versions</Text>
      <Text className="text-xs text-slate-500 mb-3">What students download. The last five versions of each pack are kept, so you can go back.</Text>
      {status?.dirty?.length ? <Text className="text-xs text-amber-700 mb-2">{`Waiting to publish: ${status.dirty.join(', ')}`}</Text> : null}
      <Pressable testID="packs-publish-pending" onPress={() => void run(async () => `Published ${(await cmsApi.publishPending()).published.length} pack(s).`)} className="mb-3 py-2.5 rounded-full bg-emerald-600 items-center">
        <Text className="text-sm font-bold text-white">Publish all pending</Text>
      </Pressable>
      {message ? <Text testID="packs-message" className="text-sm text-slate-800 mb-3">{message}</Text> : null}

      {names.map((name) => {
        const p = status!.packs[name];
        const older = (p.history ?? []).filter((h) => h.v !== p.current?.v);
        return (
          <View key={name} testID={`pack-${name}`} className="bg-white rounded-xl p-3 mb-3">
            <Text className="text-sm font-bold text-slate-900">{name}</Text>
            <Text className="text-xs text-slate-600 mt-0.5">
              {p.current ? `v${p.current.v}, ${p.current.rows} rows, ${kb(p.current.bytes)}, published ${p.current.publishedAt}` : 'Not published'}
            </Text>
            <View className="flex-row mt-2">
              <Pressable testID={`rebuild-${name}`} onPress={() => void run(async () => { const r = await cmsApi.rebuild(name); return r.changed ? `${name} rebuilt as v${r.v}.` : `${name} is already up to date.`; })} className="px-3 py-1.5 mr-2 rounded-full bg-slate-100">
                <Text className="text-xs font-bold text-slate-700">Rebuild</Text>
              </Pressable>
            </View>
            {older.map((h) => (
              <View key={h.v} className="flex-row items-center justify-between mt-2">
                <Text className="text-xs text-slate-600">{`v${h.v}${(h as { publishedAt?: string }).publishedAt ? `, ${(h as { publishedAt?: string }).publishedAt}` : ''}`}</Text>
                {confirm?.name === name && confirm.v === h.v ? (
                  <Pressable testID={`confirm-rollback-${name}-${h.v}`} onPress={() => { setConfirm(null); void run(async () => { const r = await cmsApi.rollback(name, h.v); return `${name} is back on v${r.v}.`; }); }} className="px-3 py-1.5 rounded-full bg-red-600">
                    <Text className="text-xs font-bold text-white">{`Yes, roll back to v${h.v}`}</Text>
                  </Pressable>
                ) : (
                  <Pressable testID={`rollback-${name}-${h.v}`} onPress={() => setConfirm({ name, v: h.v })} className="px-3 py-1.5 rounded-full bg-slate-200">
                    <Text className="text-xs font-bold text-slate-700">Roll back</Text>
                  </Pressable>
                )}
              </View>
            ))}
          </View>
        );
      })}
      {status && names.length === 0 ? <Text className="text-sm text-slate-500">Nothing has been published yet.</Text> : null}
    </ScrollView>
  );
};
