import { StyleSheet, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { Skeleton } from '../ui/Skeleton';

export function TalkRowSkeleton() {
  const { theme } = useTheme();
  return (
    <View style={[styles.row, { backgroundColor: theme.colors.surface }]}>
      <Skeleton width={36} height={36} borderRadius={18} />
      <View style={styles.rowText}>
        <Skeleton width={120} height={13} style={styles.skeletonGap} />
        <Skeleton width={160} height={13} />
      </View>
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
  skeletonGap: {
    marginBottom: 8,
  },
});
