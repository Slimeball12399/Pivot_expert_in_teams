import { Feather } from '@expo/vector-icons';
import { useEffect, useState } from 'react';
import { Animated, Easing, StyleSheet, Text, View } from 'react-native';

import { LiveTranscript } from '../components/LiveTranscript';
import { PivotIcon } from '../components/PivotIcon';
import { ScreenContainer } from '../components/ScreenContainer';
import { SwayCompass } from '../components/SwayCompass';
import { SwayTimelineChart } from '../components/SwayTimelineChart';
import { TalksInSessionList } from '../components/TalksInSessionList';
import { TrainMetricsGrid } from '../components/TrainMetricsGrid';
import { useTrain } from '../hooks/useTrain';
import { useTheme } from '../providers/ThemeProvider';
import { Button } from '../ui/Button';

function formatElapsed(ms) {
  const totalSeconds = Math.floor(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function PulsingDot({ color }) {
  const [scale] = useState(() => new Animated.Value(1));

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(scale, { toValue: 1.6, duration: 700, useNativeDriver: true }),
        Animated.timing(scale, { toValue: 1, duration: 700, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [scale]);

  return <Animated.View style={[styles.dot, { backgroundColor: color, transform: [{ scale }] }]} />;
}

function LoadingRing({ size = 96 }) {
  const { theme } = useTheme();
  const [rotation] = useState(() => new Animated.Value(0));

  useEffect(() => {
    const loop = Animated.loop(
      Animated.timing(rotation, { toValue: 1, duration: 1400, easing: Easing.linear, useNativeDriver: true }),
    );
    loop.start();
    return () => loop.stop();
  }, [rotation]);

  const spin = rotation.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] });

  return (
    <View style={[styles.ringWrap, { width: size, height: size }]}>
      <Animated.View
        style={[
          styles.ring,
          {
            width: size,
            height: size,
            borderRadius: size / 2,
            borderColor: `${theme.colors.primary}22`,
            borderTopColor: theme.colors.primary,
            transform: [{ rotate: spin }],
          },
        ]}
      />
      <View style={styles.ringCenter}>
        <PivotIcon size={size * 0.55} />
      </View>
    </View>
  );
}

function WaitingView() {
  const { theme } = useTheme();
  return (
    <View style={styles.centeredFill}>
      <LoadingRing />
      <Text style={[theme.styles.text.title, styles.centeredText]}>Waiting for your trainer</Text>
      <Text style={[styles.body, styles.centeredText, { color: theme.colors.textSecondary }]}>
        Your session starts when your trainer opens it. Keep this screen open, you will be asked to join.
      </Text>
      <View style={[styles.connectedPill, { backgroundColor: `${theme.colors.success}26` }]}>
        <PulsingDot color={theme.colors.success} />
        <Text style={[styles.connectedText, { color: theme.colors.success }]}>Connected · listening for a session</Text>
      </View>
    </View>
  );
}

function InviteRow({ icon, label, value }) {
  const { theme } = useTheme();
  return (
    <View style={styles.inviteRow}>
      <Feather name={icon} size={theme.sizes.icon.inline} color={theme.colors.textSecondary} />
      <Text style={[styles.inviteRowLabel, { color: theme.colors.textSecondary }]}>{label}</Text>
      <Text style={[styles.inviteRowValue, { color: theme.colors.text }]}>{value}</Text>
    </View>
  );
}

function InvitedView({ invite, onAccept, onDecline }) {
  const { theme } = useTheme();
  return (
    <View>
      <Text style={[theme.styles.text.title]}>{invite.trainerName} started a session</Text>
      <Text style={[styles.body, { color: theme.colors.textSecondary, marginBottom: 20 }]}>Just now</Text>

      <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        <View style={styles.inviteRow}>
          <Feather name="cpu" size={theme.sizes.icon.inline} color={theme.colors.textSecondary} />
          <Text style={[styles.inviteRowValue, { color: theme.colors.text }]}>
            {invite.boardName} · {invite.boardLocation}
          </Text>
        </View>
        <InviteRow icon="smartphone" label="On your phone" value="Live balance and transcript" />
        <InviteRow icon="mic" label="Recorded" value="Voice and board movement" />
      </View>

      <Text style={[styles.body, { color: theme.colors.textSecondary, marginVertical: 20 }]}>
        Step onto the board when you are ready. Your trainer starts and ends each talk.
      </Text>

      <Button title="Accept and join" onPress={onAccept} style={styles.action} />
      <Button title="Not now" variant="outline" onPress={onDecline} style={styles.action} />
    </View>
  );
}

function stabilityStatus(value) {
  if (value == null) return { label: '–', tone: 'neutral' };
  if (value >= 55) return { label: 'In target range', tone: 'good' };
  return { label: 'Work on this', tone: 'warn' };
}

function LiveView({ live }) {
  const { theme } = useTheme();
  if (!live) {
    return (
      <View style={styles.centeredFill}>
        <Text style={[styles.body, { color: theme.colors.textSecondary }]}>Connecting to the board…</Text>
      </View>
    );
  }
  const status = stabilityStatus(live.stabilityNow);
  const statusColor = status.tone === 'good' ? theme.colors.success : theme.colors.danger;

  return (
    <View>
      <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
        Recording · Talk {live.talkNumber} · {formatElapsed(live.elapsedMs)}
      </Text>
      <Text style={[styles.body, { color: theme.colors.textSecondary, marginBottom: 16 }]}>
        Coached by Jonas · PV-0142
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

        <Text style={[styles.subheading, { color: theme.colors.textSecondary, marginTop: 16 }]}>SWAY X AND Y</Text>
        <SwayTimelineChart history={live.swayHistory} />
      </View>

      <LiveTranscript lines={live.transcript} />
    </View>
  );
}

function BetweenTalksView({ analysing, lastResult, talks }) {
  const { theme } = useTheme();
  return (
    <View>
      <Text style={[theme.styles.text.title]}>Training with Jonas</Text>
      <Text style={[styles.body, { color: theme.colors.textSecondary, marginBottom: 16 }]}>
        Between talks · {talks.length} talks so far
      </Text>

      {analysing && (
        <View style={[styles.banner, { backgroundColor: `${theme.colors.accent}33` }]}>
          <Text style={[styles.bannerTitle, { color: theme.colors.text }]}>Analysing your voice</Text>
          <Text style={[styles.body, { color: theme.colors.text }]}>
            Usually under a minute. Stability is ready.
          </Text>
        </View>
      )}

      <Text style={[theme.styles.text.heading, { color: theme.colors.text, marginBottom: 12 }]}>
        Talk {lastResult?.talkNumber} {analysing ? 'just finished' : `· ${lastResult?.durationLabel}`}
      </Text>
      <TrainMetricsGrid talk={lastResult} />

      {talks.length > 0 && (
        <View style={{ marginTop: 20 }}>
          <TalksInSessionList talks={talks} />
        </View>
      )}

      <Text style={[styles.body, { color: theme.colors.textSecondary, marginTop: 12 }]}>
        Jonas will start the next talk. Your screen switches to live feedback when it begins.
      </Text>
    </View>
  );
}

export function TrainScreen() {
  const { phase, invite, live, lastResult, talks, handleAccept, handleDecline } = useTrain();

  return (
    <ScreenContainer scroll edges={['top', 'left', 'right']}>
      {phase === 'waiting' && <WaitingView />}
      {phase === 'invited' && invite && (
        <InvitedView invite={invite} onAccept={handleAccept} onDecline={handleDecline} />
      )}
      {phase === 'live' && <LiveView live={live} />}
      {(phase === 'analysing' || phase === 'between') && (
        <BetweenTalksView analysing={phase === 'analysing'} lastResult={lastResult} talks={talks} />
      )}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  centeredFill: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: 60,
  },
  centeredText: {
    textAlign: 'center',
  },
  ringWrap: {
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
  },
  ring: {
    position: 'absolute',
    borderWidth: 4,
  },
  ringCenter: {
    alignItems: 'center',
    justifyContent: 'center',
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    marginTop: 12,
  },
  connectedPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderRadius: 20,
    paddingVertical: 8,
    paddingHorizontal: 14,
    marginTop: 24,
  },
  connectedText: {
    fontSize: 13,
    fontWeight: '700',
  },
  dot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
  },
  inviteRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 10,
  },
  inviteRowLabel: {
    fontSize: 13,
    flex: 1,
  },
  inviteRowValue: {
    fontSize: 14,
    fontWeight: '700',
  },
  action: {
    marginTop: 10,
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
  banner: {
    borderRadius: 12,
    padding: 14,
    marginBottom: 16,
  },
  bannerTitle: {
    fontSize: 13,
    fontWeight: '700',
    marginBottom: 4,
  },
});
