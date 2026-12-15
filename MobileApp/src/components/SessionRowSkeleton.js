import { StyleSheet, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { Skeleton } from '../ui/Skeleton';

export function SessionRowSkeleton() {
  const { theme } = useTheme();
  return (
    <View style={[styles.row, { backgroundColor: theme.colors.surface }]}>
      <Skeleton width={52} height={52} borderRadius={12} />
      <View style={styles.rowText}>
        <Skeleton width={160} height={16} style={styles.skeletonGapLarge} />
        <Skeleton width={110} height={13} />
      </View>
      <Skeleton width={60} height={14} />
    </View>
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
  rowText: {
    flex: 1,
  },
  skeletonGapLarge: {
    marginBottom: 8,
  },
});
