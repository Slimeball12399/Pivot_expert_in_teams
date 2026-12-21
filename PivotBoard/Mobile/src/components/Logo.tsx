// Pivot placeholder logo (design system assets/Logos): a bar balancing on a
// fulcrum with the rose ball (the voice), plus the geometric "pivot" wordmark.
import React from 'react';
import Svg, { Circle, G, Path, Rect } from 'react-native-svg';

const ROSE = '#E3B7CB';

export function Logo({ ink, width = 140 }: { ink: string; width?: number }) {
  const height = (width * 120) / 400;
  return (
    <Svg width={width} height={height} viewBox="0 0 400 120" accessibilityLabel="pivot">
      <G transform="translate(0 20) scale(1.25)">
        <G fill={ink}>
          <Path d="M32 36 L44 56 H20 Z" />
          <Rect x={6} y={27} width={52} height={6} rx={3} transform="rotate(-8 32 30)" />
        </G>
        <Circle cx={44} cy={17.5} r={7} fill={ROSE} />
      </G>
      <G transform="translate(100 18)">
        <G fill="none" stroke={ink} strokeWidth={12}>
          <Path d="M18 20 V106" />
          <Circle cx={42} cy={50} r={24} />
          <Path d="M92 20 V80" />
          <Path d="M110 20 L135 80 L160 20" strokeLinejoin="miter" />
          <Circle cx={200} cy={50} r={24} />
          <Path d="M252 2 V80 M236 26 H270" />
        </G>
        <Circle cx={92} cy={2} r={8} fill={ROSE} />
      </G>
    </Svg>
  );
}
