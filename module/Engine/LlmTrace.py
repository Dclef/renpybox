"""进程内 LLM 调用追踪。

环形缓冲只留最近若干条，供界面和 `/api/system/llm-traces` 回看。
思考过程写入日志时不隐藏；超长只截断日志行，并标明全文还在 trace 详情里。
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from base.AppPaths import get_app_paths
from base.LogManager import LogManager


CHUNK_PREVIEW_BYTES = 32 * 1024
THINK_BYTES = 64 * 1024
RESPONSE_BYTES = 32 * 1024
DEFAULT_CAPACITY = 200
DEFAULT_THINK_LOG_CHARS = 2000
DEFAULT_TRANSLATE_PREVIEW_BYTES = 8 * 1024
DEFAULT_SAVE_FULL_KEEP_DAYS = 7
CONTEXT_LENGTH_REASON = "context_length_exceeded"
_DATE_DIR = re.compile(r"\d{4}-\d{2}-\d{2}")
_SAFE_ID = re.compile(r"[^A-Za-z0-9_-]")
_VALID_STATUS = {"running", "ok", "warning", "error"}
_SECRET_PATTERNS = (
    (re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-+/=]{12,}"), r"\1***"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "sk-***"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"), "AIza***"),
    (re.compile(r"""(?i)\b(api[_-]?key|x-api-key)(["']?\s*[:=]\s*["']?)[A-Za-z0-9._\-]{12,}"""), r"\1\2***"),
)


def redact_secrets(text: str) -> str:
    """对日志中可能混入的密钥/令牌做轻量脱敏。"""
    if not text:
        return ""
    masked = text
    for pattern, replacement in _SECRET_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked


def clip_utf8(text: str, limit: int) -> str:
    """按 UTF-8 字节上限截断，不把多字节字符切成半个。"""

    if limit <= 0 or not text:
        return ""
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= limit:
        return text
    clipped = raw[:limit]
    while clipped:
        try:
            return clipped.decode("utf-8")
        except UnicodeDecodeError:
            clipped = clipped[:-1]
    return ""


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _optional_http_status(value: Any) -> int | None:
    status = _optional_int(value)
    if status is None or status < 100 or status > 599:
        return None
    return status


def _attempt_number(value: Any, default: int = 1) -> int:
    number = _optional_int(value)
    if number is None or number < 1:
        return default
    return number


_UNSET = object()


def _norm_filter(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _positive_int(config: Any, name: str, default: int) -> int:
    if config is None or not hasattr(config, name):
        return default
    try:
        value = int(getattr(config, name))
    except (TypeError, ValueError):
        return default
    if value <= 0:
        return default
    return value


def _think_log_chars(config: Any) -> int:
    if config is None or not hasattr(config, "llm_trace_log_think_chars"):
        return DEFAULT_THINK_LOG_CHARS
    try:
        value = int(getattr(config, "llm_trace_log_think_chars"))
    except (TypeError, ValueError):
        return DEFAULT_THINK_LOG_CHARS
    if value < 0:
        return DEFAULT_THINK_LOG_CHARS
    return value


def _save_full_enabled(config: Any) -> bool:
    return bool(getattr(config, "llm_trace_save_full", False))


def _save_full_keep_days(config: Any) -> int:
    if config is None or not hasattr(config, "llm_trace_save_full_keep_days"):
        return DEFAULT_SAVE_FULL_KEEP_DAYS
    try:
        value = int(getattr(config, "llm_trace_save_full_keep_days"))
    except (TypeError, ValueError):
        return DEFAULT_SAVE_FULL_KEEP_DAYS
    if value < 0:
        return DEFAULT_SAVE_FULL_KEEP_DAYS
    return value


def translate_preview_bytes(config: Any = None) -> int:
    return _positive_int(config, "llm_trace_translate_preview_bytes", DEFAULT_TRANSLATE_PREVIEW_BYTES)


def _is_context_length_reason(*parts: Any) -> bool:
    blob = " ".join(str(part or "") for part in parts).casefold()
    if not blob:
        return False
    return (
        CONTEXT_LENGTH_REASON in blob
        or "batch_exceeds_context_window" in blob
        or "maximum context length" in blob
        or "context window" in blob
    )


def _log(level: str, message: str) -> None:
    """写入日志文件，不走控制台渲染。

    日志窗口读的是文件。控制台 Rich 渲染偏慢，而测试会把 ``time.sleep``
    换成计数器；请求返回前若卡住，后台 drain 线程会把 0.005 秒的心跳算进去。
    """

    try:
        logger = LogManager.get()
        method = getattr(logger, level, None)
        if not callable(method):
            return
        try:
            method(message, console=False)
        except TypeError:
            method(message)
    except Exception:
        return


def _format_think(think: str, limit: int) -> str:
    """limit 为 0 时整段输出；否则只打前 limit 个字，并标明总长度。"""

    if not think:
        return ""
    total = len(think)
    if limit == 0 or total <= limit:
        return think
    return f"{think[:limit]}...(共 {total} 字，完整见 trace 详情)"


def _merge_reasons(existing: str, extras: list[str]) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    seeds = [part.strip() for part in str(existing or "").split(";")]
    seeds.extend(extras)
    for part in seeds:
        text = " ".join(str(part or "").split())
        if not text or text in seen:
            continue
        seen.add(text)
        parts.append(text)
    return "; ".join(parts)[:1000]


def _format_warn(trace_id: str, reason: str, response_text: str, think: str) -> str:
    response_head = redact_secrets(response_text[:300])
    think_tail = redact_secrets(think[-300:]) if think else ""
    safe_reason = redact_secrets(reason)
    return (
        f"[LLM][WARN] id={trace_id} reason={safe_reason}\n"
        f"返回: {response_head}\n"
        f"思考末尾: {think_tail}"
    )


@dataclass
class LlmTraceRecord:
    """一次模型调用在内存里保留的字段。大文本按字节上限截断。"""

    trace_id: str
    caller: str
    label: str = ""
    model: str = ""
    status: str = "running"
    started_at: str = ""
    elapsed_s: float = 0.0
    input_items: int = 0
    input_bytes: int = 0
    sources: list[str] = field(default_factory=list)
    chunk_preview: str = ""
    think: str = ""
    response_text: str = ""
    output_count: int = 0
    finish_reason: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    warning_reason: str = ""
    error_message: str = ""
    ttft_ms: float | None = None
    http_status: int | None = None
    attempt: int = 1
    started_perf: float = field(default=0.0, compare=False, repr=False)

    def to_summary(self) -> dict[str, Any]:
        """列表接口用的短字段，不含 chunk / think / 返回正文。"""

        return {
            "trace_id": self.trace_id,
            "caller": self.caller,
            "label": self.label,
            "model": self.model,
            "status": self.status,
            "started_at": self.started_at,
            "elapsed_s": self.elapsed_s,
            "input_items": self.input_items,
            "input_bytes": self.input_bytes,
            "sources": list(self.sources),
            "output_count": self.output_count,
            "finish_reason": self.finish_reason,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "warning_reason": self.warning_reason,
            "error_message": self.error_message,
            "has_think": bool(self.think),
            "think_chars": len(self.think),
            "ttft_ms": self.ttft_ms,
            "http_status": self.http_status,
            "attempt": self.attempt,
        }

    def to_detail(self) -> dict[str, Any]:
        """单条详情：摘要加上输入预览、思考和返回正文。"""

        detail = self.to_summary()
        detail.update({
            "chunk_preview": self.chunk_preview,
            "think": self.think,
            "response_text": self.response_text,
        })
        return detail


def _copy(record: LlmTraceRecord) -> LlmTraceRecord:
    return replace(record, sources=list(record.sources))


class LlmTraceStore:
    """线程安全的环形记录。默认保留最近 200 条。"""

    def __init__(self, capacity: int = DEFAULT_CAPACITY) -> None:
        try:
            size = int(capacity)
        except (TypeError, ValueError):
            size = DEFAULT_CAPACITY
        self._capacity = max(1, size)
        self._items: dict[str, LlmTraceRecord] = {}
        self._order: list[str] = []
        self._full_inputs: dict[str, str] = {}
        self._lock = threading.Lock()
        self._think_bytes = THINK_BYTES
        self._chunk_preview_bytes = CHUNK_PREVIEW_BYTES
        self._response_bytes = RESPONSE_BYTES

    def _apply_limits(self, config: Any) -> None:
        if config is None:
            return
        self._think_bytes = _positive_int(config, "llm_trace_think_bytes", THINK_BYTES)
        self._chunk_preview_bytes = _positive_int(
            config, "llm_trace_chunk_preview_bytes", CHUNK_PREVIEW_BYTES
        )
        self._response_bytes = _positive_int(config, "llm_trace_response_bytes", RESPONSE_BYTES)

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def begin(
        self,
        *,
        caller: str,
        label: str = "",
        model: str = "",
        input_items: int = 0,
        input_bytes: int = 0,
        sources: list[str] | None = None,
        chunk_preview: str = "",
        config: Any = None,
        log: bool = True,
    ) -> str:
        """登记一条进行中的调用，返回短 trace_id，并写下请求日志。"""

        preview = chunk_preview if isinstance(chunk_preview, str) else str(chunk_preview or "")
        kept_sources: list[str] = []
        for item in sources or []:
            text = str(item or "").strip()
            if not text:
                continue
            kept_sources.append(text)
            if len(kept_sources) >= 3:
                break
        try:
            items = max(0, int(input_items))
        except (TypeError, ValueError):
            items = 0
        try:
            nbytes = max(0, int(input_bytes))
        except (TypeError, ValueError):
            nbytes = len(preview.encode("utf-8", errors="replace"))
        caller_name = str(caller or "").strip() or "unknown"
        label_text = str(label or "")
        model_text = str(model or "")
        now = time.perf_counter()
        dropped_running: list[str] = []
        with self._lock:
            self._apply_limits(config)
            preview_limit = self._chunk_preview_bytes
            trace_id = self._new_id()
            record = LlmTraceRecord(
                trace_id=trace_id,
                caller=caller_name,
                label=label_text,
                model=model_text,
                status="running",
                started_at=_now_iso(),
                input_items=items,
                input_bytes=nbytes,
                sources=kept_sources,
                chunk_preview=clip_utf8(preview, preview_limit),
                started_perf=now,
            )
            self._items[trace_id] = record
            self._order.append(trace_id)
            if _save_full_enabled(config):
                self._full_inputs[trace_id] = preview
            self._evict(dropped_running)
            source_text = ",".join(kept_sources) if kept_sources else "-"
            req_line = (
                f"[LLM][REQ] id={trace_id} caller={caller_name} "
                f"label={label_text or '-'} model={model_text or '-'} "
                f"items={items} bytes={nbytes} sources={source_text}"
            )
        if log:
            _log("info", req_line)
            clipped_payload = clip_utf8(preview, preview_limit)
            payload_bytes = len(preview.encode("utf-8", errors="replace"))
            if len(clipped_payload) < len(preview):
                clipped_payload = f"{clipped_payload}...(已截断，原长 {payload_bytes} 字节)"
            _log("debug", f"[LLM][PAYLOAD] id={trace_id} {redact_secrets(clipped_payload)}")
        for dropped_id in dropped_running:
            _log(
                "warning",
                f"[LLM][WARN] reason=trace 容量已满，丢弃运行中记录 id={dropped_id}",
            )
        return trace_id

    def append_think(self, trace_id: str, delta: str) -> None:
        """把流式思考增量拼进记录，超过内存上限后丢弃后续增量。"""

        if not isinstance(delta, str) or not delta:
            return
        with self._lock:
            record = self._items.get(str(trace_id))
            if record is None:
                return
            if len(record.think.encode("utf-8", errors="replace")) >= self._think_bytes:
                return
            record.think = clip_utf8(record.think + delta, self._think_bytes)

    def update_metrics(
        self,
        trace_id: str,
        *,
        ttft_ms: Any = _UNSET,
        http_status: Any = _UNSET,
        attempt: Any = _UNSET,
    ) -> None:
        """更新进行中或已结束记录的 TTFT / HTTP 状态 / 尝试序号。trace 不存在时静默。"""

        with self._lock:
            record = self._items.get(str(trace_id))
            if record is None:
                return
            if ttft_ms is not _UNSET:
                value = None if ttft_ms is None else _optional_float(ttft_ms)
                if value is None:
                    record.ttft_ms = None
                elif value >= 0:
                    record.ttft_ms = round(value, 3)
            if http_status is not _UNSET:
                record.http_status = None if http_status is None else _optional_http_status(http_status)
            if attempt is not _UNSET:
                record.attempt = _attempt_number(attempt, record.attempt)

    def note_ttft(self, trace_id: str, ms: Any) -> None:
        self.update_metrics(trace_id, ttft_ms=ms)

    def note_http_status(self, trace_id: str, status: Any) -> None:
        self.update_metrics(trace_id, http_status=status)

    def note_attempt(self, trace_id: str, n: Any) -> None:
        self.update_metrics(trace_id, attempt=n)

    def note_warning(
        self,
        trace_id: str,
        reason: str,
        *,
        response_text: str = "",
        think: str = "",
        config: Any = None,
        log: bool = True,
    ) -> None:
        """重试、上游错误等中途问题：立刻打 WARNING，并记在这条 trace 上。"""

        reason_text = " ".join(str(reason or "").split()) or "warning"
        response = response_text if isinstance(response_text, str) else ""
        think_text = think if isinstance(think, str) else ""
        with self._lock:
            self._apply_limits(config)
            record = self._items.get(str(trace_id))
            if record is not None:
                record.warning_reason = _merge_reasons(record.warning_reason, [reason_text])
                if record.status == "ok":
                    record.status = "warning"
                if response and len(response) >= len(record.response_text):
                    record.response_text = clip_utf8(response, self._response_bytes)
                if think_text and len(think_text) >= len(record.think):
                    record.think = clip_utf8(think_text, self._think_bytes)
        if log:
            _log("warning", _format_warn(str(trace_id), reason_text, response, think_text))

    def finish(
        self,
        trace_id: str,
        *,
        status: str = "ok",
        think: str | None = None,
        response_text: str = "",
        output_count: int = 0,
        finish_reason: str = "",
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        warning_reason: str = "",
        error_message: str = "",
        elapsed_s: float | None = None,
        ttft_ms: float | None = None,
        http_status: int | None = None,
        attempt: int | None = None,
        config: Any = None,
        log: bool = True,
        retry: bool = False,
        upstream_error: bool = False,
        empty_response: bool = False,
        parse_failed: bool = False,
        candidates_rejected: bool = False,
    ) -> LlmTraceRecord | None:
        """结束一条调用：定状态、打结果/思考/警告日志，并按需把全文落盘。"""

        response = response_text if isinstance(response_text, str) else str(response_text or "")
        full_think = think if isinstance(think, str) else ""
        try:
            produced = max(0, int(output_count))
        except (TypeError, ValueError):
            produced = 0
        reason_name = str(finish_reason or "")
        try:
            elapsed_value = float(elapsed_s) if elapsed_s is not None else None
        except (TypeError, ValueError):
            elapsed_value = None

        normalized = str(status or "ok").strip().lower()
        if normalized not in _VALID_STATUS:
            normalized = "error" if error_message else "ok"
        if normalized == "running":
            normalized = "ok"

        snapshot: LlmTraceRecord | None = None
        full_chunk = ""
        with self._lock:
            self._apply_limits(config)
            record = self._items.get(str(trace_id))
            if record is None:
                return None
            if think is None:
                full_think = record.think
            extras: list[str] = []
            if warning_reason:
                extras.append(str(warning_reason))
            if retry:
                extras.append("重试")
            context_exceeded = _is_context_length_reason(
                reason_name, warning_reason, error_message
            )
            if context_exceeded:
                extras.append(CONTEXT_LENGTH_REASON)
                if not reason_name:
                    reason_name = CONTEXT_LENGTH_REASON
            elif upstream_error:
                extras.append("上游错误")
            if parse_failed:
                extras.append("解析失败")
            if candidates_rejected:
                extras.append("候选被拒")
            if reason_name == "length":
                extras.append("finish_reason=length")
            stripped = response.strip()
            if empty_response:
                extras.append("空结果" if stripped == "[]" else "空响应")
            elif stripped == "[]":
                extras.append("空结果")
            if error_message:
                extras.append(str(error_message))
            merged = _merge_reasons(record.warning_reason, extras)
            final_status = normalized
            if error_message or normalized == "error":
                final_status = "error"
            elif merged or normalized == "warning":
                final_status = "warning"
            if elapsed_value is None:
                elapsed_value = time.perf_counter() - record.started_perf
            record.status = final_status
            record.elapsed_s = round(max(0.0, elapsed_value), 3)
            record.think = clip_utf8(full_think, self._think_bytes)
            record.response_text = clip_utf8(response, self._response_bytes)
            record.output_count = produced
            record.finish_reason = reason_name
            record.input_tokens = _optional_int(input_tokens)
            record.output_tokens = _optional_int(output_tokens)
            record.warning_reason = merged
            record.error_message = str(error_message or "")
            if ttft_ms is not None:
                value = _optional_float(ttft_ms)
                if value is not None and value >= 0:
                    record.ttft_ms = round(value, 3)
            if http_status is not None:
                status_value = _optional_http_status(http_status)
                if status_value is not None:
                    record.http_status = status_value
            if attempt is not None:
                record.attempt = _attempt_number(attempt, record.attempt)
            full_chunk = self._full_inputs.pop(record.trace_id, record.chunk_preview)
            snapshot = _copy(record)

        assert snapshot is not None
        # 调用方可以只要内存记录。Agent 取消要立刻返回，不能在这里同步打控制台日志。
        if log:
            self._emit_finish(snapshot, full_think, response, _think_log_chars(config))
            if _save_full_enabled(config):
                self._write_full(snapshot, full_chunk, full_think, response, config)
        return snapshot

    def list_recent(
        self,
        limit: int = 50,
        caller: str | None = None,
        status: str | None = None,
    ) -> list[LlmTraceRecord]:
        """按开始顺序倒序返回最近记录，可按调用方和状态过滤。"""

        with self._lock:
            matched = self._matched(caller, status)
            size = self._limit(limit, default=50)
            return [_copy(item) for item in matched[:size]]

    def count(self, caller: str | None = None, status: str | None = None) -> int:
        with self._lock:
            return len(self._matched(caller, status))

    def get(self, trace_id: str) -> LlmTraceRecord | None:
        with self._lock:
            record = self._items.get(str(trace_id))
            return None if record is None else _copy(record)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._order.clear()
            self._full_inputs.clear()

    def _new_id(self) -> str:
        for _ in range(5):
            trace_id = uuid.uuid4().hex[:12]
            if trace_id not in self._items:
                return trace_id
        return uuid.uuid4().hex

    def _evict(self, dropped_running: list[str] | None = None) -> None:
        hard_limit = self._capacity * 2
        while len(self._order) > self._capacity:
            # 优先淘汰最旧的已完成记录，避免慢请求仍在 running 时被高频快请求挤掉。
            victim_idx = next(
                (
                    idx
                    for idx, tid in enumerate(self._order)
                    if (rec := self._items.get(tid)) is None or rec.status != "running"
                ),
                None,
            )
            if victim_idx is None:
                # 全部仍在 running：允许临时扩到 2 倍上限，仍满才丢最旧并告警。
                if len(self._order) <= hard_limit:
                    return
                victim_idx = 0
                old_running = self._order[0]
                if dropped_running is not None:
                    dropped_running.append(old_running)
            old = self._order.pop(victim_idx)
            self._items.pop(old, None)
            self._full_inputs.pop(old, None)

    def _matched(self, caller: str | None, status: str | None) -> list[LlmTraceRecord]:
        want_caller = _norm_filter(caller)
        want_status = _norm_filter(status)
        found: list[LlmTraceRecord] = []
        for trace_id in reversed(self._order):
            record = self._items.get(trace_id)
            if record is None:
                continue
            if want_caller is not None and record.caller != want_caller:
                continue
            if want_status is not None and record.status != want_status:
                continue
            found.append(record)
        return found

    @staticmethod
    def _limit(limit: int, *, default: int) -> int:
        try:
            size = int(limit)
        except (TypeError, ValueError):
            return default
        return max(0, size)

    def _emit_finish(
        self,
        record: LlmTraceRecord,
        full_think: str,
        full_response: str,
        think_chars: int,
    ) -> None:
        if full_think:
            body = redact_secrets(_format_think(full_think, think_chars))
            _log(
                "info",
                f"[LLM][THINK] id={record.trace_id} label={record.label or '-'} {body}",
            )
        in_tokens = "-" if record.input_tokens is None else str(record.input_tokens)
        out_tokens = "-" if record.output_tokens is None else str(record.output_tokens)
        ttft = "-" if record.ttft_ms is None else f"{record.ttft_ms:.1f}ms"
        http_status = "-" if record.http_status is None else str(record.http_status)
        _log(
            "info",
            (
                f"[LLM][RES] id={record.trace_id} status={record.status} "
                f"elapsed={record.elapsed_s:.3f}s tokens={in_tokens}/{out_tokens} "
                f"think={len(full_think)}字 out={record.output_count} "
                f"finish={record.finish_reason or '-'} "
                f"ttft={ttft} http={http_status} attempt={record.attempt}"
            ),
        )
        if record.status in {"warning", "error"} or record.warning_reason:
            reason = record.warning_reason or record.error_message or record.status
            _log("warning", _format_warn(record.trace_id, reason, full_response, full_think))

    def _write_full(
        self,
        record: LlmTraceRecord,
        chunk: str,
        think: str,
        response_text: str,
        config: Any = None,
    ) -> None:
        try:
            day = record.started_at[:10]
            if not _DATE_DIR.fullmatch(day):
                day = datetime.now().strftime("%Y-%m-%d")
            safe_id = _SAFE_ID.sub("", record.trace_id) or "trace"
            root = Path(get_app_paths().log_path) / "llm"
            directory = root / day
            directory.mkdir(parents=True, exist_ok=True)
            payload = record.to_detail()
            # 只对落盘全文做密钥脱敏；内存记录和详情接口保持原文。
            payload["chunk_preview"] = redact_secrets(chunk)
            payload["think"] = redact_secrets(think)
            payload["response_text"] = redact_secrets(response_text)
            if isinstance(payload.get("warning_reason"), str):
                payload["warning_reason"] = redact_secrets(payload["warning_reason"])
            if isinstance(payload.get("error_message"), str):
                payload["error_message"] = redact_secrets(payload["error_message"])
            target = directory / f"{safe_id}.json"
            target.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._cleanup_save_full_dirs(root, _save_full_keep_days(config))
        except Exception as exc:
            _log("warning", f"[LLM][WARN] id={record.trace_id} reason=trace 落盘失败 {exc}")

    @staticmethod
    def _cleanup_save_full_dirs(root: Path, keep_days: int) -> None:
        if keep_days <= 0 or not root.is_dir():
            return
        cutoff = datetime.now().date() - timedelta(days=keep_days)
        try:
            children = list(root.iterdir())
        except OSError:
            return
        for child in children:
            if not child.is_dir() or not _DATE_DIR.fullmatch(child.name):
                continue
            try:
                day = datetime.strptime(child.name, "%Y-%m-%d").date()
            except ValueError:
                continue
            if day < cutoff:
                shutil.rmtree(child, ignore_errors=True)


_store: LlmTraceStore | None = None
_store_lock = threading.Lock()


def get_llm_trace_store() -> LlmTraceStore:
    """进程级单例。测试要隔离时请直接 new 一个 LlmTraceStore。"""

    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = LlmTraceStore()
    return _store


def reset_llm_trace_store() -> LlmTraceStore:
    """换成一块空缓冲。仅供测试使用。"""

    global _store
    with _store_lock:
        _store = LlmTraceStore()
        return _store


_HTTP_OBSERVATION = threading.local()
_HTTP_OBSERVER_MARK = "_renpybox_llm_http_observer"
_HTTP_OBSERVER_WARNED = False
# 现有 SDK：OpenAI/Anthropic 走 `_client`；Google genai 走 `_api_client._httpx_client`。
# 其余路径兼容包装层和后续内部结构调整，找不到就跳过。
_SDK_HTTPX_PATHS: tuple[tuple[str, ...], ...] = (
    (),
    ("_client",),
    ("_httpx_client",),
    ("http_client",),
    ("_api_client",),
    ("_api_client", "_httpx_client"),
    ("_api_client", "_client"),
    ("_client", "_client"),
    ("_client", "_httpx_client"),
    ("_api_client", "_httpx_client", "_client"),
)


def reset_http_observation() -> None:
    """清掉当前线程上一次请求记下的 HTTP 状态和响应头到达时刻。"""
    _HTTP_OBSERVATION.status = None
    _HTTP_OBSERVATION.headers_at = None


def note_http_observation(status: Any, headers_at: float | None = None) -> None:
    """记录当前线程最近一次 HTTP 响应。仅接受 100–599 的状态码。"""
    try:
        value = int(status)
    except (TypeError, ValueError):
        value = None
    if value is not None and 100 <= value <= 599:
        _HTTP_OBSERVATION.status = value
    if headers_at is None:
        headers_at = time.perf_counter()
    try:
        _HTTP_OBSERVATION.headers_at = float(headers_at)
    except (TypeError, ValueError):
        _HTTP_OBSERVATION.headers_at = time.perf_counter()


def consume_http_observation() -> tuple[int | None, float | None]:
    """取出并清空当前线程的 HTTP 观察结果。"""
    status = getattr(_HTTP_OBSERVATION, "status", None)
    headers_at = getattr(_HTTP_OBSERVATION, "headers_at", None)
    reset_http_observation()
    try:
        status_n = int(status) if status is not None else None
    except (TypeError, ValueError):
        status_n = None
    if status_n is not None and not (100 <= status_n <= 599):
        status_n = None
    try:
        headers_n = float(headers_at) if headers_at is not None else None
    except (TypeError, ValueError):
        headers_n = None
    return status_n, headers_n


def _on_httpx_response(response: Any) -> None:
    try:
        note_http_observation(getattr(response, "status_code", None), time.perf_counter())
    except Exception:
        return


def _safe_getattr(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    try:
        return getattr(obj, name, None)
    except Exception:
        return None


def _walk_attr_path(root: Any, path: tuple[str, ...]) -> Any:
    current = root
    for name in path:
        current = _safe_getattr(current, name)
        if current is None:
            return None
    return current


def _httpx_event_hooks(http_client: Any) -> dict[str, Any] | None:
    hooks = _safe_getattr(http_client, "event_hooks")
    return hooks if isinstance(hooks, dict) else None


def _httpx_clients_from_sdk(client: Any) -> list[Any]:
    found: list[Any] = []
    seen: set[int] = set()
    if client is None:
        return found

    for path in _SDK_HTTPX_PATHS:
        value = client if not path else _walk_attr_path(client, path)
        if value is None or _httpx_event_hooks(value) is None:
            continue
        marker = id(value)
        if marker in seen:
            continue
        seen.add(marker)
        found.append(value)
    return found


def _warn_http_observer_once() -> None:
    global _HTTP_OBSERVER_WARNED
    if _HTTP_OBSERVER_WARNED:
        return
    _HTTP_OBSERVER_WARNED = True
    try:
        LogManager.get().warning("未能给 SDK httpx 客户端挂上响应钩子，http_status/TTFT 将留空")
    except Exception:
        return


def _attach_response_hook(http_client: Any) -> bool:
    hooks = _httpx_event_hooks(http_client)
    if hooks is None:
        return False
    try:
        responses = hooks.setdefault("response", [])
    except Exception:
        return False
    if not isinstance(responses, list):
        return False
    already = False
    try:
        already = bool(_safe_getattr(http_client, _HTTP_OBSERVER_MARK)) or _on_httpx_response in responses
    except Exception:
        already = _on_httpx_response in responses
    if already:
        try:
            setattr(http_client, _HTTP_OBSERVER_MARK, True)
        except Exception:
            pass
        return True
    try:
        responses.append(_on_httpx_response)
    except Exception:
        return False
    try:
        setattr(http_client, _HTTP_OBSERVER_MARK, True)
    except Exception:
        pass
    return True


def attach_sdk_http_observer(client: Any) -> bool:
    """给 SDK 底层 httpx 客户端挂响应钩子。找不到客户端时返回 False，绝不抛异常。"""
    try:
        attached = False
        for http_client in _httpx_clients_from_sdk(client):
            if _attach_response_hook(http_client):
                attached = True
        if not attached:
            _warn_http_observer_once()
        return attached
    except Exception:
        _warn_http_observer_once()
        return False
