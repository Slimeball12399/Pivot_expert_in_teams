import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

function Dot({ color }) {
  return <View style={[styles.dot, { backgroundColor: color }]} />;
}

export function TalksInSessionList({ talks }) {
  const { theme } = useTheme();
  return (
    <View>
      <Text style={[theme.styles.text.heading, styles.heading, { color: theme.colors.text }]}>
        Talks in this session
      </Text>
      <View style={[styles.list, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
        {talks.map((talk, index) => {
          const analysing = talk.speech === 'analysing';
          return (
            <View
              key={talk.talkNumber}
              style={[
                styles.row,
                index > 0 && { borderTopWidth: 1, borderTopColor: theme.colors.border },
                index === 0 && { backgroundColor: `${theme.colors.accent}26` },
              ]}
            >
              <View>
                <Text style={[styles.title, { color: theme.colors.text }]}>Talk {talk.talkNumber}</Text>
                <Text style={[styles.duration, { color: theme.colors.textSecondary }]}>{talk.durationLabel}</Text>
              </View>
              <View style={styles.scoresRow}>
                <View style={styles.scoreItem}>
                  <Dot color={theme.colors.speech} />
                  <Text style={[styles.scoreLabel, { color: theme.colors.textSecondary }]}>Speech</Text>
                  <Text
                    style={[
                      styles.scoreValue,
                      analysing
                        ? { color: theme.colors.textSecondary, fontStyle: 'italic' }
                        : { color: theme.colors.text },
                    ]}
                  >
                    {talk.speech}
                  </Text>
                </View>
                <View style={styles.scoreItem}>
                  <Dot color={theme.colors.stability} />
                  <Text style={[styles.scoreLabel, { color: theme.colors.textSecondary }]}>Stability</Text>
                  <Text style={[styles.scoreValue, { color: theme.colors.text }]}>{talk.stability}</Text>
                </View>
              </View>
            </View>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  heading: {
    marginTop: 20,
    marginBottom: 12,
  },
  list: {
    borderWidth: 1,
    borderRadius: 14,
    overflow: 'hidden',
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 14,
  },
  title: {
    fontSize: 14,
    fontWeight: '700',
  },
  duration: {
    fontSize: 12,
    marginTop: 2,
  },
  scoresRow: {
    flexDirection: 'row',
    gap: 16,
  },
  scoreItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
  },
  dot: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
  },
  scoreLabel: {
    fontSize: 12,
  },
  scoreValue: {
    fontSize: 17,
    fontWeight: '700',
  },
});
