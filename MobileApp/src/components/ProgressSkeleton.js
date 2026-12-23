import { StyleSheet, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { Skeleton } from '../ui/Skeleton';

function ScoreCardSkeleton() {
  const { theme } = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
      <Skeleton width={70} height={11} style={styles.gapSmall} />
      <Skeleton width={50} height={30} style={styles.gapSmall} />
      <Skeleton width={90} height={12} style={styles.gapMedium} />
      <Skeleton width="100%" height={32} borderRadius={6} />
    </View>
  );
}

export function ProgressSkeleton() {
  const { theme } = useTheme();
  return (
    <View>
      <Skeleton width={180} height={13} style={styles.gapLarge} />

      <View style={styles.cardRow}>
        <ScoreCardSkeleton />
        <ScoreCardSkeleton />
      </View>

      <Skeleton width={220} height={12} style={[styles.gapMedium, styles.gapLarge]} />

      <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        <Skeleton width={170} height={16} style={styles.gapMedium} />
        <Skeleton width={100} height={48} borderRadius={6} style={styles.gapMedium} />
        <Skeleton width="100%" height={110} borderRadius={10} style={styles.gapMedium} />
        <Skeleton width="100%" height={56} borderRadius={10} />
      </View>

      <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border, marginTop: 12 }]}>
        <Skeleton width={140} height={16} style={styles.gapMedium} />
        <Skeleton width={220} height={12} style={styles.gapLarge} />
        {[0, 1, 2].map((i) => (
          <View key={i} style={styles.measureRow}>
            <Skeleton width="100%" height={6} borderRadius={3} style={styles.gapSmall} />
            <Skeleton width={120} height={11} />
          </View>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
    flex: 1,
  },
  cardRow: {
    flexDirection: 'row',
    gap: 12,
  },
  gapSmall: {
    marginBottom: 6,
  },
  gapMedium: {
    marginBottom: 12,
  },
  gapLarge: {
    marginBottom: 20,
  },
  measureRow: {
    marginBottom: 16,
  },
});
