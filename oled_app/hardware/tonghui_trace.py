"""Keep a bounded SCPI trace for a failed TH1992 measurement run."""

from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from time import monotonic
from traceback import format_exc


_active_trace = ContextVar("tonghui_trace", default=None)


def trace_tonghui(message):
    active = _active_trace.get()
    if active is not None:
        started, events = active
        events.append(f"{monotonic() - started:10.3f} s  {message[:400]}")


@contextmanager
def keep_tonghui_trace_on_failure(raw_path, details, log):
    events = deque(maxlen=400)
    token = _active_trace.set((monotonic(), events))
    header = f"TH1992 IVL  {datetime.now().astimezone().isoformat(timespec='seconds')}\n{details}"
    try:
        yield
    except Exception:
        failure = format_exc(limit=12)
        try:
            from serial.tools import list_ports

            ports = ", ".join(port.device for port in list_ports.comports()) or "(none)"
        except Exception as exc:
            ports = f"lookup failed: {exc}"
        path = raw_path.with_suffix(".th1992.log")
        try:
            path.write_text(
                f"{header}\n\nRecent commands and replies\n" + "\n".join(events)
                + f"\n\nCOM ports after recovery: {ports}\n\n{failure}",
                encoding="utf-8",
            )
        except OSError as exc:
            log(f"Не удалось сохранить диагностику TH1992: {exc}")
        else:
            log(f"Диагностика TH1992: {path}")
        raise
    finally:
        _active_trace.reset(token)
