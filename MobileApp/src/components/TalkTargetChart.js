import Svg, { Circle, Line, Path, Rect } from 'react-native-svg';

import { feedback } from '../../assets/styles/colors';
import { useTheme } from '../providers/ThemeProvider';

const SCORE_MIN = 40;
const SCORE_MAX = 100;

// A talk with no recorded length would divide by zero here and put NaN into
// an SVG path, which the native renderer rejects outright.
function xFor(t, totalSeconds, width) {
  const span = Number.isFinite(totalSeconds) && totalSeconds > 0 ? totalSeconds : 1;
  const x = (t / span) * width;
  return Number.isFinite(x) ? x : 0;
}

function yFor(value, height) {
  const ratio = (value - SCORE_MIN) / (SCORE_MAX - SCORE_MIN);
  if (!Number.isFinite(ratio)) return height;
  return height - Math.min(1, Math.max(0, ratio)) * height;
}

// Only points with a real time and a real score can be drawn.
function plottable(points) {
  return (points ?? []).filter(
    ([t, score]) => Number.isFinite(t) && typeof score === 'number' && Number.isFinite(score),
  );
}

// Points are [seconds, score]
function pathFor(points, totalSeconds, width, height) {
  let path = '';
  let drawing = false;
  for (const [t, score] of points ?? []) {
    if (typeof score !== 'number' || !Number.isFinite(score) || !Number.isFinite(t)) {
      drawing = false;
      continue;
    }
    path += `${drawing ? 'L' : 'M'} ${xFor(t, totalSeconds, width)} ${yFor(score, height)} `;
    drawing = true;
  }
  return path.trim();
}

export function TalkTargetChart({
  voicePoints = [], stabilityPoints = [], totalSeconds, targetMin, targetMax, nowSeconds, width, height = 180,
}) {
  const { theme } = useTheme();
  const targetTop = yFor(targetMax, height);
  const targetHeight = yFor(targetMin, height) - targetTop;
  const nowX = xFor(nowSeconds, totalSeconds, width);

  function dotsFor(points, keyPrefix) {
    return plottable(points)
      .map(([t, score]) => (
        <Circle
          key={`${keyPrefix}-${t}`}
          cx={xFor(t, totalSeconds, width)}
          cy={yFor(score, height)}
          r={3}
          fill={score >= targetMin && score <= targetMax ? theme.colors.success : feedback.warning}
        />
      ));
  }

  return (
    <Svg width={width} height={height}>
      <Rect x={0} y={targetTop} width={width} height={targetHeight} fill={`${theme.colors.success}22`} />

      <Path
        d={pathFor(voicePoints, totalSeconds, width, height)}
        stroke={theme.colors.speech}
        strokeWidth={2.5}
        fill="none"
      />
      <Path
        d={pathFor(stabilityPoints, totalSeconds, width, height)}
        stroke={theme.colors.stability}
        strokeWidth={2.5}
        strokeDasharray="6,4"
        fill="none"
      />

      {dotsFor(voicePoints, 'voice')}
      {dotsFor(stabilityPoints, 'stability')}

      <Line x1={nowX} y1={0} x2={nowX} y2={height} stroke={theme.colors.text} strokeWidth={2} />
    </Svg>
  );
}
