import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

const TREND_EPSILON = {
  pitchVariation: 2,
  pauses: 1,
  loudness: 1,
};

function ratio(domain, value) {
  if (!domain || value == null) return null;
  const [min, max] = domain;
  return Math.min(1, Math.max(0, (value - min) / (max - min)));
}

function trend(measure) {
  const { key, started, now, target } = measure;
  if (now == null) return { text: '--', tone: 'neutral' };

  if (key === 'speakingRate' && target) {
    const [low, high] = target;
    if (now >= low && now <= high) return { text: 'In your target range', tone: 'good' };
    return {
      text: now > high ? `A bit fast, aim for ${low} to ${high}` : `A bit slow, aim for ${low} to ${high}`,
      tone: 'warn',
    };
  }

  if (started == null) return { text: 'Not enough history yet', tone: 'neutral' };
  const delta = now - started;
  const epsilon = TREND_EPSILON[key] ?? 0;
  if (Math.abs(delta) <= epsilon) return { text: 'About the same', tone: 'neutral' };

  if (key === 'pitchVariation') {
    return { text: delta > 0 ? 'Livelier than before' : 'Less varied than before', tone: delta > 0 ? 'good' : 'neutral' };
  }
  if (key === 'pauses') {
    return { text: delta < 0 ? 'Fewer pauses than before' : 'More pauses than before', tone: delta < 0 ? 'good' : 'warn' };
  }
  if (key === 'loudness') {
    return { text: delta > 0 ? 'Louder than before' : 'Quieter than before', tone: 'neutral' };
  }
  return { text: 'About the same', tone: 'neutral' };
}

export function MeasureBar({ measure }) {
  const { theme } = useTheme();
  const fillRatio = ratio(measure.domain, measure.now);
  const startRatio = ratio(measure.domain, measure.started);
  // `note` is for measures whose wording the server decides (stability).
  const { text, tone } = measure.note ?? trend(measure);
  const toneColor = {
    good: theme.colors.success,
    warn: theme.colors.danger,
    neutral: theme.colors.textSecondary,
  }[tone];

  return (
    <View style={styles.row}>
      <View style={styles.headerRow}>
        <Text style={[styles.label, { color: theme.colors.text }]}>{measure.label}</Text>
        <Text style={[styles.value, { color: theme.colors.text }]}>
          {measure.now != null ? measure.now : '--'} {measure.unit}
        </Text>
      </View>

      <View style={[styles.track, { backgroundColor: theme.colors.border }]}>
        {fillRatio != null && (
          <View style={[styles.fill, { width: `${fillRatio * 100}%`, backgroundColor: theme.colors.speech }]} />
        )}
        {startRatio != null && (
          <View style={[styles.marker, { left: `${startRatio * 100}%`, backgroundColor: theme.colors.text }]} />
        )}
      </View>

      <View style={styles.footerRow}>
        <Text style={[styles.started, { color: theme.colors.textSecondary }]}>
          Started at {measure.started != null ? measure.started : '--'} {measure.unit}
        </Text>
        <Text style={[styles.trend, { color: toneColor }]}>{text}</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    marginBottom: 20,
  },
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 6,
  },
  label: {
    fontSize: 14,
    fontWeight: '600',
  },
  value: {
    fontSize: 14,
    fontWeight: '700',
  },
  track: {
    height: 6,
    borderRadius: 3,
    position: 'relative',
  },
  fill: {
    position: 'absolute',
    top: 0,
    left: 0,
    height: 6,
    borderRadius: 3,
  },
  marker: {
    position: 'absolute',
    top: -3,
    width: 2,
    height: 12,
    marginLeft: -1,
  },
  footerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: 4,
  },
  started: {
    fontSize: 12,
  },
  trend: {
    fontSize: 12,
    fontWeight: '600',
  },
});
