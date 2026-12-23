import { useEffect, useState } from 'react';
import { Animated, Easing, StyleSheet, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { PivotIcon } from './PivotIcon';

export function LoadingRing({ size = 96 }) {
  const { theme } = useTheme();
  const [rotation] = useState(() => new Animated.Value(0));

  useEffect(() => {
    const loop = Animated.loop(
      Animated.timing(rotation, { toValue: 1, duration: 1400, easing: Easing.linear, useNativeDriver: true }),
    );
    loop.start();
    return () => loop.stop();
  }, [rotation]);

  const spin = rotation.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] });

  return (
    <View style={[styles.ringWrap, { width: size, height: size }]}>
      <Animated.View
        style={[
          styles.ring,
          {
            width: size,
            height: size,
            borderRadius: size / 2,
            borderColor: `${theme.colors.primary}22`,
            borderTopColor: theme.colors.primary,
            transform: [{ rotate: spin }],
          },
        ]}
      />
      <View style={styles.ringCenter}>
        <PivotIcon size={size * 0.55} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  ringWrap: {
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 20,
  },
  ring: {
    position: 'absolute',
    borderWidth: 4,
  },
  ringCenter: {
    alignItems: 'center',
    justifyContent: 'center',
  },
});
