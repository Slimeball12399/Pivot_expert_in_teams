import { Feather } from '@expo/vector-icons';
import { useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { formatElapsed } from '../utils/format';
import { TalkGraphsModal } from './TalkGraphsModal';
import { TalksInSessionList } from './TalksInSessionList';
import { TrainGraphsRow } from './TrainGraphsRow';
import { TrainMetricsGrid } from './TrainMetricsGrid';

export function TrainBetweenTalksView({ analysing, invite, lastResult, talks, sessionElapsedMs }) {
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
        <TrainGraphsRow ready={!analysing} onPress={() => setGraphsOpen(true)} />
      </View>

      <TalkGraphsModal
        visible={graphsOpen}
        talkId={lastResult?.talkId}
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

const styles = StyleSheet.create({
  body: {
    fontSize: 14,
    lineHeight: 20,
    marginTop: 12,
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
