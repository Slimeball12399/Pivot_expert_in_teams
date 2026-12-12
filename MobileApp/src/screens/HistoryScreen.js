import { Feather } from '@expo/vector-icons';
import { router } from 'expo-router';
import { FlatList, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { LoadErrorState } from '../components/LoadErrorState';
import { ScreenContainer } from '../components/ScreenContainer';
import { SessionRow } from '../components/SessionRow';
import { SessionRowSkeleton } from '../components/SessionRowSkeleton';
import { useSessionHistory } from '../hooks/useSessionHistory';
import { useTheme } from '../providers/ThemeProvider';

const FILTERS = [
  { key: 'all', label: 'All', countKey: 'all' },
  { key: 'counted', label: 'Counted', countKey: 'counted' },
  { key: 'not_counted', label: 'Not counted', countKey: 'notCounted' },
];

export function HistoryScreen() {
  const { theme } = useTheme();
  const { sessions, counts, loading, loadError, searchText, setSearchText, filter, setFilter } = useSessionHistory();

  return (
    <ScreenContainer edges={['top', 'left', 'right']}>
      <Text style={theme.styles.text.title}>Sessions</Text>

      <View style={[styles.searchRow, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        <Feather name="search" size={theme.sizes.icon.inline} color={theme.colors.textSecondary} />
        <TextInput
          value={searchText}
          onChangeText={setSearchText}
          placeholder="Search by date or trainer"
          placeholderTextColor={theme.colors.placeholder}
          style={[styles.searchInput, { color: theme.colors.text }]}
        />
      </View>

      <View style={styles.filterRow}>
        {FILTERS.map(({ key, label, countKey }) => {
          const active = filter === key;
          return (
            <Pressable
              key={key}
              onPress={() => setFilter(key)}
              style={[
                styles.filterPill,
                active
                  ? { backgroundColor: theme.colors.primary }
                  : { borderWidth: 1, borderColor: theme.colors.border },
              ]}
            >
              <Text style={[styles.filterText, { color: active ? theme.colors.primaryText : theme.colors.text }]}>
                {label} {counts[countKey]}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {loadError ? (
        <LoadErrorState message={loadError} />
      ) : loading ? (
        <>
          <SessionRowSkeleton />
          <SessionRowSkeleton />
          <SessionRowSkeleton />
        </>
      ) : sessions.length === 0 ? (
        <Text style={[styles.empty, { color: theme.colors.textSecondary }]}>
          {searchText ? 'No sessions match your search.' : 'Your past sessions will show up here once you’ve trained.'}
        </Text>
      ) : (
        <FlatList
          data={sessions}
          keyExtractor={(session) => session.id}
          renderItem={({ item }) => (
            <SessionRow session={item} onPress={() => router.push(`/session/${item.id}`)} />
          )}
          showsVerticalScrollIndicator={false}
        />
      )}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  searchRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderWidth: 1,
    borderRadius: 12,
    paddingHorizontal: 14,
    marginTop: 16,
  },
  searchInput: {
    flex: 1,
    fontSize: 15,
    paddingVertical: 12,
  },
  filterRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 14,
    marginBottom: 16,
  },
  filterPill: {
    borderRadius: 16,
    paddingVertical: 8,
    paddingHorizontal: 12,
  },
  filterText: {
    fontSize: 13,
    fontWeight: '700',
  },
  empty: {
    marginTop: 12,
    fontSize: 14,
    lineHeight: 20,
  },
});
