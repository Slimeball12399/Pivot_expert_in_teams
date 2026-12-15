import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { formatElapsed, formatSwayNow } from '../utils/format';
import { LiveTranscript } from './LiveTranscript';
import { LiveViewSkeleton } from './LiveViewSkeleton';
import { SwayCompass } from './SwayCompass';
import { SwayTimelineChart } from './SwayTimelineChart';

function stabilityStatus(value) {
  if (value == null) return { label: '–', tone: 'neutral' };
  if (value >= 55) return { label: 'In target range', tone: 'good' };
  return { label: 'Work on this', tone: 'warn' };
}

export function TrainLiveView({ live, invite }) {
  const { theme } = useTheme();
  if (!live) {
    return <LiveViewSkeleton />;
  }
  const status = stabilityStatus(live.stabilityNow);
  const statusColor = status.tone === 'good' ? theme.colors.success : theme.colors.danger;

  return (
    <View>
      <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
        Recording · Talk {live.talkNumber} · {formatElapsed(live.elapsedMs)}
      </Text>
      <Text style={[styles.body, { color: theme.colors.textSecondary, marginBottom: 16 }]}>
        Coached by {invite?.trainerName} · {invite?.boardName}
      </Text>

      <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        <Text style={[styles.subheading, { color: theme.colors.textSecondary }]}>STABILITY NOW</Text>
        <View style={styles.statusRow}>
          <Text style={[styles.hero, { color: theme.colors.stability }]}>{live.stabilityNow}</Text>
          <Text style={[styles.statusLabel, { color: statusColor }]}>{status.label}</Text>
        </View>

        <SwayCompass x={live.swayX} y={live.swayY} />

        <View style={styles.row}>
          <View style={styles.flexItem}>
            <Text style={[styles.subValue, { color: theme.colors.text }]}>{live.swayAreaCm2} cm²</Text>
            <Text style={[styles.subLabel, { color: theme.colors.textSecondary }]}>SWAY AREA</Text>
          </View>
          <View style={styles.flexItem}>
            <Text style={[styles.subValue, { color: theme.colors.text }]}>{live.swaySpeedMms} mm/s</Text>
            <Text style={[styles.subLabel, { color: theme.colors.textSecondary }]}>SWAY SPEED</Text>
          </View>
          <View style={styles.flexItem}>
            <Text style={[styles.subValue, { color: theme.colors.text }]}>{live.timeCentredPct} %</Text>
            <Text style={[styles.subLabel, { color: theme.colors.textSecondary }]}>TIME CENTRED</Text>
          </View>
        </View>

        <View style={[styles.row, { marginTop: 16, justifyContent: 'space-between', alignItems: 'baseline' }]}>
          <Text style={[styles.subheading, { color: theme.colors.textSecondary }]}>SWAY X AND Y</Text>
          <Text style={[styles.body, { marginTop: 0, color: theme.colors.text, fontWeight: '700' }]}>
            {formatSwayNow(live.swayX, live.swayY)}
          </Text>
        </View>
        <SwayTimelineChart history={live.swayHistory} extraInset={32} />
      </View>

      <LiveTranscript lines={live.transcript} />
    </View>
  );
}

const styles = StyleSheet.create({
  body: {
    fontSize: 14,
    lineHeight: 20,
    marginTop: 12,
  },
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
  },
  subheading: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
  },
  statusRow: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: 12,
    marginTop: 4,
  },
  hero: {
    fontSize: 36,
    fontWeight: '700',
  },
  statusLabel: {
    fontSize: 13,
    fontWeight: '700',
  },
  row: {
    flexDirection: 'row',
    marginTop: 4,
  },
  flexItem: {
    flex: 1,
  },
  subValue: {
    fontSize: 14,
    fontWeight: '700',
  },
  subLabel: {
    fontSize: 10,
    marginTop: 2,
  },
});
