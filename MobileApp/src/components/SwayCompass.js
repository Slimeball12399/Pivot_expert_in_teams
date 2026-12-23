import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

const SIZE = 140;
const RANGE_MM = 10;

export function SwayCompass({ x = 0, y = 0 }) {
  const { theme } = useTheme();
  const clampedX = Math.max(-RANGE_MM, Math.min(RANGE_MM, x));
  const clampedY = Math.max(-RANGE_MM, Math.min(RANGE_MM, y));
  const dotLeft = SIZE / 2 + (clampedX / RANGE_MM) * (SIZE / 2 - 10) - 6;
  const dotTop = SIZE / 2 - (clampedY / RANGE_MM) * (SIZE / 2 - 10) - 6;

  return (
    <View style={styles.wrap}>
      <Text style={[styles.edgeLabel, { color: theme.colors.textSecondary }]}>FRONT</Text>
      <View style={styles.middleRow}>
        <Text style={[styles.edgeLabel, { color: theme.colors.textSecondary }]}>L</Text>
        <View style={[styles.circle, { width: SIZE, height: SIZE, borderColor: theme.colors.border }]}>
          <View style={[styles.centerZone, { borderColor: theme.colors.border }]} />
          <View style={[styles.dot, { left: dotLeft, top: dotTop, backgroundColor: theme.colors.stability }]} />
        </View>
        <Text style={[styles.edgeLabel, { color: theme.colors.textSecondary }]}>R</Text>
      </View>
      <Text style={[styles.edgeLabel, { color: theme.colors.textSecondary }]}>BACK</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    alignItems: 'center',
    marginVertical: 12,
  },
  middleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  edgeLabel: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  circle: {
    borderRadius: 999,
    borderWidth: 1,
  },
  centerZone: {
    position: 'absolute',
    top: '30%',
    left: '30%',
    right: '30%',
    bottom: '30%',
    borderRadius: 999,
    borderWidth: 1,
    borderStyle: 'dashed',
  },
  dot: {
    position: 'absolute',
    width: 12,
    height: 12,
    borderRadius: 6,
  },
});
