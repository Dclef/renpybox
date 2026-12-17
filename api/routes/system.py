"""系统级接口：健康检查与版本。"""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from api.schemas import HealthResponse, VersionResponse
from base.Version import Version
from module.Engine.LlmTrace import get_llm_trace_store

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    """Electron 主进程轮询这个接口决定何时开窗。"""
    config = request.app.state.config
    return HealthResponse(
        ok = True,
        pid = os.getpid(),
        app_version = Version.CURRENT,
        config_path = str(getattr(type(config), "CONFIG_PATH", "")),
        python_version = sys.version.split()[0],
        mode = "api",
    )


@router.get("/api/version", response_model=VersionResponse)
def version() -> VersionResponse:
    return VersionResponse(app_version = Version.CURRENT)


def _trace_filter(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


@router.get("/api/system/llm-traces")
def llm_traces(
    limit: int = Query(default = 50, ge = 1, le = 500),
    caller: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """最近的 LLM 调用摘要。不含 chunk / think / 返回正文。"""

    store = get_llm_trace_store()
    caller_filter = _trace_filter(caller)
    status_filter = _trace_filter(status)
    items = store.list_recent(limit = limit, caller = caller_filter, status = status_filter)
    return {
        "items": [item.to_summary() for item in items],
        "total": store.count(caller = caller_filter, status = status_filter),
    }


@router.get("/api/system/llm-traces/{trace_id}")
def llm_trace_detail(trace_id: str) -> dict[str, Any]:
    """单条调用的完整记录。不存在时 404。"""

    record = get_llm_trace_store().get(trace_id)
    if record is None:
        raise HTTPException(status_code = 404, detail = "llm trace 不存在")
    return record.to_detail()