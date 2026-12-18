import { decimalValue } from "./decimal";
import { useEffect, useLayoutEffect, useState } from "react";
import { IvlPlayback } from "./ivlPlayback";
import { cancelGuidedCamera, continueGuidedCamera, fetchGuidedCameraState, finishGuidedCamera, prepareGuidedCamera, fetchIvlState, preflightIvl, startIvl, stopIvl, fetchSeriesState, decideIvlOpening, decideIvlQueue, retryIvlCycle, type ActiveSeries, type GuidedCameraState, type IvlTarget, type IvlState, type IvlPreflight } from "./api";
import { Button, Dialog, Notice, Panel } from "./design-system/components";
import GuidedCameraPanel from "./GuidedCameraPanel";
import LivePocChart, { type IvChartMode } from "./LivePocChart";

const fields: [string, string][] = [
  ["sweep_start", "Начало, В"], ["sweep_end", "Конец, В"],
["sweep_increment", "Шаг, В"], ["sweep_time_per_point", "Выдержка перед считыванием, с"],
  ["current_limit_mA", "Лимит тока, мА"], ["pixel_area_mm2", "Площадь, мм²"],
  ["photodiode_threshold_uA", "Рабочий фототок, мкА"],
  ["working_confirmation_points", "Следующих точек WORKING"],
  ["opening_photodiode_threshold_uA", "Фототок открытия, мкА"],
  ["opening_confirmation_points", "Следующих точек открытия"],
  ["num_cycles", "Циклов"], ["delay_between_cycles", "Пауза между циклами, с"],
  ["burned_confirmation_cycles", "Подтверждений пробоя"],
  ["burnout_current_threshold_mA", "Порог пробоя, мА"]
];
const labels: Record<string, string> = {idle: "Ожидание", running: "Измерение",
  processing: "Обработка Excel", stop_requested: "Остановка", stopped: "Остановлено",
  completed: "Завершено", failed: "Ошибка", awaiting_opening: "Нужно напряжение открытия",
  awaiting_queue_decision: "Ожидание оператора", awaiting_cycle_retry: "Сбой связи с TH1992"};

function IvlChart({ state, mode }: { state: IvlState; mode: IvChartMode }) {
  const [playback] = useState(() => new IvlPlayback());
  const [shown, setShown] = useState(state.points.length);
  const sweepId = [state.run_id, state.pixel_id, state.raw_file, state.cycle].join("|");
  const total = state.points.length;
  useLayoutEffect(() => () => playback.cancel(), [playback]);
  useLayoutEffect(() => {
    playback.update(sweepId, total, setShown);
  }, [playback, sweepId, total]);
  return <LivePocChart points={state.points.slice(0, shown)} mode={mode} sweepId={sweepId} />;
}

export default function IvlWorkspace({initialTarget = null, guidedCamera = false}: {initialTarget?: IvlTarget | null; guidedCamera?: boolean}) {
  const [target, setTarget] = useState<IvlTarget | null>(initialTarget);
  const [seriesMode, setSeriesMode] = useState(false);
  const [skipNonworking, setSkipNonworking] = useState(false);
  const [series, setSeries] = useState<ActiveSeries | null>(null);
  const [opening, setOpening] = useState("");
  const [state, setState] = useState<IvlState | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [preflight, setPreflight] = useState<IvlPreflight | null>(null);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [guided, setGuided] = useState<GuidedCameraState | null>(null);

  useEffect(() => {
    let disposed = false;
    let timer = 0;
    let initialized = false;
    async function poll() {
      let interval = 500;
      try {
        const next = await fetchIvlState();
        if (!disposed) {
          setState(next); setConnected(true);
          if (next.status === "running") interval = 100;
          if (!initialized) {
            const initial = await preflightIvl({});
            if (disposed) return;
            setValues(Object.fromEntries(Object.entries(initial.params).map(([k, v]) => [k, String(next.params?.[k] ?? v)])));
            if (next.active) { setTarget(next.target ?? null); setSeriesMode(Boolean(next.queue)); }
            initialized = true;
          }
        }
      } catch {
        if (!disposed) setConnected(false);
      } finally {
        if (!disposed) timer = window.setTimeout(poll, interval);
      }
    }
    void poll();
    void fetchSeriesState().then((current) => { if (!disposed) setSeries(current.active); })
      .catch((reason) => { if (!disposed) setError(String(reason)); });
    return () => { disposed = true; window.clearTimeout(timer); };
  }, []);

  useEffect(() => {
    let disposed = false, timer = 0;
    async function pollGuided() {
      try {
        const next = await fetchGuidedCameraState();
        if (!disposed) setGuided(next);
      } catch { /* main connection warning already covers backend loss */ }
      finally { if (!disposed) timer = window.setTimeout(pollGuided, 500); }
    }
    void pollGuided();
    return () => { disposed = true; window.clearTimeout(timer); };
  }, []);

  useEffect(() => {
    if (!state || state.active || !["completed", "stopped", "failed"].includes(state.status)) return;
    void fetchSeriesState().then((current) => setSeries(current.active)).catch(() => undefined);
  }, [state?.status, state?.active]);

  async function action(kind: "check" | "start" | "stop" | "retry" | "cycle_retry" | "opening" | "skip_opening" | "queue_retry" | "queue_skip" | "queue_continue") {
    setBusy(true); setError("");
    try {
      if ((kind === "opening" || kind === "skip_opening") && state?.decision && state.run_id) {
        if (kind === "opening" && (!opening.trim() || !Number.isFinite(decimalValue(opening)))) throw new Error("Введите напряжение открытия.");
        setState(await decideIvlOpening(state.run_id, state.decision.id, kind === "opening" ? decimalValue(opening) : null));
        setOpening("");
      }
      else if (kind.startsWith("queue_") && state?.decision && state.run_id) {
        const queueAction = kind === "queue_retry" ? "retry" : kind === "queue_skip" ? "skip_substrate" : "continue";
        setState(await decideIvlQueue(state.run_id, state.decision.id, queueAction));
      }
      else if (kind === "cycle_retry" && state?.decision && state.run_id) {
        setState(await retryIvlCycle(state.run_id, state.decision.id));
      }
      else if (kind === "retry" && state?.params) {
        setTarget(state.target ?? null);
        setState(await startIvl({...state.params, target: state.target ?? null}));
        setPreflight(null);
      }
      else if (kind === "stop") setState(await stopIvl());
      else if (kind === "start" && preflight) {
        const queue = preflight.queue ? {series_path: preflight.queue.series_path, start_pixel: preflight.queue.start_pixel, skip_nonworking: preflight.queue.skip_nonworking} : null;
        const measurement = {...preflight.params, target: preflight.target, queue};
        if (guidedCamera) setGuided(await prepareGuidedCamera("ivl", measurement, false));
        else setState(await startIvl(measurement));
        setPreflight(null);
      }
      else {
        setPreflight(null);
        if (Object.values(values).some((value) => !value.trim() || !Number.isFinite(decimalValue(value)))) throw new Error("Заполните все поля числами.");
        if (seriesMode && !target) throw new Error("Для очереди выберите стартовый пиксель серии.");
        const queue = seriesMode && target ? {series_path: target.series_path, start_pixel: target.pixel_id, skip_nonworking: skipNonworking} : null;
        setPreflight(await preflightIvl({...Object.fromEntries(Object.entries(values).map(([k, v]) => [k, decimalValue(v)])), target: seriesMode ? null : target, queue}));
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  async function guidedAction(kind: "continue" | "photo" | "skip" | "cancel") {
    setBusy(true); setError("");
    try {
      setGuided(kind === "continue" ? await continueGuidedCamera()
        : kind === "photo" ? await finishGuidedCamera(true)
        : kind === "skip" ? await finishGuidedCamera(false)
        : await cancelGuidedCamera());
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  const guidedActive = Boolean(guided?.active);
  const [chartMode, setChartMode] = useState<IvChartMode>("currents");
  const points = state?.points ?? [];
  const pointInterval = points[points.length - 1]?.point_interval_s;
  const failedCycle = state?.status === "awaiting_cycle_retry" && state.decision?.kind === "cycle_retry" ? state.decision : null;

  return <section className="ivl-workspace">
    {guidedCamera && <Notice tone="warning" title="Измерение с камерой">После проверки параметров кнопка запуска сначала сделает фото. Само измерение начнётся только после вашего подтверждения и будет записано на видео.</Notice>}
    {!connected && <Notice tone="warning" title="Соединение восстанавливается">Состояние операции будет получено с сервера. Измерение продолжает выполняться при уходе с экрана.</Notice>}
    {error && <Notice tone="danger" title="Не удалось выполнить действие">{error}</Notice>}
    <Panel>
      <h2>Параметры ВАЯХ</h2>
      <label>Режим <select disabled={busy || Boolean(state?.active) || guidedActive || !series || guidedCamera} value={seriesMode ? "series" : "single"} onChange={(event) => {
        const enabled = event.target.value === "series";
        setSeriesMode(enabled);
        if (enabled && !target && series?.pixels[0]) setTarget({series_path: series.path, pixel_id: series.pixels[0].pixel_id});
        setPreflight(null);
      }}>
        <option value="single">Один пиксель или отдельный запуск</option>
        <option value="series">Вся серия последовательно</option>
      </select></label>
      <label>{seriesMode ? "Стартовый пиксель" : "Пиксель"} <select disabled={busy || Boolean(state?.active) || guidedActive || guidedCamera} value={target?.pixel_id ?? ""} onChange={(event) => {
        setTarget(event.target.value && series ? {series_path: series.path, pixel_id: event.target.value} : null); setPreflight(null);
      }}>
        {!seriesMode && <option value="">Отдельный запуск</option>}
        {series?.pixels.map((pixel) => <option key={pixel.pixel_id} value={pixel.pixel_id}>{pixel.pixel_id} · {pixel.status}</option>)}
      </select></label>
      {seriesMode && <label className="ivl-checkbox"><input disabled={busy || Boolean(state?.active)} type="checkbox" checked={skipNonworking} onChange={(event) => { setSkipNonworking(event.target.checked); setPreflight(null); }} />Пропускать пиксели со статусом NONWORKING или BURNED</label>}
      {target && <p>Серия: {target.series_path}</p>}
      {!series && <p>Чтобы выбрать пиксель серии, откройте её в разделе «Серия».</p>}
      <fieldset className="ivl-fields" disabled={busy || Boolean(state?.active) || guidedActive}>
        {fields.filter(([key]) => key in values).map(([key, label]) => <label key={key}>{label}<input {...(key.endsWith("_points") || key.endsWith("_cycles") ? {type: "number", step: 1} : {type: "text", inputMode: "decimal" as const})} value={state?.active && state.params ? String(state.params[key]) : values[key] ?? ""} onChange={(event) => { setValues({...values, [key]: event.target.value}); setPreflight(null); }} /></label>)}
      </fieldset>
      <div className="ivl-actions">
        <Button disabled={busy || !connected || !Object.keys(values).length || state?.active || guidedActive} onClick={() => void action("check")}>Проверить параметры</Button>
        <Button variant="primary" disabled={busy || !connected || !preflight || state?.active || guidedActive} onClick={() => void action("start")}>{guidedCamera ? "Сделать фото до измерения" : "Начать ВАЯХ"}</Button>
        <Button variant="danger" disabled={busy || !connected || !state?.active || state.status === "processing"} onClick={() => void action("stop")}>Остановить</Button>
      </div>
      {preflight && <p>{preflight.note}<br />Папка результатов: {preflight.output_root}<br />{preflight.queue ? `Кандидатов от стартового пикселя: ${preflight.queue.candidate_count}; автопропуск: ${preflight.queue.skipped_pixels.length}. Калибровка определяется отдельно для каждого пикселя.` : `Коэффициент светимости: ${preflight.luminance_coefficient}. Спектральная калибровка: ${preflight.spectral_calibration ? "применяется" : "нет"}.`}</p>}
    </Panel>
    {guided && (guidedCamera || guided.station === "ivl") && guided.status !== "idle" && <GuidedCameraPanel state={guided} busy={busy} onContinue={() => void guidedAction("continue")} onFinish={(takePhoto) => void guidedAction(takePhoto ? "photo" : "skip")} onCancel={() => void guidedAction("cancel")} />}
    {state?.decision?.kind === "opening_voltage" && <Panel>
      <h2>Напряжение открытия · {state.pixel_id}</h2>
      <p>{state.decision.message} Выходы SMU отключены; значение сохраняется в журнале.</p>
      <label>Напряжение открытия, В <input type="text" inputMode="decimal" value={opening} onChange={(event) => setOpening(event.target.value)} /></label>
      <div className="ivl-actions">
        <Button disabled={busy || !connected} variant="primary" onClick={() => void action("opening")}>Сохранить напряжение</Button>
        <Button disabled={busy || !connected} onClick={() => void action("skip_opening")}>Сохранить без значения</Button>
        <Button disabled={busy || !connected} variant="danger" onClick={() => void action("stop")}>Завершить без журнала</Button>
      </div>
    </Panel>}
    {state?.decision?.kind === "queue_no_contact" && <Panel>
      <h2>Нет контакта · {state.decision.pixel_id}</h2>
      <p>{state.decision.message} Выходы SMU уже отключены, результат NO_CONTACT записан в журнал.</p>
      <div className="ivl-actions">
        <Button disabled={busy || !connected} variant="primary" onClick={() => void action("queue_retry")}>Повторить этот пиксель</Button>
        <Button disabled={busy || !connected} onClick={() => void action("queue_skip")}>Следующая подложка</Button>
        <Button disabled={busy || !connected} onClick={() => void action("queue_continue")}>Продолжить очередь</Button>
        <Button disabled={busy || !connected} variant="danger" onClick={() => void action("stop")}>Остановить серию</Button>
      </div>
    </Panel>}
    {state?.decision?.kind === "queue_next_pixel" && <Dialog open title={"Следующий пиксель · " + state.decision.pixel_id}
      onClose={() => { if (!busy && connected) void action("stop"); }}
      footer={<>
        <Button disabled={busy || !connected} onClick={() => void action("stop")}>Завершить серию</Button>
        <Button disabled={busy || !connected} variant="primary" onClick={() => void action("queue_continue")}>Измерить {state.decision.pixel_id}</Button>
      </>}>
      <p>{state.decision.message}</p>
      <p>Оба выхода отключены. Результат сохранён в журнале.</p>
    </Dialog>}
    {failedCycle && <Dialog open title="Сбой связи с TH1992"
      onClose={() => { if (!busy && connected) void action("stop"); }}
      footer={<>
        <Button disabled={busy || !connected} onClick={() => void action("stop")}>Остановить промер</Button>
        <Button disabled={busy || !connected} variant="primary" onClick={() => void action("cycle_retry")}>Повторить цикл {failedCycle.cycle}</Button>
      </>}>
      <p>{failedCycle.pixel_id} · цикл {failedCycle.cycle}. Оба выхода отключены.</p>
      <p>{failedCycle.message}</p>
      <p>Повтор начнётся с первой точки этого цикла. Завершённые циклы сохранятся.</p>
    </Dialog>}
    <Panel>
      <h2>{labels[state?.status ?? "idle"]}{state?.pixel_id ? ` · ${state.pixel_id}` : ""} · {state?.pixel_id ? "Точек на пикселе" : "Точек"}: {state?.point_count ?? 0}</h2>
      <p>На графике цикл {state?.cycle ?? 1}. Всего завершённых циклов: {state?.result?.cycles ?? "—"}.</p>
      {state?.queue && <div className="ivl-queue-progress">
        <strong>Очередь серии: {state.queue.completed} завершено · {state.queue.remaining} осталось · {state.queue.attempts} попыток</strong>
        <span>Старт: {state.queue.start_pixel}. Автопропуск: {state.queue.skip_nonworking ? "включён" : "выключен"}. Пропущено: {state.queue.skipped_pixels.length}.</span>
      </div>}
      {state?.params && state.active && <p>Активный цикл: {state.params.sweep_start}–{state.params.sweep_end} В, шаг {state.params.sweep_increment} В, лимит {state.params.current_limit_mA} мА.</p>}
      <label>График <select value={chartMode} onChange={(event) => setChartMode(event.currentTarget.value as IvChartMode)}>
        <option value="currents">Ток OLED и фототок</option>
        <option value="converted">Плотность тока и яркость (J / L)</option>
        <option value="conductance_mS">dI/dV, мСм</option>
        <option value="resistance_ohm">dV/dI, Ом</option>
      </select></label>
      {state && <IvlChart state={state} mode={chartMode} />}
      {chartMode === "resistance_ohm" && <p>На участке малых напряжений, до открытия OLED, dV/dI позволяет оценить шунтирующее сопротивление.</p>}
      {(state?.instrument || pointInterval != null) && <p>{state?.instrument}{pointInterval != null && ` · Между последними точками ${pointInterval.toFixed(3)} с`}</p>}
      <p>{state?.message}</p>
      {state?.error && <Notice tone="danger" title="Ошибка измерения">{state.error}</Notice>}
      {state?.safe_shutdown_confirmed === true && <p>Отключение выходов SMU подтверждено.</p>}
      {state?.safe_shutdown_confirmed === false && <Notice tone="danger" title="Отключение не подтверждено">Проверьте диагностику SMU.</Notice>}
      {state?.result && <p>Статус пикселя: {state.result.status}. {state.result.ivl_diagnosis}. Открытие: {state.result.opening_voltage?.toFixed(3) ?? "не определено"} В.{state.result.current_limit_reached && " Достигнут лимит тока."}<br />Excel: {state.result.file}</p>}
      {state?.result && <p>{state.result.journaled ? "Результат записан в журнал серии." : "Результат в журнал не записан."}</p>}
      {state?.status === "completed" && !state.queue && state.result?.status === "NO_CONTACT" && <Notice tone="warning" title="Нет контакта">
        Проверьте контакт выбранной подложки. Повторный запуск измерит тот же пиксель и добавит новую запись.
        <Button disabled={busy || !connected} onClick={() => void action("retry")}>Повторить этот пиксель</Button>
      </Notice>}
      {state?.raw_file && <p>Raw CSV: {state.raw_file}</p>}
    </Panel>
  </section>;
}
