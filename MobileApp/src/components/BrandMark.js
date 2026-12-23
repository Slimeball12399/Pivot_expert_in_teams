import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { PivotIcon } from './PivotIcon';

export function BrandMark({ badge, subtitle }) {
  const { theme } = useTheme();
  const { colors } = theme;

  return (
    <View style={styles.wrapper}>
      <View style={styles.icon}>
        <PivotIcon size={110} />
      </View>

      <View style={styles.wordmarkRow}>
        <Text style={[styles.wordmark, { color: colors.text }]}>pivot</Text>
        {badge && (
          <View style={[styles.badge, { backgroundColor: colors.primary }]}>
            <Text style={[styles.badgeText, { color: colors.primaryText }]}>{badge}</Text>
          </View>
        )}
      </View>

      {subtitle && <Text style={[styles.subtitle, { color: colors.textSecondary }]}>{subtitle}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    alignItems: 'center',
    marginBottom: 24,
  },
  icon: {
    marginBottom: 8,
  },
  wordmarkRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  wordmark: {
    fontFamily: 'Jost_400Regular',
    fontSize: 40,
  },
  badge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 12,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  subtitle: {
    fontFamily: 'Outfit_400Regular',
    fontSize: 14,
    textAlign: 'center',
    marginTop: 12,
    paddingHorizontal: 16,
  },
});
