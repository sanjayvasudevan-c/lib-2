import React, { useCallback, useEffect, useState } from 'react';
import { Pressable, ScrollView, Switch, Text, View } from 'react-native';
import {
  getLeaderboard,
  getLeaderboardOptIn,
  getMyStats,
  getNotificationPrefs,
  NotificationPrefs,
  LeaderboardEntry,
  setLeaderboardOptIn,
  setNotificationPrefs,
  UserStats,
  xpForNextLevel
} from '../../services/statsRepository';

export const DashboardScreen: React.FC = () => {
  const [stats, setStats] = useState<UserStats | null>(null);
  const [board, setBoard] = useState<LeaderboardEntry[]>([]);
  const [optIn, setOptIn] = useState(false);
  const [prefs, setPrefs] = useState<NotificationPrefs>({ push: true, email: true });
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');

  const load = useCallback(async () => {
    setState('loading');
    try {
      const [s, b, o, p] = await Promise.all([getMyStats(), getLeaderboard(), getLeaderboardOptIn(), getNotificationPrefs()]);
      setStats(s);
      setBoard(b);
      setOptIn(o);
      setPrefs(p);
      setState('ready');
    } catch {
      setState('error');
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const toggle = async (v: boolean) => {
    setOptIn(v);
    try {
      await setLeaderboardOptIn(v);
    } catch {
      setOptIn(!v);
    }
  };

  const togglePref = async (key: keyof NotificationPrefs, v: boolean) => {
    const before = prefs;
    const next = { ...prefs, [key]: v };
    setPrefs(next);
    try {
      await setNotificationPrefs(next);
    } catch {
      setPrefs(before);
    }
  };

  if (state === 'loading') return <Text className="p-4 text-slate-500">Loading...</Text>;
  if (state === 'error') {
    return (
      <View className="p-4">
        <Text className="text-red-600">Could not load your stats.</Text>
        <Pressable onPress={load} className="mt-2"><Text className="text-sky-700 font-bold">Try again</Text></Pressable>
      </View>
    );
  }

  return (
    <ScrollView className="flex-1 bg-white" contentContainerStyle={{ padding: 16 }}>
      {stats ? (
        <>
          <View className="p-4 rounded-2xl bg-sky-50 border border-sky-200">
            <Text testID="level" className="text-2xl font-black text-slate-900">Level {stats.level}</Text>
            <Text className="text-sm text-slate-600 mt-1">{stats.xp} / {xpForNextLevel(stats.level)} XP to level {stats.level + 1}</Text>
          </View>
          <View className="flex-row mt-3">
            <View className="flex-1 p-3 mr-2 rounded-xl border border-slate-200">
              <Text testID="streak" className="text-xl font-bold text-slate-900">{stats.weekStreak}</Text>
              <Text className="text-xs text-slate-500">week streak</Text>
            </View>
            <View className="flex-1 p-3 rounded-xl border border-slate-200">
              <Text className="text-xl font-bold text-slate-900">{stats.totalReturned}</Text>
              <Text className="text-xs text-slate-500">books returned</Text>
            </View>
          </View>
          <Text className="text-sm font-bold text-slate-900 mt-4">Last week</Text>
          <Text className="text-sm text-slate-600">{stats.recap.books} book(s) returned · {stats.recap.xp} XP</Text>
          <Text className="text-sm font-bold text-slate-900 mt-4">Badges</Text>
          {stats.badges.length === 0 ? <Text className="text-sm text-slate-500">Borrow a book to earn your first badge.</Text> : (
            <View className="flex-row flex-wrap mt-1">
              {stats.badges.map((b) => (
                <View key={b.id} className="px-3 py-1 mr-2 mb-2 rounded-full bg-amber-50 border border-amber-200">
                  <Text className="text-xs font-semibold text-amber-800">{b.name}</Text>
                </View>
              ))}
            </View>
          )}
        </>
      ) : (
        <Text testID="no-stats" className="text-sm text-slate-500">
          No stats yet. Stats appear the day after your first loan.
        </Text>
      )}

      <View className="flex-row items-center justify-between mt-6">
        <Text className="text-sm font-bold text-slate-900">Show me on the leaderboard</Text>
        <Switch testID="optin" value={optIn} onValueChange={toggle} />
      </View>
      <Text className="text-xs text-slate-400">Off by default. Only your name and department are shown.</Text>
      <View className="flex-row items-center justify-between mt-4">
        <Text className="text-sm font-bold text-slate-900">Push notifications</Text>
        <Switch testID="pref-push" value={prefs.push} onValueChange={(v) => togglePref('push', v)} />
      </View>
      <View className="flex-row items-center justify-between mt-2">
        <Text className="text-sm font-bold text-slate-900">Email reminders</Text>
        <Switch testID="pref-email" value={prefs.email} onValueChange={(v) => togglePref('email', v)} />
      </View>
      <Text className="text-xs text-slate-400">Due-date reminders and overdue notices. They always appear under Notices.</Text>
      <Text className="text-sm font-bold text-slate-900 mt-4">This month's top readers</Text>
      {board.length === 0 ? <Text className="text-sm text-slate-500">Nobody on the board yet.</Text> : board.map((e, i) => (
        <Text key={`${i}-${e.name}`} className="text-sm text-slate-700 mt-1">{i + 1}. {e.name} {e.dept ? `(${e.dept})` : ''} · {e.count} book(s)</Text>
      ))}
    </ScrollView>
  );
};
