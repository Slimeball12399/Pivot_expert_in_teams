import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

function SubMetric({ label, value }) {
  const { theme } = useTheme();
  return (
    <View style={styles.subMetric}>
      <Text style={[styles.subValue, { color: value != null ? theme.colors.text : theme.colors.textSecondary }]}>
        {value != null ? value : '–'}
      </Text>
      <Text style={[styles.subLabel, { color: theme.colors.textSecondary }]}>{label}</Text>
    </View>
  );
}

function MetricRow({ heading, score, accentColor, subMetrics }) {
  const { theme } = useTheme();
  return (
    <View
      style={[
        styles.card,
        { backgroundColor: theme.colors.surface, borderColor: theme.colors.border, borderTopColor: accentColor },
      ]}
    >
      <View style={styles.heroColumn}>
        <Text style={[styles.heading, { color: theme.colors.textSecondary }]}>{heading}</Text>
        <Text style={[styles.score, { color: score != null ? accentColor : theme.colors.textSecondary }]}>
          {score != null ? score : '–'}
        </Text>
      </View>
      <View style={styles.subGrid}>
        {subMetrics.map((metric) => (
          <SubMetric key={metric.label} label={metric.label} value={metric.value} />
        ))}
      </View>
    </View>
  );
}

export function TrainMetricsGrid({ talk }) {
  const { theme } = useTheme();
  return (
    <View style={styles.stack}>
      <MetricRow
        heading="VOICE"
        score={talk?.voice}
        accentColor={theme.colors.speech}
        subMetrics={[
          { label: 'PITCH RANGE', value: talk?.pitchRange },
          { label: 'LOUDNESS', value: talk?.loudness },
          { label: 'PAUSE RHYTHM', value: talk?.pauseRhythm },
          { label: 'FINAL FALLS', value: talk?.finalFalls },
        ]}
      />
      <MetricRow
        heading="STABILITY"
        score={talk?.stability}
        accentColor={theme.colors.stability}
        subMetrics={[
          { label: 'SWAY AREA', value: talk?.swayAreaCm2 != null ? `${talk.swayAreaCm2} cm²` : null },
          { label: 'SWAY SPEED', value: talk?.swaySpeedMms != null ? `${talk.swaySpeedMms} mm/s` : null },
          { label: 'TIME CENTRED', value: talk?.timeCentredPct != null ? `${talk.timeCentredPct} %` : null },
          { label: 'MAX SWAY', value: talk?.maxSwayMm != null ? `${talk.maxSwayMm} mm` : null },
        ]}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  stack: {
    gap: 12,
  },
  card: {
    flexDirection: 'row',
    borderRadius: 16,
    borderWidth: 1,
    borderTopWidth: 4,
    padding: 14,
  },
  heroColumn: {
    width: 90,
    justifyContent: 'center',
  },
  heading: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  score: {
    fontSize: 32,
    fontWeight: '700',
    marginTop: 2,
  },
  subGrid: {
    flex: 1,
    flexDirection: 'row',
    flexWrap: 'wrap',
  },
  subMetric: {
    width: '50%',
    marginBottom: 10,
  },
  subValue: {
    fontSize: 15,
    fontWeight: '700',
  },
  subLabel: {
    fontSize: 10,
    marginTop: 1,
  },
});
