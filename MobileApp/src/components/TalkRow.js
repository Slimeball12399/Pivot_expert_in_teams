import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { formatTime } from '../utils/format';

function voiceMeasureLine(measures) {
  if (!measures) return null;
  const parts = [
    measures.pitchRangeHz != null && `Pitch range ${measures.pitchRangeHz} Hz`,
    measures.speakingRate != null && `Pace ${measures.speakingRate} syll/s`,
    measures.pauseFrequency != null && `Pauses ${measures.pauseFrequency}/min`,
    measures.loudnessDbfs != null && `Loudness ${measures.loudnessDbfs} dBFS`,
  ].filter(Boolean);
  return parts.length ? parts.join(' · ') : null;
}

export function TalkRow({ talk, index }) {
  const { theme } = useTheme();
  const measureLine = voiceMeasureLine(talk.voiceMeasures);

  return (
    <View style={[styles.row, { backgroundColor: theme.colors.surface }]}>
      <View style={[styles.badge, { backgroundColor: theme.colors.primary }]}>
        <Text style={[styles.badgeText, { color: theme.colors.primaryText }]}>{index + 1}</Text>
      </View>
      <View style={styles.rowText}>
        <Text style={[styles.subtitle, { color: theme.colors.textSecondary }]}>
          {formatTime(talk.startedAt)}
          {talk.durationMinutes != null ? ` · ${talk.durationMinutes} min` : ''}
        </Text>

        {talk.status === 'COMPLETED' && (
          <>
            <View style={styles.scoreRow}>
              <View style={[styles.dot, { backgroundColor: theme.colors.danger }]} />
              <Text style={[styles.score, { color: theme.colors.text }]}>
                Speech {talk.speechScore != null ? talk.speechScore : '--'}
              </Text>
              <View style={[styles.dot, styles.dotGap, { backgroundColor: theme.colors.stability }]} />
              <Text style={[styles.score, { color: theme.colors.text }]}>
                Stability {talk.stabilityScore != null ? talk.stabilityScore : '--'}
              </Text>
            </View>
            {measureLine && (
              <Text style={[styles.measures, { color: theme.colors.textSecondary }]}>{measureLine}</Text>
            )}
          </>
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
  rowText: {
    flex: 1,
  },
  subtitle: {
    fontSize: 13,
  },
  status: {
    fontSize: 13,
    fontWeight: '700',
    marginTop: 6,
  },
  scoreRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginTop: 6,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
  },
  dotGap: {
    marginLeft: 8,
  },
  score: {
    fontSize: 13,
    fontWeight: '700',
  },
  measures: {
    fontSize: 12,
    marginTop: 4,
  },
});
