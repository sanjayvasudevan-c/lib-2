import React, { useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { API_URL } from '../../config/api';
import { APP_CONFIG } from '../../config/env';
import { AuthService } from '../../services/authService';
import { firestoreManifestSource } from '../../services/packs/manifest';
import { UserProfile } from '../../types';
import { consoleApi, JobName, SAMPLE_STEPS } from './consoleApi';
import { CONSOLE_IDENTITIES } from './identities';
import { ALL_FEATURES } from './registry';
import type { ConsoleHost, ConsoleTarget } from './types';

export interface TestConsoleProps {
  user: UserProfile;
  host: ConsoleHost;
  onClose: () => void;
  onOpen: (target: ConsoleTarget) => void;
}

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

const Button: React.FC<{ id: string; label: string; onPress: () => void; disabled?: boolean }> = ({ id, label, onPress, disabled }) => (
  <Pressable testID={id} disabled={disabled} onPress={onPress} className={`px-3 py-2 rounded-lg mr-2 mb-2 ${disabled ? 'bg-slate-100' : 'bg-sky-100'}`}>
    <Text className={`text-xs font-bold ${disabled ? 'text-slate-400' : 'text-sky-800'}`}>{label}</Text>
  </Pressable>
);

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <View className="bg-white rounded-xl p-3 mb-3">
    <Text className="text-sm font-black text-slate-900 mb-2">{title}</Text>
    {children}
  </View>
);

export const TestConsoleScreen: React.FC<TestConsoleProps> = ({ user, host, onClose, onOpen }) => {
  const [lines, setLines] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const [health, setHealth] = useState<string[] | null>(null);
  const [packs, setPacks] = useState<string>('not read yet');
  const isAdmin = user.role === 'admin';
  const log = (s: string) => setLines((l) => [...l, s]);

  const guarded = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      log(`Failed: ${errText(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const switchTo = (email: string, password: string) =>
    guarded(async () => {
      await AuthService.signOut();
      await AuthService.signInWithEmail(email, password);
    });

  const load = () =>
    guarded(async () => {
      setLines([]);
      for (const step of SAMPLE_STEPS) {
        log(`${step}: running...`);
        const out = await consoleApi.loadStep(step);
        log(`${step}: ${JSON.stringify(out.result).slice(0, 160)}`);
      }
      log('Sample data loaded.');
    });

  const clear = () =>
    guarded(async () => {
      setConfirmClear(false);
      log(`Cleared: ${JSON.stringify(await consoleApi.clearSamples())}`);
    });

  const job = (name: JobName) =>
    guarded(async () => {
      log(`${name}: ${JSON.stringify(await consoleApi.runJob(name)).slice(0, 200)}`);
    });

  const runHealth = () =>
    guarded(async () => {
      const out: string[] = [];
      try {
        const h = await consoleApi.devHealth();
        out.push(`API: ok (app env ${h.appEnv})`);
        out.push(`Database: ${h.database.ok ? 'ok' : 'FAIL'} ${String(h.database.detail)}`);
        out.push(`Pack storage: ${h.packs.ok ? 'ok' : 'FAIL'} ${String(h.packs.detail)}`);
      } catch (e) {
        out.push(`API: FAIL ${errText(e)}`);
      }
      try {
        const m = await firestoreManifestSource.get();
        const versions = m ? Object.entries(m.packs).map(([n, p]) => `${n} v${p.v}`).join(', ') : '';
        out.push(m ? `Packs manifest: ok (${versions})` : 'Packs manifest: FAIL (no manifest published yet)');
        setPacks(versions || 'none published');
      } catch (e) {
        out.push(`Packs manifest: FAIL ${errText(e)}`);
      }
      setHealth(out);
    });

  return (
    <View className="flex-1 bg-appBg">
      <View className="flex-row items-center justify-between px-4 pt-12 pb-2 bg-white border-b border-slate-200">
        <Text className="text-base font-black text-slate-900">Test console</Text>
        <Pressable testID="console-close" onPress={onClose}>
          <Text className="text-sm font-bold text-sky-700">Close</Text>
        </Pressable>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 80 }}>
        <Text className="text-xs text-amber-700 mb-3">Development build only. Uses local demo data.</Text>

        <Section title="Build info">
          <Text className="text-xs text-slate-700">{`App env: ${APP_CONFIG.APP_ENV}   Data: ${APP_CONFIG.DATA_PROVIDER}`}</Text>
          <Text className="text-xs text-slate-700">{`Backend: ${API_URL}`}</Text>
          <Text testID="console-who" className="text-xs text-slate-700">{`Signed in: ${user.email} (${user.role}${user.clubId ? `, club ${user.clubId}` : ''}) uid ${user.uid}`}</Text>
          <Text className="text-xs text-slate-700">{`Packs: ${packs}`}</Text>
        </Section>

        <Section title="Identity">
          <Text className="text-xs text-slate-500 mb-2">Signs out and signs in as the seeded account. Run the sample loader first to create them.</Text>
          <View className="flex-row flex-wrap">
            {CONSOLE_IDENTITIES.map((i) => (
              <Button key={i.key} id={`identity-${i.key}`} label={i.email === user.email ? `${i.label} (now)` : i.label} disabled={busy || i.email === user.email} onPress={() => void switchTo(i.email, i.password)} />
            ))}
          </View>
        </Section>

        <Section title="Sample data and jobs">
          {isAdmin ? (
            <View>
              <View className="flex-row flex-wrap">
                <Button id="load-samples" label="Load sample data" disabled={busy} onPress={() => void load()} />
                {!confirmClear ? (
                  <Button id="clear-samples" label="Clear sample data" disabled={busy} onPress={() => setConfirmClear(true)} />
                ) : (
                  <Button id="confirm-clear" label="Yes, clear sample data" disabled={busy} onPress={() => void clear()} />
                )}
              </View>
              <View className="flex-row flex-wrap">
                <Button id="job-morning" label="Run morning job" disabled={busy} onPress={() => void job('morning')} />
                <Button id="job-nightly" label="Run nightly job" disabled={busy} onPress={() => void job('nightly')} />
                <Button id="job-publish-due" label="Run publish-due" disabled={busy} onPress={() => void job('publish-due')} />
              </View>
            </View>
          ) : (
            <Text testID="admin-only-note" className="text-xs text-slate-500">Sign in as admin to load data and run jobs.</Text>
          )}
          {lines.map((l, i) => (
            <Text key={i} className="text-xs text-slate-800 mt-1">{l}</Text>
          ))}
        </Section>

        <Section title="Features">
          {ALL_FEATURES.map((f) => {
            const hostOk = f.target && f.host === host;
            return (
              <View key={f.id} testID={`feature-${f.id}`} className="py-2 border-b border-slate-100">
                <View className="flex-row items-center justify-between">
                  <Text className="text-sm font-bold text-slate-900 flex-1">{f.name}</Text>
                  <Text className="text-xs text-slate-500">{`${f.phase} - ${f.status}`}</Text>
                </View>
                <Text className="text-xs text-slate-600 mt-0.5">{f.howToTry}</Text>
                <View className="flex-row items-center mt-1">
                  <Button id={`open-${f.id}`} label="Open" disabled={!hostOk} onPress={() => f.target && onOpen(f.target)} />
                  {f.target && !hostOk ? <Text className="text-xs text-slate-400">{`Open from the ${f.host} side`}</Text> : null}
                  {!f.target ? <Text className="text-xs text-slate-400">{f.status === 'parked' ? 'Parked' : 'Not built yet'}</Text> : null}
                </View>
              </View>
            );
          })}
        </Section>

        <Section title="Health">
          <Button id="run-health" label="Run checks" disabled={busy} onPress={() => void runHealth()} />
          {(health ?? []).map((h, i) => (
            <Text key={i} className="text-xs text-slate-800">{h}</Text>
          ))}
        </Section>
      </ScrollView>
    </View>
  );
};
