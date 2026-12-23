import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { formatTime } from '../utils/format';
import { TrainGraphsRow } from './TrainGraphsRow';
import { TrainMetricsGrid } from './TrainMetricsGrid';

function metricsShape(talk) {
  return {
    voice: talk.speechScore,
    stability: talk.stabilityScore,
    pitchRange: talk.voiceMeasures?.pitchRange,
    loudness: talk.voiceMeasures?.loudness,
    pauseRhythm: talk.voiceMeasures?.pauseRhythm,
    pace: talk.voiceMeasures?.pace,
    swayDeviationMm: talk.stabilityMeasures?.swayDeviationMm,
    swaySpeedMms: talk.stabilityMeasures?.swaySpeedMms,
    timeCentredPct: talk.stabilityMeasures?.timeAtCentrePct,
    maxSwayMm: talk.stabilityMeasures?.maxDeviationMm,
  };
}

export function TalkRow({ talk, index, onPress }) {
  const { theme } = useTheme();
  const finished = talk.status === 'COMPLETED';

  return (
    <View style={styles.block}>
      <View style={styles.headerRow}>
        <View style={[styles.badge, { backgroundColor: theme.colors.primary }]}>
          <Text style={[styles.badgeText, { color: theme.colors.primaryText }]}>{index + 1}</Text>
        </View>
        <View style={styles.headerText}>
          <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>Talk {index + 1}</Text>
          <Text style={[styles.subtitle, { color: theme.colors.textSecondary }]}>
            {formatTime(talk.startedAt)}
            {talk.durationMinutes != null ? ` · ${talk.durationMinutes} min` : ''}
          </Text>
        </View>
      </View>

      {finished && <TrainMetricsGrid talk={metricsShape(talk)} />}

      {finished && onPress && (
        <View style={styles.graphsGap}>
          <TrainGraphsRow ready onPress={onPress} />
        </View>
      )}

      {talk.status === 'PROCESSING' && (
        <Text style={[styles.status, { color: theme.colors.primary }]}>Analyzing…</Text>
      )}
      {talk.status === 'FAILED' && (
        <Text style={[styles.status, { color: theme.colors.danger }]}>Analysis failed</Text>
      )}
      {(talk.status === 'RECORDING' || talk.status === 'PAUSED') && (
        <Text style={[styles.status, { color: theme.colors.textSecondary }]}>
          {talk.status === 'RECORDING' ? 'Recording' : 'Paused'}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  block: {
    marginBottom: 22,
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    marginBottom: 10,
  },
  headerText: {
    flex: 1,
  },
  graphsGap: {
    marginTop: 12,
  },
  badge: {
    width: 36,
    height: 36,
    borderRadius: 18,
    alignItems: 'center',
    justifyContent: 'center',
  },
  badgeText: {
    fontSize: 15,
    fontWeight: '700',
  },
  subtitle: {
    fontSize: 13,
  },
  status: {
    fontSize: 13,
    fontWeight: '700',
    marginTop: 6,
  },
});
