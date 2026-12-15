import { useEffect, useRef, useState } from 'react';
import { Animated, ScrollView, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

function TranscriptLine({ text }) {
  const { theme } = useTheme();
  const [opacity] = useState(() => new Animated.Value(0));

  useEffect(() => {
    Animated.timing(opacity, { toValue: 1, duration: 400, useNativeDriver: true }).start();
  }, [opacity]);

  return (
    <Animated.Text style={[styles.line, { color: theme.colors.text, opacity }]}>{text}</Animated.Text>
  );
}

export function LiveTranscript({ lines }) {
  const { theme } = useTheme();
  const scrollRef = useRef(null);
  const [contentHeight, setContentHeight] = useState(0);

  useEffect(() => {
    scrollRef.current?.scrollTo({ y: contentHeight, animated: true });
  }, [contentHeight]);

  return (
    <View style={[styles.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
      <Text style={[styles.heading, { color: theme.colors.textSecondary }]}>LIVE TRANSCRIPT</Text>
      {lines.length === 0 ? (
        <Text style={[styles.placeholder, { color: theme.colors.textSecondary }]}>Listening…</Text>
      ) : (
        <ScrollView
          ref={scrollRef}
          style={styles.scroll}
          onContentSizeChange={(_, height) => setContentHeight(height)}
          showsVerticalScrollIndicator={false}
        >
          {lines.map((line, index) => (
            <TranscriptLine key={index} text={line} />
          ))}
        </ScrollView>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
    marginTop: 16,
  },
  heading: {
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 0.5,
    marginBottom: 8,
  },
  scroll: {
    maxHeight: 110,
  },
  line: {
    fontSize: 14,
    lineHeight: 20,
    marginBottom: 6,
  },
  placeholder: {
    fontSize: 13,
    fontStyle: 'italic',
  },
});
