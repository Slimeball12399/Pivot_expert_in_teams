import { Pressable, StyleSheet, Text, View } from 'react-native';

import { LoadErrorState } from '../components/LoadErrorState';
import { MeasureBar } from '../components/MeasureBar';
import { ScoreCard } from '../components/ScoreCard';
import { ScreenContainer } from '../components/ScreenContainer';
import { SpeechTrendChart } from '../components/SpeechTrendChart';
import { useProgress } from '../hooks/useProgress';
import { useTheme } from '../providers/ThemeProvider';
import { formatShortDate } from '../utils/format';

const PERIODS = [
  { key: '4w', label: '4 wk' },
  { key: '8w', label: '8 wk' },
  { key: '6m', label: '6 mo' },
  { key: 'all', label: 'All' },
];

const PERIOD_RANGE_LABELS = {
  '4w': 'Last 4 weeks',
  '8w': 'Last 8 weeks',
  '6m': 'Last 6 months',
  all: 'All time',
};

export function ProgressScreen() {
  const { theme } = useTheme();
  const { progress, loading, loadError, period, setPeriod } = useProgress();
  const recentCount = progress ? Math.min(progress.countedCount, 3) : 0;
  const trend = progress?.trend ?? [];
  const speechDelta = trend.length >= 2
    ? { value: trend[trend.length - 1].speechScore - trend[0].speechScore, sinceLabel: formatShortDate(trend[0].date) }
    : null;

  return (
    <ScreenContainer scroll edges={['top', 'left', 'right']}>
      <Text style={theme.styles.text.title}>Your progress</Text>

      <View style={[styles.periodGroup, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        {PERIODS.map(({ key, label }) => {
          const active = period === key;
          return (
            <Pressable
              key={key}
              onPress={() => setPeriod(key)}
              style={[styles.periodSegment, active && { backgroundColor: theme.colors.primary }]}
            >
              <Text style={[styles.periodText, { color: active ? theme.colors.primaryText : theme.colors.text }]}>
                {label}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {loadError ? (
        <LoadErrorState message={loadError} />
      ) : loading ? (
        <Text style={[styles.body, { color: theme.colors.textSecondary }]}>Loading your progress…</Text>
      ) : !progress || progress.countedCount === 0 ? (
        <Text style={[styles.body, { color: theme.colors.textSecondary }]}>
          Your speech and stability scores will show up here once sessions start being counted.
        </Text>
      ) : (
        <>
          <Text style={[styles.subtitle, { color: theme.colors.textSecondary }]}>
            {PERIOD_RANGE_LABELS[period]} · {progress.countedCount} session{progress.countedCount === 1 ? '' : 's'} counted
            {progress.notCountedCount > 0 ? ` · ${progress.notCountedCount} not counted` : ''}
          </Text>

          <View style={styles.cardRow}>
            <ScoreCard
              label="SPEECH SCORE"
              accentColor={theme.colors.speech}
              value={progress.speechScore}
              delta={speechDelta}
              sparklinePoints={trend.map((point) => point.speechScore)}
            />
            <ScoreCard
              label="STABILITY SCORE"
              accentColor={theme.colors.stability}
              value={null}
              delta={null}
              caption="Not tracked yet."
            />
          </View>

          <Text style={[styles.cardsCaption, { color: theme.colors.textSecondary }]}>
            Current estimate from your last {recentCount} counted session{recentCount === 1 ? '' : 's'}.
          </Text>

          {trend.length > 0 && (
            <View style={[styles.chartCard, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
              <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>Speech score over time</Text>
              <View style={styles.legendRow}>
                <View style={[styles.legendDash, { backgroundColor: theme.colors.speech }]} />
                <Text style={[styles.legendText, { color: theme.colors.textSecondary }]}>Speech</Text>
              </View>
              <SpeechTrendChart points={trend} extraInset={32} />
              <View style={[styles.infoBox, { backgroundColor: `${theme.colors.accent}33` }]}>
                <Text style={[styles.infoTitle, { color: theme.colors.text }]}>What this means</Text>
                <Text style={[styles.infoBody, { color: theme.colors.text }]}>
                  Each point is one counted session, on a 0 to 100 scale where higher is better. Calibration and
                  talks you excluded are left out.
                </Text>
              </View>
            </View>
          )}

          <View style={[styles.sectionCard, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
            <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
              <Text style={{ color: theme.colors.speech }}>● </Text>
              Voice analysis
            </Text>
            <Text style={[styles.sectionCaption, { color: theme.colors.textSecondary }]}>
              Your earliest counted session in this range compared with your last {recentCount}.
            </Text>

            {progress.voiceAnalysis.length === 0 ? (
              <Text style={[styles.body, { color: theme.colors.textSecondary }]}>
                Not enough analyzed talks yet to show a voice breakdown.
              </Text>
            ) : (
              progress.voiceAnalysis.map((measure) => <MeasureBar key={measure.key} measure={measure} />)
            )}
          </View>

          <Text style={[styles.note, { color: theme.colors.textSecondary }]}>
            Stability tracking isn&apos;t built yet, so it isn&apos;t shown here.
          </Text>
        </>
      )}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  periodGroup: {
    flexDirection: 'row',
    borderRadius: 20,
    borderWidth: 1,
    padding: 4,
    marginTop: 16,
    marginBottom: 16,
  },
  periodSegment: {
    flex: 1,
    borderRadius: 16,
    paddingVertical: 8,
    alignItems: 'center',
  },
  periodText: {
    fontSize: 13,
    fontWeight: '700',
  },
  body: {
    marginTop: 12,
    fontSize: 14,
    lineHeight: 20,
  },
  subtitle: {
    fontSize: 13,
    marginBottom: 16,
  },
  cardRow: {
    flexDirection: 'row',
    gap: 12,
  },
  cardsCaption: {
    fontSize: 12,
    marginTop: 10,
    marginBottom: 24,
    lineHeight: 16,
  },
  chartCard: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
    marginBottom: 16,
  },
  legendRow: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 8,
    marginBottom: 4,
  },
  legendDash: {
    width: 14,
    height: 3,
    borderRadius: 2,
    marginRight: 6,
  },
  legendText: {
    fontSize: 12,
  },
  sectionCard: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
    marginBottom: 12,
  },
  sectionCaption: {
    fontSize: 13,
    marginTop: 4,
    marginBottom: 16,
  },
  infoBox: {
    borderRadius: 12,
    padding: 14,
    marginTop: 16,
  },
  infoTitle: {
    fontSize: 13,
    fontWeight: '700',
    marginBottom: 4,
  },
  infoBody: {
    fontSize: 12,
    lineHeight: 17,
  },
  note: {
    fontSize: 12,
    fontStyle: 'italic',
    marginTop: 4,
    marginBottom: 12,
  },
});
