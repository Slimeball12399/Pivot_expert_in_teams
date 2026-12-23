import { Feather } from '@expo/vector-icons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { dateBadge } from '../utils/format';

export function SessionRow({ session, onPress }) {
  const { theme } = useTheme();
  const { month, day } = dateBadge(session.date);

  return (
    <Pressable
      onPress={onPress}
      style={[
        styles.row,
        { backgroundColor: theme.colors.surface },
        !session.counted && { borderWidth: 1, borderStyle: 'dashed', borderColor: theme.colors.border },
      ]}
    >
      <View style={[styles.dateBadge, { backgroundColor: theme.colors.primary }]}>
        <Text style={[styles.dateMonth, { color: theme.colors.primaryText }]}>{month}</Text>
        <Text style={[styles.dateDay, { color: theme.colors.primaryText }]}>{day}</Text>
      </View>
      <View style={styles.rowText}>
        <Text style={[styles.title, { color: theme.colors.text }]}>{session.title}</Text>
        <Text style={[styles.subtitle, { color: theme.colors.textSecondary }]}>
          {session.durationMinutes != null ? `${session.durationMinutes} min` : '-- min'}
          {' · '}
          {session.talkCount} {session.talkCount === 1 ? 'talk' : 'talks'}
        </Text>
        {session.counted ? (
          <View style={styles.scoreRow}>
            <View style={[styles.dot, { backgroundColor: theme.colors.danger }]} />
            <Text style={[styles.score, { color: theme.colors.text }]}>
              Speech {session.speechScore != null ? session.speechScore : '--'}
            </Text>
            <View style={[styles.dot, styles.dotGap, { backgroundColor: theme.colors.stability }]} />
            <Text style={[styles.score, { color: theme.colors.text }]}>
              Stability {session.stabilityScore != null ? session.stabilityScore : '--'}
            </Text>
          </View>
        ) : (
          <Text style={[styles.notCounted, { color: theme.colors.textSecondary }]}>
            Not counted{session.reason ? ` · ${session.reason}` : ''}
          </Text>
        )}
      </View>
      <Feather name="chevron-right" size={theme.sizes.icon.chevron} color={theme.colors.textSecondary} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    borderRadius: 16,
    padding: 14,
    marginBottom: 12,
  },
  dateBadge: {
    width: 52,
    height: 52,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dateMonth: {
    fontSize: 11,
    fontWeight: '700',
  },
  dateDay: {
    fontSize: 16,
    fontWeight: '700',
  },
  rowText: {
    flex: 1,
  },
  title: {
    fontSize: 15,
    fontWeight: '700',
  },
  subtitle: {
    fontSize: 12,
    marginTop: 4,
  },
  scoreRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginTop: 6,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
  },
  dotGap: {
    marginLeft: 8,
  },
  score: {
    fontSize: 13,
    fontWeight: '700',
  },
  notCounted: {
    fontSize: 12,
    fontStyle: 'italic',
    marginTop: 6,
  },
});
