import SvgChart, { SVGRenderer } from '@wuba/react-native-echarts/svgChart';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent, MarkAreaComponent } from 'echarts/components';
import { useEffect, useRef } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

echarts.use([SVGRenderer, LineChart, GridComponent, MarkAreaComponent]);

const CHART_HEIGHT = 160;
const SCREEN_PADDING = 48;

export function SwayTimelineChart({ history = [], extraInset = 0 }) {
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

    chart.setOption({
      grid: { left: 28, right: 12, top: 16, bottom: 20 },
      xAxis: {
        type: 'category',
        data: history.map((point) => `${Math.round(point.t / 1000)}s`),
        axisLine: { lineStyle: { color: theme.colors.border } },
        axisLabel: { color: theme.colors.textSecondary, fontSize: 9 },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        min: -10,
        max: 10,
        axisLine: { show: false },
        splitLine: { lineStyle: { color: theme.colors.border } },
        axisLabel: { color: theme.colors.textSecondary, fontSize: 10 },
      },
      series: [
        {
          name: 'X side to side',
          data: history.map((point) => point.x),
          type: 'line',
          symbol: 'none',
          lineStyle: { color: theme.colors.stability, width: 2 },
          markArea: {
            silent: true,
            itemStyle: { color: `${theme.colors.border}66` },
            data: [[{ yAxis: -5 }, { yAxis: 5 }]],
          },
        },
        {
          name: 'Y front to back',
          data: history.map((point) => point.y),
          type: 'line',
          symbol: 'none',
          lineStyle: { color: theme.colors.speech, width: 2 },
        },
      ],
    });
    return () => chart.dispose();
  }, [history, chartWidth, theme]);

  return (
    <View style={{ width: chartWidth }}>
      <View style={{ width: chartWidth, height: CHART_HEIGHT }}>
        <SvgChart ref={chartRef} />
      </View>
      <View style={styles.legendRow}>
        <View style={styles.legendItem}>
          <View style={[styles.swatch, { backgroundColor: theme.colors.stability }]} />
          <Text style={[styles.legendText, { color: theme.colors.textSecondary }]}>X · side to side (+ right)</Text>
        </View>
        <View style={styles.legendItem}>
          <View style={[styles.swatch, { backgroundColor: theme.colors.speech }]} />
          <Text style={[styles.legendText, { color: theme.colors.textSecondary }]}>Y · front to back (+ front)</Text>
        </View>
      </View>
      <Text style={[styles.legendText, { color: theme.colors.textSecondary }]}>Centre zone ±5 mm</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  legendRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 14,
    marginTop: 6,
  },
  legendItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  swatch: {
    width: 10,
    height: 10,
    borderRadius: 2,
  },
  legendText: {
    fontSize: 11,
  },
});
