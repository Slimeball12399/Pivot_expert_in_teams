import { View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

const BASE_WIDTH = 110;
const BASE_HEIGHT = 60;

export function PivotIcon({ size = BASE_WIDTH, beamColor, ballColor }) {
  const { theme } = useTheme();
  const scale = size / BASE_WIDTH;
  const width = BASE_WIDTH * scale;
  const height = BASE_HEIGHT * scale;
  const resolvedBeamColor = beamColor ?? theme.colors.text;
  const resolvedBallColor = ballColor ?? theme.colors.accent;

  return (
    <View style={{ width, height }}>
      <View
        style={{
          position: 'absolute',
          bottom: 4 * scale,
          left: 42 * scale,
          width: 0,
          height: 0,
          borderLeftWidth: 13 * scale,
          borderRightWidth: 13 * scale,
          borderBottomWidth: 22 * scale,
          borderLeftColor: 'transparent',
          borderRightColor: 'transparent',
          borderBottomColor: resolvedBeamColor,
        }}
      />
      <View
        style={{
          position: 'absolute',
          top: 26 * scale,
          left: 5 * scale,
          width: 100 * scale,
          height: 7 * scale,
          borderRadius: 4 * scale,
          backgroundColor: resolvedBeamColor,
          transform: [{ rotate: '-16deg' }],
        }}
      />
      <View
        style={{
          position: 'absolute',
          top: 2 * scale,
          right: 2 * scale,
          width: 26 * scale,
          height: 26 * scale,
          borderRadius: 13 * scale,
          backgroundColor: resolvedBallColor,
        }}
      />
    </View>
  );
}
