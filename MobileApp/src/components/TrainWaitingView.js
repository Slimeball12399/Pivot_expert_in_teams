import { StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { PulsingDot } from '../ui/PulsingDot';
import { LoadingRing } from './LoadingRing';

export function TrainWaitingView() {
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
});
