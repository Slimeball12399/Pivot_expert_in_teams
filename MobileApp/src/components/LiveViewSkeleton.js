import { StyleSheet, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { Skeleton } from '../ui/Skeleton';

export function LiveViewSkeleton() {
  const { theme } = useTheme();
  return (
    <View>
      <Skeleton width={220} height={18} style={styles.gapSmall} />
      <Skeleton width={150} height={13} style={styles.gapLarge} />

      <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        <Skeleton width={110} height={11} style={styles.gapMedium} />
        <Skeleton width={70} height={36} style={styles.gapLarge} />

        <View style={styles.compassWrap}>
          <Skeleton width={140} height={140} borderRadius={70} />
        </View>

        <View style={styles.row}>
          <Skeleton width={70} height={30} />
          <Skeleton width={70} height={30} />
          <Skeleton width={70} height={30} />
        </View>

        <Skeleton width={120} height={11} style={[styles.gapMedium, { marginTop: 16 }]} />
        <Skeleton width="100%" height={140} borderRadius={10} />
      </View>

      <Skeleton width="100%" height={90} borderRadius={14} style={{ marginTop: 16 }} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
  },
  gapSmall: {
    marginBottom: 8,
  },
  gapMedium: {
    marginBottom: 12,
  },
  gapLarge: {
    marginBottom: 20,
  },
  compassWrap: {
    alignItems: 'center',
    marginVertical: 12,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
});
