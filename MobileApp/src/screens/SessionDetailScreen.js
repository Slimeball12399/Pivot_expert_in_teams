import { router } from 'expo-router';
import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { LoadErrorState } from '../components/LoadErrorState';
import { ScreenContainer } from '../components/ScreenContainer';
import { TalkGraphsModal } from '../components/TalkGraphsModal';
import { TalkRow } from '../components/TalkRow';
import { TalkRowSkeleton } from '../components/TalkRowSkeleton';
import { useSessionDetail } from '../hooks/useSessionDetail';
import { useTheme } from '../providers/ThemeProvider';
import { ScreenHeader } from '../ui/ScreenHeader';
import { dateBadge } from '../utils/format';

export function SessionDetailScreen({ sessionId }) {
  const { theme } = useTheme();
  const { session, loading, loadError } = useSessionDetail(sessionId);
  const { month, day } = dateBadge(session?.date);
  // The talk whose graphs are open, or null. Only analysed talks can be
  // opened: the others have nothing to plot yet.
  const [openTalk, setOpenTalk] = useState(null);

  return (
    <ScreenContainer scroll>
      <ScreenHeader kicker="Session" title={session ? session.title : '...'} onBack={() => router.back()} />

      {loadError ? (
        <LoadErrorState message={loadError} />
      ) : loading ? (
        <>
          <TalkRowSkeleton />
          <TalkRowSkeleton />
          <TalkRowSkeleton />
        </>
      ) : (
        <>
          <View style={[styles.summary, { backgroundColor: theme.colors.surface }]}>
            <View style={[styles.dateBadge, { backgroundColor: theme.colors.primary }]}>
              <Text style={[styles.dateMonth, { color: theme.colors.primaryText }]}>{month}</Text>
              <Text style={[styles.dateDay, { color: theme.colors.primaryText }]}>{day}</Text>
            </View>
            <View style={styles.summaryText}>
              <Text style={[styles.summaryLine, { color: theme.colors.textSecondary }]}>
                {session.durationMinutes != null ? `${session.durationMinutes} min` : '-- min'}
                {' · '}
                {session.talkCount} {session.talkCount === 1 ? 'talk' : 'talks'}
              </Text>
              {session.counted ? (
                <View style={styles.scoreRow}>
                  <View style={[styles.dot, { backgroundColor: theme.colors.danger }]} />
                  <Text style={[styles.score, { color: theme.colors.text }]}>
                    Speech {session.speechScore != null ? session.speechScore : '--'}
                  </Text>
                  <View style={[styles.dot, styles.dotGap, { backgroundColor: theme.colors.stability }]} />
                  <Text style={[styles.score, { color: theme.colors.text }]}>
                    Stability {session.stabilityScore != null ? session.stabilityScore : '--'}
                  </Text>
                </View>
              ) : (
                <Text style={[styles.notCounted, { color: theme.colors.textSecondary }]}>
                  Not counted{session.reason ? ` · ${session.reason}` : ''}
                </Text>
              )}
            </View>
          </View>

          {session.talks.length === 0 ? (
            <Text style={[styles.empty, { color: theme.colors.textSecondary }]}>
              No talks were recorded in this session.
            </Text>
          ) : (
            session.talks.map((talk, index) => (
              <TalkRow
                key={talk.id}
                talk={talk}
                index={index}
                onPress={talk.status === 'COMPLETED'
                  ? () => setOpenTalk({ ...talk, number: index + 1 })
                  : undefined}
              />
            ))
          )}
        </>
      )}

      <TalkGraphsModal
        visible={openTalk != null}
        talkId={openTalk?.id}
        talkNumber={openTalk?.number}
        durationLabel={openTalk?.durationMinutes != null ? `${openTalk.durationMinutes} min` : null}
        onClose={() => setOpenTalk(null)}
      />
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  summary: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    borderRadius: 16,
    padding: 14,
    marginBottom: 20,
  },
  dateBadge: {
    width: 52,
    height: 52,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dateMonth: {
    fontSize: 11,
    fontWeight: '700',
  },
  dateDay: {
    fontSize: 16,
    fontWeight: '700',
  },
  summaryText: {
    flex: 1,
  },
  summaryLine: {
    fontSize: 13,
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
  notCounted: {
    fontSize: 12,
    fontStyle: 'italic',
    marginTop: 6,
  },
  empty: {
    fontSize: 14,
    lineHeight: 20,
    marginTop: 12,
  },
});
