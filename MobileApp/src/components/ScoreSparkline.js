import SvgChart, { SVGRenderer } from '@wuba/react-native-echarts/svgChart';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { useEffect, useRef } from 'react';
import { View } from 'react-native';

echarts.use([SVGRenderer, LineChart]);

const HEIGHT = 40;

export function ScoreSparkline({ points, color, width }) {
  const chartRef = useRef(null);

  useEffect(() => {
    if (!chartRef.current || !width) return undefined;
    const chart = echarts.init(chartRef.current, null, { renderer: 'svg', width, height: HEIGHT });
    chart.setOption({
      grid: { left: 2, right: 2, top: 4, bottom: 4 },
      xAxis: { type: 'category', show: false, data: points.map((_, index) => index) },
      yAxis: { type: 'value', show: false, scale: true },
      series: [
        {
          data: points,
          type: 'line',
          smooth: true,
          symbol: 'none',
          lineStyle: { color, width: 2 },
        },
      ],
    });
    return () => chart.dispose();
  }, [points, color, width]);

  if (!width) return null;
  return (
    <View style={{ width, height: HEIGHT }}>
      <SvgChart ref={chartRef} />
    </View>
  );
}
