import { Feather } from '@expo/vector-icons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

export function TrainGraphsRow({ ready, onPress }) {
  const { theme } = useTheme();
  return (
    <Pressable
      onPress={ready ? onPress : undefined}
      style={[styles.card, { backgroundColor: `${theme.colors.accent}26`, borderColor: theme.colors.accent }]}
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

const styles = StyleSheet.create({
  card: {
    borderRadius: 16,
    borderWidth: 1,
    padding: 16,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
  },
  flexItem: {
    flex: 1,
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
});
