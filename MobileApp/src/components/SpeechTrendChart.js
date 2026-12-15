import SvgChart, { SVGRenderer } from '@wuba/react-native-echarts/svgChart';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent } from 'echarts/components';
import { useEffect, useRef } from 'react';
import { useWindowDimensions, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { formatShortDate } from '../utils/format';

echarts.use([SVGRenderer, LineChart, GridComponent]);

const CHART_HEIGHT = 180;
const SCREEN_PADDING = 48;

export function SpeechTrendChart({ points, extraInset = 0 }) {
  const { theme } = useTheme();
  const chartRef = useRef(null);
  const { width } = useWindowDimensions();
  const chartWidth = width - SCREEN_PADDING - extraInset;

  useEffect(() => {
    if (!chartRef.current) return undefined;
    const chart = echarts.init(chartRef.current, null, {
      renderer: 'svg',
      width: chartWidth,
      height: CHART_HEIGHT,
    });

    const scores = points.map((point) => point.speechScore);
    const dataMin = Math.min(...scores);
    const dataMax = Math.max(...scores);
    const pad = Math.max(5, Math.round((dataMax - dataMin) * 0.3));
    const axisMin = Math.max(0, Math.floor((dataMin - pad) / 5) * 5);
    const axisMax = Math.min(100, Math.ceil((dataMax + pad) / 5) * 5);

    chart.setOption({
      grid: { left: 28, right: 32, top: 16, bottom: 28 },
      xAxis: {
        type: 'category',
        data: points.map((point) => formatShortDate(point.date)),
        axisLine: { lineStyle: { color: theme.colors.border } },
        axisLabel: { color: theme.colors.textSecondary, fontSize: 10 },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        min: axisMin,
        max: axisMax,
        axisLine: { show: false },
        splitLine: { lineStyle: { color: theme.colors.border } },
        axisLabel: { color: theme.colors.textSecondary, fontSize: 10 },
      },
      series: [
        {
          data: scores,
          type: 'line',
          symbol: 'circle',
          symbolSize: 6,
          lineStyle: { color: theme.colors.speech, width: 3 },
          itemStyle: { color: theme.colors.speech },
          endLabel: {
            show: true,
            formatter: '{c}',
            color: theme.colors.text,
            fontWeight: '700',
            fontSize: 13,
            distance: 8,
          },
        },
      ],
    });
    return () => chart.dispose();
  }, [points, chartWidth, theme]);

  return (
    <View style={{ width: chartWidth, height: CHART_HEIGHT }}>
      <SvgChart ref={chartRef} />
    </View>
  );
}
