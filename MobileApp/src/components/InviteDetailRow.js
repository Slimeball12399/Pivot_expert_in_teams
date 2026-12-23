import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

export function InviteDetailRow({ label, value }) {
  const { theme } = useTheme();
  return (
    <View style={styles.inviteRow}>
      <Text style={[styles.inviteRowLabel, { color: theme.colors.textSecondary }]}>{label}</Text>
      <Text style={[styles.inviteRowValue, { color: theme.colors.text }]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  inviteRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 6,
  },
  inviteRowLabel: {
    fontSize: 13,
    flex: 1,
  },
  inviteRowValue: {
    fontSize: 14,
    fontWeight: '700',
  },
});
