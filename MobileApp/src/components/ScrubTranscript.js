import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

function currentWordIndex(words, nowSeconds) {
  let index = 0;
  for (let i = 0; i < words.length; i += 1) {
    if (words[i].t <= nowSeconds) index = i;
    else break;
  }
  return index;
}

export function ScrubTranscript({ words, nowSeconds }) {
  const { theme } = useTheme();
  const activeIndex = currentWordIndex(words, nowSeconds);
  const windowStart = Math.max(0, activeIndex - 10);
  const windowEnd = Math.min(words.length, activeIndex + 10);
  const visible = words.slice(windowStart, windowEnd);

  return (
    <View style={[styles.wrap, { backgroundColor: theme.colors.surface, borderColor: theme.colors.border }]}>
      <Text style={styles.text}>
        {visible.map((item, i) => {
          const isActive = windowStart + i === activeIndex;
          return (
            <Text
              key={windowStart + i}
              style={[
                styles.word,
                { color: isActive ? theme.colors.primaryText : theme.colors.textSecondary },
                isActive && { backgroundColor: theme.colors.accent },
              ]}
            >
              {item.word}{' '}
            </Text>
          );
        })}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    borderRadius: 14,
    borderWidth: 1,
    padding: 16,
  },
  text: {
    fontSize: 16,
    lineHeight: 26,
  },
  word: {
    fontSize: 16,
  },
});
