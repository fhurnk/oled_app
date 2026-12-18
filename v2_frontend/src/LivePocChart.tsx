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
import { useLayoutEffect, useRef } from "react";

import type { IvlPoint, PocPoint } from "./api";
import { chartTheme } from "./design-system/chartTheme";

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

type ChartOption = ComposeOption<
  LineSeriesOption | GridComponentOption | LegendComponentOption | TooltipComponentOption
>;

type ChartPoint = Pick<PocPoint, "voltage_measured_V" | "current_mA" | "photodiode_uA">
  & Partial<Pick<IvlPoint, "current_density_mA_cm2" | "luminance_cd_m2" | "differential_voltage_V" | "conductance_mS" | "resistance_ohm">>;
export type IvChartMode = "currents" | "converted" | "conductance_mS" | "resistance_ohm";

function LivePocChart({ points, mode = "currents", sweepId }: {
  points: ChartPoint[]; mode?: IvChartMode; sweepId?: string;
}) {
  const previous = useRef<{ id?: string; mode: IvChartMode; count: number } | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const converted = mode === "converted";
  const differential = mode === "conductance_mS" || mode === "resistance_ohm";
  const label = mode === "conductance_mS" ? "dI/dV, мСм" : "dV/dI, Ом";
  const hasData = differential ? points.some((point) => point[mode] != null) : points.length > 0;

  useLayoutEffect(() => {
    if (!containerRef.current) {
      return;
    }
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    const resizeObserver = new ResizeObserver(() => chart.resize());
    resizeObserver.observe(containerRef.current);
    return () => {
      previous.current = null;
      resizeObserver.disconnect();
      chart.dispose();
    };
  }, []);

  useLayoutEffect(() => {
    if (!containerRef.current) {
      return;
    }
    const chart = echarts.getInstanceByDom(containerRef.current);
    if (!chart) {
      return;
    }
    const last = previous.current;
    const reset = !last || last.mode !== mode || last.id !== sweepId || points.length < last.count;
    // IVL snapshots only append points during a sweep. Ignore unchanged polls.
    if (sweepId != null && !reset && points.length === last.count) return;
    const option: ChartOption = {
      animation: sweepId == null,
      animationDuration: 0,
      animationDurationUpdate: reset ? 0 : 90,
      animationEasingUpdate: "linear",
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
          name: differential ? label : converted ? "J, мА/см²" : "I OLED, мА",
          nameTextStyle: { color: chartTheme.oled, fontSize: 9 },
          axisLabel: { color: chartTheme.axis, fontSize: 9 },
          splitLine: { lineStyle: { color: chartTheme.grid } }
        },
        {
          type: "value",
          show: !differential,
          name: converted ? "L, кд/м²" : "I PD, мкА",
          nameTextStyle: { color: chartTheme.photodiode, fontSize: 9 },
          axisLabel: { color: chartTheme.axis, fontSize: 9 },
          splitLine: { show: false }
        }
      ],
      series: differential ? [{
        name: label,
        type: "line",
        showSymbol: points.length < 3,
        symbolSize: 5,
        lineStyle: { width: 2 },
        data: points.map((point) => [
          point.differential_voltage_V ?? point.voltage_measured_V,
          point[mode] ?? "-",
        ]),
      }] : [
        {
          name: converted ? "Плотность тока" : "Ток OLED",
          type: "line",
          showSymbol: points.length < 3,
          symbolSize: 5,
          lineStyle: { width: 2 },
          data: points.map((point) => [
            point.voltage_measured_V, converted ? point.current_density_mA_cm2 ?? "-" : point.current_mA
          ])
        },
        {
          name: converted ? "Яркость" : "Фототок",
          type: "line",
          yAxisIndex: 1,
          showSymbol: points.length < 3,
          symbolSize: 5,
          lineStyle: { width: 2 },
          data: points.map((point) => [
            point.voltage_measured_V, converted ? point.luminance_cd_m2 ?? "-" : point.photodiode_uA
          ])
        }
      ]
    };
    chart.setOption(option, { notMerge: reset, lazyUpdate: sweepId == null });
    previous.current = { id: sweepId, mode, count: points.length };
  }, [points, mode, converted, differential, label, sweepId]);

  return (
    <div className="poc-chart-wrap">
      <div className="poc-chart" ref={containerRef} role="img" aria-label={differential ? label : converted ? "График плотности тока и яркости" : "График тока OLED и фототока"} />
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
