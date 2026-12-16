import Svg, { Circle, Line, Path, Rect } from 'react-native-svg';

import { feedback } from '../../assets/styles/colors';
import { useTheme } from '../providers/ThemeProvider';

const SCORE_MIN = 40;
const SCORE_MAX = 100;

function xFor(t, totalSeconds, width) {
  return (t / totalSeconds) * width;
}

function yFor(value, height) {
  const ratio = (value - SCORE_MIN) / (SCORE_MAX - SCORE_MIN);
  return height - Math.min(1, Math.max(0, ratio)) * height;
}

function pathFor(points, key, totalSeconds, width, height) {
  return points
    .map((point, i) => `${i === 0 ? 'M' : 'L'} ${xFor(point.t, totalSeconds, width)} ${yFor(point[key], height)}`)
    .join(' ');
}

function statusColor(status, theme) {
  return status === 'on' ? theme.colors.success : feedback.warning;
}

export function TalkTargetChart({ points, totalSeconds, targetMin, targetMax, nowSeconds, width, height = 180 }) {
  const { theme } = useTheme();
  const targetTop = yFor(targetMax, height);
  const targetHeight = yFor(targetMin, height) - targetTop;
  const nowX = xFor(nowSeconds, totalSeconds, width);
  // No backend stability/sway timeline exists yet
  const hasStability = points.some((point) => typeof point.stability === 'number');

  return (
    <Svg width={width} height={height}>
      <Rect x={0} y={targetTop} width={width} height={targetHeight} fill={`${theme.colors.success}22`} />

      <Path d={pathFor(points, 'voice', totalSeconds, width, height)} stroke={theme.colors.speech} strokeWidth={2.5} fill="none" />
      {hasStability && (
        <Path
          d={pathFor(points, 'stability', totalSeconds, width, height)}
          stroke={theme.colors.stability}
          strokeWidth={2.5}
          strokeDasharray="6,4"
          fill="none"
        />
      )}

      {points.map((point) => (
        <Circle
          key={`voice-${point.t}`}
          cx={xFor(point.t, totalSeconds, width)}
          cy={yFor(point.voice, height)}
          r={3}
          fill={statusColor(point.voiceStatus, theme)}
        />
      ))}
      {hasStability && points.map((point) => (
        <Circle
          key={`stability-${point.t}`}
          cx={xFor(point.t, totalSeconds, width)}
          cy={yFor(point.stability, height)}
          r={3}
          fill={statusColor(point.stabilityStatus, theme)}
        />
      ))}

      <Line x1={nowX} y1={0} x2={nowX} y2={height} stroke={theme.colors.text} strokeWidth={2} />
    </Svg>
  );
}
