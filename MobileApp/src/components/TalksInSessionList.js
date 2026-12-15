import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

export function TalksInSessionList({ talks }) {
  const { theme } = useTheme();
  return (
    <View>
      <Text style={[theme.styles.text.heading, styles.heading, { color: theme.colors.text }]}>
        Talks in this session
      </Text>
      {talks.map((talk) => (
        <View
          key={talk.talkNumber}
          style={[styles.row, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}
        >
          <View>
            <Text style={[styles.title, { color: theme.colors.text }]}>
              Talk {talk.talkNumber}
              {talk.label ? <Text style={{ color: theme.colors.textSecondary, fontWeight: '400' }}> · {talk.label}</Text> : null}
            </Text>
            <Text style={[styles.duration, { color: theme.colors.textSecondary }]}>{talk.durationLabel}</Text>
          </View>
          <Text style={[styles.scores, { color: theme.colors.textSecondary }]}>
            Speech <Text style={{ color: theme.colors.speech, fontWeight: '700' }}>{talk.speech}</Text>
            {'  '}
            Stability <Text style={{ color: theme.colors.stability, fontWeight: '700' }}>{talk.stability}</Text>
          </Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  heading: {
    marginTop: 20,
    marginBottom: 12,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    borderRadius: 14,
    borderWidth: 1,
    padding: 14,
    marginBottom: 10,
  },
  title: {
    fontSize: 14,
    fontWeight: '700',
  },
  duration: {
    fontSize: 12,
    marginTop: 2,
  },
  scores: {
    fontSize: 12,
  },
});
