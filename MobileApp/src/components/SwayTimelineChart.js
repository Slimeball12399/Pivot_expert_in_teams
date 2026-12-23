import SvgChart, { SVGRenderer } from '@wuba/react-native-echarts/svgChart';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent, MarkAreaComponent } from 'echarts/components';
import { useEffect, useRef } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';

echarts.use([SVGRenderer, LineChart, GridComponent, MarkAreaComponent]);

const CHART_HEIGHT = 160;
// The board sends about 22 samples a second. Redrawing that often drives the
// SVG renderer's own state far harder than the eye can follow, so the chart is
// repainted on a timer that reads whatever the latest points are.
const CHART_UPDATE_MS = 100;
const SCREEN_PADDING = 48;

// The centre zone the server treats as "centred" 
const CENTRE_ZONE_MM = 5;
// The y-axis never shrinks below this
const MIN_AXIS_MM = 10;

function axisBound(history) {
  const peak = history.reduce(
    (most, point) => Math.max(most, Math.abs(point.x ?? 0), Math.abs(point.y ?? 0)), 0);
  return Math.max(MIN_AXIS_MM, Math.ceil(peak / 10) * 10);
}

// Everything that only changes with the theme or the size.
function baseOption(theme) {
  return {
    grid: { left: 28, right: 12, top: 16, bottom: 20 },
    xAxis: {
      type: 'category',
      data: [],
      axisLine: { lineStyle: { color: theme.colors.border } },
      axisLabel: { color: theme.colors.textSecondary, fontSize: 9 },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      min: -MIN_AXIS_MM,
      max: MIN_AXIS_MM,
      axisLine: { show: false },
      splitLine: { lineStyle: { color: theme.colors.border } },
      axisLabel: { color: theme.colors.textSecondary, fontSize: 10 },
    },
    series: [
      {
        name: 'X side to side',
        data: [],
        type: 'line',
        symbol: 'none',
        lineStyle: { color: theme.colors.stability, width: 2 },
        markArea: {
          silent: true,
          itemStyle: { color: `${theme.colors.border}66` },
          data: [[{ yAxis: -CENTRE_ZONE_MM }, { yAxis: CENTRE_ZONE_MM }]],
        },
      },
      {
        name: 'Y front to back',
        data: [],
        type: 'line',
        symbol: 'none',
        lineStyle: { color: theme.colors.speech, width: 2 },
      },
    ],
  };
}

// Only the parts that change as samples arrive.
function dataOption(history) {
  const bound = axisBound(history);
  return {
    xAxis: { data: history.map((point) => `${Math.round(point.t / 1000)}s`) },
    yAxis: { min: -bound, max: bound },
    series: [
      { data: history.map((point) => point.x) },
      { data: history.map((point) => point.y) },
    ],
  };
}

export function SwayTimelineChart({ history = [], extraInset = 0 }) {
  const { theme } = useTheme();
  const chartRef = useRef(null);
  const instanceRef = useRef(null);
  const historyRef = useRef(history);
  // What the chart is currently showing, so the timer can skip a repaint when
  // nothing new has arrived.
  const appliedRef = useRef(null);
  const { width } = useWindowDimensions();
  const chartWidth = width - SCREEN_PADDING - extraInset;
  useEffect(() => {
    if (!chartRef.current) return undefined;
    const chart = echarts.init(chartRef.current, null, {
      renderer: 'svg',
      width: chartWidth,
      height: CHART_HEIGHT,
    });
    instanceRef.current = chart;
    chart.setOption(baseOption(theme));
    chart.setOption(dataOption(historyRef.current));
    appliedRef.current = historyRef.current;
    return () => {
      chart.dispose();
      instanceRef.current = null;
    };
  }, [chartWidth, theme]);

  // Keep the latest points to hand without touching the chart; a theme or size
  // change redraws from here, and so does the repaint timer below.
  useEffect(() => {
    historyRef.current = history;
  }, [history]);

  // Repaint at a steady rate rather than once per sample.
  useEffect(() => {
    const id = setInterval(() => {
      const chart = instanceRef.current;
      const points = historyRef.current;
      if (!chart || points === appliedRef.current) return;
      appliedRef.current = points;
      chart.setOption(dataOption(points), { lazyUpdate: true });
    }, CHART_UPDATE_MS);
    return () => clearInterval(id);
  }, []);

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
