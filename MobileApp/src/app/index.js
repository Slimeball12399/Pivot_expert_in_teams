import { Redirect } from 'expo-router';
import { ActivityIndicator, StyleSheet, View } from 'react-native';

import { useInitialRoute } from '../hooks/useInitialRoute';
import { useTheme } from '../providers/ThemeProvider';

export default function Index() {
  const { ready, href } = useInitialRoute();
  const { theme } = useTheme();

  if (!ready) {
    return (
      <View style={[styles.container, { backgroundColor: theme.colors.background }]}>
        <ActivityIndicator color={theme.colors.primary} />
      </View>
    );
  }

  return <Redirect href={href} />;
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
