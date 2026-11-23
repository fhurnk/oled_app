import { LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
  type GridComponentOption,
  type LegendComponentOption,
  type TooltipComponentOption
} from "echarts/components";
import * as echarts from "echarts/core";
import type { ComposeOption } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import type { LineSeriesOption } from "echarts/charts";
import { useEffect, useRef } from "react";

import type { IvlPoint, PocPoint } from "./api";
import { chartTheme } from "./design-system/chartTheme";

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

type ChartOption = ComposeOption<
  LineSeriesOption | GridComponentOption | LegendComponentOption | TooltipComponentOption
>;

type ChartPoint = Pick<PocPoint, "voltage_measured_V" | "current_mA" | "photodiode_uA">
  & Partial<Pick<IvlPoint, "differential_voltage_V" | "conductance_mS" | "resistance_ohm">>;
export type IvChartMode = "currents" | "conductance_mS" | "resistance_ohm";

function LivePocChart({ points, mode = "currents" }: { points: ChartPoint[]; mode?: IvChartMode }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const differential = mode !== "currents";
  const label = mode === "conductance_mS" ? "dI/dV, мСм" : "dV/dI, Ом";
  const hasData = differential ? points.some((point) => point[mode] != null) : points.length > 0;

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    const resizeObserver = new ResizeObserver(() => chart.resize());
    resizeObserver.observe(containerRef.current);
    return () => {
      resizeObserver.disconnect();
      chart.dispose();
    };
  }, []);

  useEffect(() => {
    if (!containerRef.current) {
      return;
    }
    const chart = echarts.getInstanceByDom(containerRef.current);
    if (!chart) {
      return;
    }
    const option: ChartOption = {
      animationDuration: 180,
      color: [chartTheme.oled, chartTheme.photodiode],
      grid: { top: 42, right: 58, bottom: 42, left: 58 },
      legend: {
        top: 4,
        right: 8,
        itemWidth: 14,
        itemHeight: 7,
        textStyle: { color: chartTheme.axis, fontSize: 10 }
      },
      tooltip: {
        trigger: "axis",
        backgroundColor: chartTheme.tooltip,
        borderWidth: 0,
        textStyle: { color: chartTheme.tooltipText, fontSize: 11 }
      },
      xAxis: {
        type: "value",
        name: "U, В",
        nameTextStyle: { color: chartTheme.axis, fontSize: 10 },
        axisLabel: { color: chartTheme.axis, fontSize: 9 },
        splitLine: { lineStyle: { color: chartTheme.grid } }
      },
      yAxis: [
        {
          type: "value",
          name: differential ? label : "I OLED, мА",
          nameTextStyle: { color: chartTheme.oled, fontSize: 9 },
          axisLabel: { color: chartTheme.axis, fontSize: 9 },
          splitLine: { lineStyle: { color: chartTheme.grid } }
        },
        {
          type: "value",
          show: !differential,
          name: "I PD, мкА",
          nameTextStyle: { color: chartTheme.photodiode, fontSize: 9 },
          axisLabel: { color: chartTheme.axis, fontSize: 9 },
          splitLine: { show: false }
        }
      ],
      series: differential ? [{
        name: label,
        type: "line",
        showSymbol: points.length < 45,
        symbolSize: 5,
        lineStyle: { width: 2 },
        data: points.map((point) => [
          point.differential_voltage_V ?? point.voltage_measured_V,
          point[mode] ?? "-",
        ]),
      }] : [
        {
          name: "Ток OLED",
          type: "line",
          showSymbol: points.length < 45,
          symbolSize: 5,
          smooth: 0.18,
          lineStyle: { width: 2 },
          data: points.map((point) => [point.voltage_measured_V, point.current_mA])
        },
        {
          name: "Фототок",
          type: "line",
          yAxisIndex: 1,
          showSymbol: points.length < 45,
          symbolSize: 5,
          smooth: 0.18,
          lineStyle: { width: 2 },
          data: points.map((point) => [point.voltage_measured_V, point.photodiode_uA])
        }
      ]
    };
    chart.setOption(option, { notMerge: true });
  }, [points, mode, differential, label]);

  return (
    <div className="poc-chart-wrap">
      <div className="poc-chart" ref={containerRef} role="img" aria-label={differential ? label : "График тока OLED и фототока"} />
      {!hasData && (
        <div className="poc-chart__empty">
          <span>⌁</span>
          <strong>Ожидание данных</strong>
          <p>{differential ? "Для расчёта нужны две точки с различимым изменением сигнала." : "Точки появятся во время измерения."}</p>
        </div>
      )}
    </div>
  );
}

export default LivePocChart;
