import React, { useEffect, useState } from 'react';
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native';
import { cmsRepository } from '../../../services/cms/cmsRepository';
import { cmsApi } from '../../../services/cms/cmsApi';
import { useStack } from '../../nav/SimpleStack';
import { errText } from './session';

const ROLES = [
  { key: 'student', label: 'Student (no access)' },
  { key: 'editor', label: 'Editor' },
  { key: 'club_owner', label: 'Club owner' },
  { key: 'admin', label: 'Admin' }
] as const;

export const TeamScreen: React.FC = () => {
  const stack = useStack();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<(typeof ROLES)[number]['key']>('editor');
  const [clubId, setClubId] = useState<string | null>(null);
  const [clubs, setClubs] = useState<string[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    cmsRepository.allIds('clubs').then((c) => live && setClubs(c)).catch(() => live && setClubs([]));
    return () => {
      live = false;
    };
  }, []);

  const needsClub = role === 'club_owner' && !clubId;
  const valid = /\S+@\S+\.\S+/.test(email.trim()) && !needsClub;

  const submit = async () => {
    if (busy || !valid) return;
    setBusy(true);
    setMessage(null);
    try {
      await cmsApi.setRole({ email: email.trim(), role, ...(role === 'club_owner' ? { clubId: clubId! } : {}) });
      setMessage(`Done. ${email.trim()} is now ${role.replace('_', ' ')}. The change applies the next time they sign in.`);
    } catch (e) {
      setMessage(errText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <ScrollView className="flex-1 bg-appBg" contentContainerStyle={{ padding: 16, paddingBottom: 100 }} keyboardShouldPersistTaps="handled">
      <Text className="text-lg font-black text-slate-900 mb-1">Team and club accounts</Text>
      <Text className="text-xs text-slate-500 mb-4">Give a person a role by email. They must have signed in to the app once. Changes apply at their next sign-in.</Text>

        <>
      <Text className="text-xs font-bold text-slate-700 mb-1">Email</Text>
      <TextInput testID="team-email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" placeholder="name@college.edu" placeholderTextColor="#94a3b8" className="bg-white text-slate-900 px-3 py-2 rounded-lg text-sm mb-3" />

      <Text className="text-xs font-bold text-slate-700 mb-1">Role</Text>
      <View className="flex-row flex-wrap mb-2">
        {ROLES.map((r) => (
          <Pressable key={r.key} testID={`role-${r.key}`} onPress={() => setRole(r.key)} className={`px-3 py-1.5 mr-2 mb-2 rounded-full ${role === r.key ? 'bg-sky-600' : 'bg-slate-200'}`}>
            <Text className={`text-xs font-bold ${role === r.key ? 'text-white' : 'text-slate-700'}`}>{r.label}</Text>
          </Pressable>
        ))}
      </View>

      {role === 'club_owner' ? (
        <View className="mb-2">
          <Text className="text-xs font-bold text-slate-700 mb-1">Club</Text>
          {clubs.length === 0 ? <Text className="text-xs text-slate-500">No clubs yet. Create the club first.</Text> : null}
          <View className="flex-row flex-wrap">
            {clubs.map((c) => (
              <Pressable key={c} testID={`club-${c}`} onPress={() => setClubId(c)} className={`px-3 py-1.5 mr-2 mb-2 rounded-full ${clubId === c ? 'bg-sky-600' : 'bg-slate-200'}`}>
                <Text className={`text-xs font-bold ${clubId === c ? 'text-white' : 'text-slate-700'}`}>{c}</Text>
              </Pressable>
            ))}
          </View>
          {needsClub ? <Text testID="club-required" className="text-xs text-red-600">Pick the club this person owns.</Text> : null}
        </View>
      ) : null}

      {message ? <Text testID="team-message" className="text-sm text-slate-800 my-2">{message}</Text> : null}
      <Pressable testID="team-submit" disabled={!valid || busy} onPress={() => void submit()} className={`mt-2 py-3 rounded-full items-center ${valid && !busy ? 'bg-sky-600' : 'bg-slate-300'}`}>
        <Text className="text-sm font-bold text-white">Save role</Text>
      </Pressable>
        </>

      <Pressable testID="team-clubs" onPress={() => stack.push('list', { type: 'club' })} className="mt-6 bg-white rounded-xl p-3">
        <Text className="text-sm font-bold text-sky-700">Manage clubs</Text>
        <Text className="text-xs text-slate-500">Create, edit and publish club pages.</Text>
      </Pressable>
    </ScrollView>
  );
};
