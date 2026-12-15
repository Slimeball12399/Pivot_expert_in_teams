import { Feather } from '@expo/vector-icons';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Animated, Easing, Pressable, StyleSheet, Text, View } from 'react-native';

import { BottomSheet } from '../components/BottomSheet';
import { LiveTranscript } from '../components/LiveTranscript';
import { LiveViewSkeleton } from '../components/LiveViewSkeleton';
import { PivotIcon } from '../components/PivotIcon';
import { ScreenContainer } from '../components/ScreenContainer';
import { SwayCompass } from '../components/SwayCompass';
import { SwayTimelineChart } from '../components/SwayTimelineChart';
import { TalkGraphsModal } from '../components/TalkGraphsModal';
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

function formatSwayNow(x, y) {
  const xLabel = `${Math.abs(x).toFixed(0)} mm ${x >= 0 ? 'right' : 'left'}`;
  const yLabel = `${Math.abs(y).toFixed(0)} mm ${y >= 0 ? 'front' : 'back'}`;
  return `${xLabel} · ${yLabel}`;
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

function InviteDetailRow({ label, value }) {
  const { theme } = useTheme();
  return (
    <View style={styles.inviteRow}>
      <Text style={[styles.inviteRowLabel, { color: theme.colors.textSecondary }]}>{label}</Text>
      <Text style={[styles.inviteRowValue, { color: theme.colors.text }]}>{value}</Text>
    </View>
  );
}

function InviteSheetContent({ invite, onAccept, onDecline }) {
  const { theme } = useTheme();
  const initials = `${invite.trainerName?.[0] ?? ''}${invite.trainerLastName?.[0] ?? ''}`.toUpperCase();
  return (
    <View>
      <View style={styles.inviteHeaderRow}>
        <View style={[styles.avatar, { backgroundColor: theme.colors.primary }]}>
          <Text style={[styles.avatarText, { color: theme.colors.primaryText }]}>{initials}</Text>
        </View>
        <View>
          <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
            {invite.trainerName} started a session
          </Text>
          <Text style={[styles.body, { color: theme.colors.textSecondary, marginTop: 2 }]}>Just now</Text>
        </View>
      </View>

      <View style={[styles.inviteDetails, { backgroundColor: theme.colors.background }]}>
        <InviteDetailRow label="Board" value={`${invite.boardName} · ${invite.boardLocation}`} />
        <InviteDetailRow label="On your phone" value="Live balance and transcript" />
        <InviteDetailRow label="Recorded" value="Voice and board movement" />
      </View>

      <Text style={[styles.body, { color: theme.colors.textSecondary, marginVertical: 20 }]}>
        Step onto the board when you are ready. Your trainer starts and ends each talk.
      </Text>

      <Button title="Accept and join" onPress={onAccept} style={styles.action} />
      <Pressable onPress={onDecline} style={styles.notNow}>
        <Text style={[styles.notNowText, { color: theme.colors.text }]}>Not now</Text>
      </Pressable>
    </View>
  );
}

function stabilityStatus(value) {
  if (value == null) return { label: '–', tone: 'neutral' };
  if (value >= 55) return { label: 'In target range', tone: 'good' };
  return { label: 'Work on this', tone: 'warn' };
}

function LiveView({ live, invite }) {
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

function GraphsRow({ ready, onPress }) {
  const { theme } = useTheme();
  return (
    <Pressable
      onPress={ready ? onPress : undefined}
      style={[styles.card, styles.graphsRow, { backgroundColor: `${theme.colors.accent}26`, borderColor: theme.colors.accent }]}
    >
      <View style={[styles.graphsIcon, { backgroundColor: theme.colors.primary }]}>
        <Feather name="bar-chart-2" size={theme.sizes.icon.inContainer} color={theme.colors.primaryText} />
      </View>
      <View style={styles.flexItem}>
        <Text style={[styles.graphsTitle, { color: theme.colors.text }]}>
          {ready ? 'See the graphs' : 'Graphs are on the way'}
        </Text>
        <Text style={[styles.body, { color: theme.colors.textSecondary, marginTop: 2 }]}>
          {ready
            ? 'Voice and stability over the talk, with what you said. Turn your phone sideways.'
            : 'They open here as soon as the voice analysis is done.'}
        </Text>
      </View>
      {ready && <Feather name="chevron-right" size={theme.sizes.icon.chevron} color={theme.colors.text} />}
    </Pressable>
  );
}

function BetweenTalksView({ analysing, invite, lastResult, talks, sessionElapsedMs }) {
  const { theme } = useTheme();
  const [graphsOpen, setGraphsOpen] = useState(false);
  const currentTalk = {
    talkNumber: lastResult?.talkNumber,
    durationLabel: lastResult?.durationLabel,
    speech: analysing ? 'analysing' : lastResult?.voice,
    stability: lastResult?.stability,
  };
  const allTalks = lastResult ? [currentTalk, ...talks] : talks;

  return (
    <View>
      <Text style={[theme.styles.text.title]}>Training with {invite?.trainerName}</Text>
      <Text style={[styles.body, { color: theme.colors.textSecondary, marginBottom: 16 }]}>
        Between talks · {allTalks.length} talks · {formatElapsed(sessionElapsedMs)}
      </Text>

      {analysing && (
        <View style={[styles.banner, { backgroundColor: `${theme.colors.accent}33` }]}>
          <View style={styles.bannerHeaderRow}>
            <ActivityIndicator size="small" color={theme.colors.text} />
            <Text style={[styles.bannerTitle, { color: theme.colors.text, marginBottom: 0 }]}>
              Analysing your voice
            </Text>
          </View>
          <Text style={[styles.body, { color: theme.colors.text, marginTop: 4 }]}>
            Usually under a minute. Stability is ready.
          </Text>
        </View>
      )}

      <Text style={[theme.styles.text.heading, { color: theme.colors.text, marginBottom: 12 }]}>
        Talk {lastResult?.talkNumber} Just finished · {lastResult?.durationLabel}
      </Text>
      <TrainMetricsGrid talk={lastResult} />

      <View style={{ marginTop: 12 }}>
        <GraphsRow ready={!analysing} onPress={() => setGraphsOpen(true)} />
      </View>

      <TalkGraphsModal
        visible={graphsOpen}
        talkNumber={lastResult?.talkNumber}
        durationLabel={lastResult?.durationLabel}
        onClose={() => setGraphsOpen(false)}
      />

      {allTalks.length > 0 && (
        <View style={{ marginTop: 20 }}>
          <TalksInSessionList talks={allTalks} />
        </View>
      )}

      <View style={[styles.footerNote, { backgroundColor: `${theme.colors.primary}14` }]}>
        <Feather name="clock" size={theme.sizes.icon.inline} color={theme.colors.primary} />
        <Text style={[styles.body, styles.footerNoteText, { color: theme.colors.text }]}>
          {invite?.trainerName} will start the next talk. Your screen switches to live feedback when it begins.
        </Text>
      </View>
    </View>
  );
}

export function TrainScreen() {
  const { phase, invite, live, lastResult, talks, sessionElapsedMs, handleAccept, handleDecline } = useTrain();

  return (
    <ScreenContainer scroll edges={['top', 'left', 'right']}>
      {(phase === 'waiting' || phase === 'invited') && <WaitingView />}
      {phase === 'live' && <LiveView live={live} invite={invite} />}
      {(phase === 'analysing' || phase === 'between') && (
        <BetweenTalksView
          analysing={phase === 'analysing'}
          invite={invite}
          lastResult={lastResult}
          talks={talks}
          sessionElapsedMs={sessionElapsedMs}
        />
      )}

      <BottomSheet visible={phase === 'invited'} onClose={handleDecline}>
        {invite && <InviteSheetContent invite={invite} onAccept={handleAccept} onDecline={handleDecline} />}
      </BottomSheet>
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
  inviteHeaderRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    marginBottom: 20,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: 24,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    fontSize: 16,
    fontWeight: '700',
  },
  inviteDetails: {
    borderRadius: 14,
    padding: 14,
  },
  inviteRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 6,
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
  notNow: {
    alignItems: 'center',
    marginTop: 14,
  },
  notNowText: {
    fontSize: 15,
    fontWeight: '700',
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
  bannerHeaderRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  bannerTitle: {
    fontSize: 13,
    fontWeight: '700',
    marginBottom: 4,
  },
  graphsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
  },
  graphsIcon: {
    width: 44,
    height: 44,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  graphsTitle: {
    fontSize: 14,
    fontWeight: '700',
  },
  footerNote: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderRadius: 12,
    padding: 14,
    marginTop: 12,
  },
  footerNoteText: {
    flex: 1,
    marginTop: 0,
  },
});
