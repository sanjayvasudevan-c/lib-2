import React, { useEffect, useState } from 'react';
import { FlatList, Pressable, Text, TextInput, View } from 'react-native';
import { useSearch } from '../../hooks/useSearch';
import { useStack } from '../nav/SimpleStack';
import { flushSearchMisses, noteSearchMiss } from '../../services/searchMisses';

export const SearchScreen: React.FC = () => {
  const stack = useStack();
  const [q, setQ] = useState('');
  const [dept, setDept] = useState<string | undefined>();
  const [availableOnly, setAvailableOnly] = useState(false);
  const { results, catalog, loading, error } = useSearch(q, { dept, availableOnly });

  // A query that still finds nothing after a pause is a miss (unfiltered only: a filter can hide a held book).
  useEffect(() => {
    if (!catalog || results.length || dept || availableOnly || !q.trim()) return;
    const id = setTimeout(() => noteSearchMiss(q), 1500);
    return () => clearTimeout(id);
  }, [catalog, q, results.length, dept, availableOnly]);
  useEffect(() => () => void flushSearchMisses(), []);

  return (
    <View className="flex-1 bg-white">
      <View className="p-4">
        <TextInput
          testID="search-input"
          value={q}
          onChangeText={setQ}
          placeholder="Title, author, topic, call no, T0001..."
          autoFocus
          className="border border-slate-300 rounded-xl px-3 py-2 text-base text-slate-900"
        />
        <View className="flex-row flex-wrap mt-2">
          <Pressable
            testID="filter-available"
            onPress={() => setAvailableOnly((v) => !v)}
            className={`px-3 py-1 mr-2 mb-2 rounded-full border ${availableOnly ? 'bg-sky-600 border-sky-600' : 'border-slate-300'}`}
          >
            <Text className={`text-xs font-semibold ${availableOnly ? 'text-white' : 'text-slate-700'}`}>Available now</Text>
          </Pressable>
          {(catalog?.departments ?? []).slice(0, 12).map((d) => (
            <Pressable
              key={d}
              onPress={() => setDept(dept === d ? undefined : d)}
              className={`px-3 py-1 mr-2 mb-2 rounded-full border ${dept === d ? 'bg-sky-600 border-sky-600' : 'border-slate-300'}`}
            >
              <Text className={`text-xs font-semibold ${dept === d ? 'text-white' : 'text-slate-700'}`}>{d}</Text>
            </Pressable>
          ))}
        </View>
      </View>
      {error ? <Text className="px-4 text-red-600">Could not load the catalog.</Text> : null}
      {loading && !catalog ? <Text className="px-4 text-slate-500">Loading catalog...</Text> : null}
      <FlatList
        data={results}
        keyExtractor={(t) => t.id}
        ListEmptyComponent={q.trim() && !loading ? <Text className="px-4 text-slate-500">No books found for "{q.trim()}".</Text> : undefined}
        renderItem={({ item }) => (
          <Pressable
            testID={`result-${item.id}`}
            onPress={() => stack.push('title', { id: item.id })}
            className="px-4 py-3 border-b border-slate-100"
          >
            <Text className="text-base font-semibold text-slate-900">{item.title}</Text>
            <Text className="text-xs text-slate-500 mt-0.5">
              {item.authors.join(', ')}{item.year ? ` · ${item.year}` : ''} · {item.issuable}/{item.copies} copies in
            </Text>
          </Pressable>
        )}
      />
    </View>
  );
};
