import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { ScoreSparkline } from './ScoreSparkline';

const CARD_PADDING = 14;

export function ScoreCard({ label, accentColor, value, delta, sparklinePoints, caption }) {
  const { theme } = useTheme();
  const [contentWidth, setContentWidth] = useState(null);
  const deltaColor = !delta
    ? theme.colors.textSecondary
    : delta.value >= 0
      ? theme.colors.success
      : theme.colors.danger;

  return (
    <View
      style={[
        styles.card,
        {
          backgroundColor: theme.colors.surface,
          borderColor: theme.colors.border,
          borderTopColor: accentColor,
        },
      ]}
      onLayout={(event) => setContentWidth(event.nativeEvent.layout.width - CARD_PADDING * 2)}
    >
      <Text style={[styles.label, { color: theme.colors.textSecondary }]}>{label}</Text>
      <Text style={[styles.value, { color: theme.colors.text }]}>{value != null ? value : '--'}</Text>
      {delta && (
        <Text style={[styles.delta, { color: deltaColor }]}>
          {delta.value >= 0 ? '▲' : '▼'} {Math.abs(delta.value)} since {delta.sinceLabel}
        </Text>
      )}
      {sparklinePoints && sparklinePoints.length > 1 && (
        <View style={styles.sparkline}>
          <ScoreSparkline points={sparklinePoints} color={accentColor} width={contentWidth} />
        </View>
      )}
      {caption && <Text style={[styles.caption, { color: theme.colors.textSecondary }]}>{caption}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    flex: 1,
    borderRadius: 16,
    borderWidth: 1,
    borderTopWidth: 4,
    padding: CARD_PADDING,
  },
  label: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  value: {
    fontSize: 30,
    fontWeight: '700',
    marginTop: 2,
  },
  delta: {
    fontSize: 12,
    fontWeight: '700',
    marginTop: 2,
  },
  sparkline: {
    marginTop: 6,
  },
  caption: {
    fontSize: 11,
    marginTop: 6,
    lineHeight: 15,
  },
});
