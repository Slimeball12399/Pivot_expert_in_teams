import { Feather } from '@expo/vector-icons';
import * as ScreenOrientation from 'expo-screen-orientation';
import { useEffect, useRef, useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { feedback } from '../../assets/styles/colors';
import { fetchTalkGraphData } from '../api/train';
import { useTheme } from '../providers/ThemeProvider';
import { ScrubTranscript } from './ScrubTranscript';
import { TalkTargetChart } from './TalkTargetChart';

const BODY_PADDING = 20;
const CARD_PADDING = 16;

function formatTime(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = Math.round(totalSeconds % 60);
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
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

export function TalkGraphsModal({ visible, talkNumber, durationLabel, onClose }) {
  const { theme } = useTheme();
  const [data, setData] = useState(null);
  const [nowSeconds, setNowSeconds] = useState(0);
  const chartRef = useRef(null);
  const { width, height } = useWindowDimensions();
  const chartWidth = Math.max(width, height) - (BODY_PADDING + CARD_PADDING) * 2;

  useEffect(() => {
    if (!visible) return undefined;
    let cancelled = false;
    ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.LANDSCAPE);
    (async () => {
      const result = await fetchTalkGraphData(talkNumber);
      if (!cancelled) setData(result);
    })();
    return () => {
      cancelled = true;
      ScreenOrientation.lockAsync(ScreenOrientation.OrientationLock.PORTRAIT_UP);
    };
  }, [visible, talkNumber]);

  function handleScrub(locationX) {
    if (!data) return;
    const ratio = Math.min(1, Math.max(0, locationX / chartWidth));
    setNowSeconds(Math.round(ratio * data.totalSeconds));
  }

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
                  <Text style={{ color: theme.colors.speech }}>Voice</Text>
                  {'  '}
                  <Text style={{ color: theme.colors.stability }}>Stability</Text>
                </Text>
              </View>
              <View
                ref={chartRef}
                style={{ width: chartWidth }}
                onStartShouldSetResponder={() => true}
                onMoveShouldSetResponder={() => true}
                onResponderGrant={(e) => handleScrub(e.nativeEvent.locationX)}
                onResponderMove={(e) => handleScrub(e.nativeEvent.locationX)}
              >
                <TalkTargetChart
                  points={data.points}
                  totalSeconds={data.totalSeconds}
                  targetMin={data.targetMin}
                  targetMax={data.targetMax}
                  nowSeconds={nowSeconds}
                  width={chartWidth}
                  height={140}
                />
              </View>
            </View>

            <View style={styles.transcriptWrap}>
              <View style={styles.timestampRow}>
                <View style={[styles.timestampBadge, { backgroundColor: theme.colors.primary }]}>
                  <Text style={[styles.timestampText, { color: theme.colors.primaryText }]}>
                    {formatTime(nowSeconds)}
                  </Text>
                </View>
              </View>
              <ScrubTranscript words={data.transcriptWords} nowSeconds={nowSeconds} />
            </View>
          </ScrollView>
        )}
      </SafeAreaView>
    </Modal>
  );
}

const styles = StyleSheet.create({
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
    padding: BODY_PADDING,
    gap: 16,
  },
  chartCard: {
    borderRadius: 16,
    borderWidth: 1,
    padding: CARD_PADDING,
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
  transcriptWrap: {
    gap: 8,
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
