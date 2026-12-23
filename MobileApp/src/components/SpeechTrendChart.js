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

  const widthReady = Number.isFinite(chartWidth) && chartWidth > 0;

  useEffect(() => {
    if (!chartRef.current || !widthReady) return undefined;
    const chart = echarts.init(chartRef.current, null, {
      renderer: 'svg',
      width: chartWidth,
      height: CHART_HEIGHT,
    });

    // Anything that is not a real number becomes null. A NaN reaching the SVG
    // renderer is not drawn as a gap, it is written into a coordinate and the
    // native parser then rejects the whole element.
    const num = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);
    const speechScores = points.map((point) => num(point.speechScore));
    const stabilityScores = points.map((point) => num(point.stabilityScore));
    const known = [...speechScores, ...stabilityScores].filter((score) => score != null);
    const dataMin = known.length ? Math.min(...known) : 0;
    const dataMax = known.length ? Math.max(...known) : 100;
    const pad = Math.max(5, Math.round((dataMax - dataMin) * 0.3));
    let axisMin = Math.max(0, Math.floor((dataMin - pad) / 5) * 5);
    let axisMax = Math.min(100, Math.ceil((dataMax + pad) / 5) * 5);
    if (!Number.isFinite(axisMin) || !Number.isFinite(axisMax) || axisMax <= axisMin) {
      axisMin = 0;
      axisMax = 100;
    }

    function line(data, color) {
      // The end label prints the series' last value. When that value is null
      // (a session scored on one measure but not the other) the formatter has
      // nothing to print and the renderer is handed NaN, so hide it instead.
      const lastValue = data.length ? data[data.length - 1] : null;
      return {
        data,
        type: 'line',
        symbol: 'circle',
        symbolSize: 6,
        connectNulls: false,
        lineStyle: { color, width: 3 },
        itemStyle: { color },
        endLabel: {
          show: lastValue != null,
          formatter: '{c}',
          color: theme.colors.text,
          fontWeight: '700',
          fontSize: 13,
          distance: 8,
        },
      };
    }

    chart.setOption({
      grid: { left: 28, right: 32, top: 16, bottom: 28 },
      xAxis: {
        type: 'category',
        // formatShortDate returns null for a missing date, and the device's
        // date support varies; a category must be a string either way.
        data: points.map((point) => String(formatShortDate(point.date) ?? '')),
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
        line(speechScores, theme.colors.speech),
        ...(known.length && stabilityScores.some((score) => score != null)
          ? [line(stabilityScores, theme.colors.stability)]
          : []),
      ],
    });
    return () => chart.dispose();
  }, [points, chartWidth, widthReady, theme]);

  if (!widthReady) return null;

  return (
    <View style={{ width: chartWidth, height: CHART_HEIGHT }}>
      <SvgChart ref={chartRef} />
    </View>
  );
}
