import { KeyboardAvoidingView, Platform, StyleSheet, View } from 'react-native';
import { KeyboardAwareScrollView } from 'react-native-keyboard-aware-scroll-view';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useTheme } from '../providers/ThemeProvider';

const FOCUSED_FIELD_GAP = 90;

// Shared screen wrapper: safe-area + themed background + padding
// `edges` defaults to all sides; screens rendered under the tab bar should pass
// edges={['top', 'left', 'right']} since the tab bar already reserves the
// bottom safe-area inset itself (otherwise it gets reserved twice).
export function ScreenContainer({ children, scroll = false, edges }) {
  const { theme } = useTheme();

  if (scroll) {
    return (
      <SafeAreaView edges={edges} style={[styles.safeArea, { backgroundColor: theme.colors.background }]}>
        <KeyboardAwareScrollView
          style={styles.flex}
          contentContainerStyle={styles.content}
          keyboardShouldPersistTaps="handled"
          enableOnAndroid
          extraScrollHeight={FOCUSED_FIELD_GAP}
        >
          {children}
        </KeyboardAwareScrollView>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView edges={edges} style={[styles.safeArea, { backgroundColor: theme.colors.background }]}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <View style={styles.content}>{children}</View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
  },
  flex: {
    flex: 1,
  },
  content: {
    flexGrow: 1,
    padding: 24,
    paddingBottom: 48,
  },
});
