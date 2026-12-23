import { Feather } from '@expo/vector-icons';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { feedback } from '../../assets/styles/colors';
import { useTalkGraphs } from '../hooks/useTalkGraphs';
import { useTheme } from '../providers/ThemeProvider';
import { TalkTargetChart } from './TalkTargetChart';

function formatTime(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = Math.round(totalSeconds % 60);
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

// How much of the talk a measure spent inside the target band. Points are
// [seconds, score]; a null score is a pause and is not counted either way.
function onTargetPct(points, targetMin, targetMax) {
  const scored = (points ?? []).filter(([, score]) => score != null);
  if (!scored.length) return null;
  const inBand = scored.filter(([, score]) => score >= targetMin && score <= targetMax).length;
  return Math.round((inBand / scored.length) * 100);
}

// One plain sentence about the talk, so the chart is not the only thing
// telling the speaker how it went.
function takeaway(data) {
  const voice = onTargetPct(data.voicePoints, data.targetMin, data.targetMax);
  const stability = onTargetPct(data.stabilityPoints, data.targetMin, data.targetMax);
  const parts = [];
  if (voice != null) parts.push(`Voice on target ${voice}% of this talk`);
  if (stability != null) parts.push(`stability ${stability}%`);
  if (!parts.length) return null;
  return `${parts.join(' · ')}.`;
}

// The score nearest the playhead, so the header reads out what the line is
// doing where the user is pointing. Pauses (null) are skipped.
function valueAt(points, seconds) {
  let best = null;
  let bestGap = Infinity;
  for (const [t, score] of points ?? []) {
    if (typeof score !== 'number' || !Number.isFinite(score)) continue;
    const gap = Math.abs(t - seconds);
    if (gap < bestGap) {
      bestGap = gap;
      best = Math.round(score);
    }
  }
  return best;
}

function LegendDot({ color, label }) {
  const { theme } = useTheme();
  return (
    <View style={styles.legendItem}>
      <View style={[styles.legendDot, { backgroundColor: color }]} />
      <Text style={[styles.legendLabel, { color: theme.colors.textSecondary }]}>{label}</Text>
    </View>
  );
}

export function TalkGraphsModal({ visible, talkId, talkNumber, durationLabel, onClose }) {
  const { theme } = useTheme();
  const { data, nowSeconds, chartWidth, handleScrub } = useTalkGraphs({ visible, talkId, talkNumber });
  const summary = data ? takeaway(data) : null;

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={[styles.safeArea, { backgroundColor: theme.colors.background }]}>
        <View style={styles.header}>
          <Pressable onPress={onClose} hitSlop={12}>
            <Feather name="x" size={24} color={theme.colors.text} />
          </Pressable>
          <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
            Talk {talkNumber} · {durationLabel}
          </Text>
          <View style={styles.legendRow}>
            <LegendDot color={`${theme.colors.success}66`} label="TARGET" />
            <LegendDot color={theme.colors.success} label="ON TARGET" />
            <LegendDot color={feedback.warning} label="WORK ON THIS" />
          </View>
        </View>

        {data && (
          <ScrollView contentContainerStyle={styles.body} showsVerticalScrollIndicator={false}>
            <View style={[styles.chartCard, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
              <View style={styles.chartHeaderRow}>
                <Text style={[styles.chartTitle, { color: theme.colors.textSecondary }]}>
                  VOICE AND STABILITY, EACH AGAINST YOUR TARGET
                </Text>
                <Text style={[styles.chartTitle, { color: theme.colors.text }]}>
                  <Text style={{ color: theme.colors.speech }}>
                    Voice {valueAt(data.voicePoints, nowSeconds) ?? '–'}
                  </Text>
                  {'   '}
                  <Text style={{ color: theme.colors.stability }}>
                    Stability {valueAt(data.stabilityPoints, nowSeconds) ?? '–'}
                  </Text>
                </Text>
              </View>

              {summary && (
                <Text style={[styles.takeaway, { color: theme.colors.text }]}>{summary}</Text>
              )}

              <View
                style={{ width: chartWidth }}
                onStartShouldSetResponder={() => true}
                onMoveShouldSetResponder={() => true}
                onResponderGrant={(e) => handleScrub(e.nativeEvent.locationX)}
                onResponderMove={(e) => handleScrub(e.nativeEvent.locationX)}
              >
                <TalkTargetChart
                  voicePoints={data.voicePoints}
                  stabilityPoints={data.stabilityPoints}
                  totalSeconds={data.totalSeconds}
                  targetMin={data.targetMin}
                  targetMax={data.targetMax}
                  nowSeconds={nowSeconds}
                  width={chartWidth}
                  height={140}
                />
              </View>
            </View>

            <View style={styles.timestampRow}>
              <View style={[styles.timestampBadge, { backgroundColor: theme.colors.primary }]}>
                <Text style={[styles.timestampText, { color: theme.colors.primaryText }]}>
                  {formatTime(nowSeconds)}
                </Text>
              </View>
            </View>
          </ScrollView>
        )}
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  takeaway: {
    fontSize: 13,
    fontWeight: '600',
    marginBottom: 8,
  },
  safeArea: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 16,
    paddingHorizontal: 20,
    paddingTop: 12,
  },
  legendRow: {
    flexDirection: 'row',
    gap: 14,
    marginLeft: 'auto',
  },
  legendItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
  },
  legendDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  legendLabel: {
    fontSize: 10,
    fontWeight: '700',
  },
  body: {
    padding: 20,
    gap: 16,
  },
  chartCard: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
  },
  chartHeaderRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  chartTitle: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  timestampRow: {
    flexDirection: 'row',
  },
  timestampBadge: {
    borderRadius: 12,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  timestampText: {
    fontSize: 12,
    fontWeight: '700',
  },
});
