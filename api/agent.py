"""无 Qt 的 Agent 会话、流式快照与工具确认桥接。"""

from __future__ import annotations

import copy
import threading
import time
import uuid
from typing import TYPE_CHECKING, Any, Callable

from module.Agent.AgentImage import AgentImage
from module.Agent.AgentService import AgentService
from module.Agent.types import AgentRunResult
from base.LogManager import LogManager

# 一张 webp 上限 1MB，base64 后约 1.37MB。会话文件上限 8MB，
# 所以落盘前把 data_url 总长压到 4MB，避免历史文件被图片撑爆。
_PERSISTED_IMAGE_BUDGET = 4 * 1024 * 1024


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _serialize_part(part: Any) -> Any:
    if not isinstance(part, dict) or part.get("type") != "agent_image":
        return part
    image = part.get("image")
    if not isinstance(image, AgentImage):
        return part
    return {
        "type": "agent_image",
        "ref": image.ref,
        "data_url": image.data_url,
        "width": image.width,
        "height": image.height,
        "original_width": image.original_width,
        "original_height": image.original_height,
        "name": image.name,
        "mime_type": image.mime_type,
    }


def _serialize_message(message: Any) -> Any:
    if not isinstance(message, dict) or not isinstance(message.get("content"), list):
        return message
    parts = [_serialize_part(part) for part in message["content"]]
    if parts == list(message["content"]):
        return message
    return {**message, "content": parts}


def _drop_oldest_images(messages: list[Any]) -> list[Any]:
    located: list[tuple[int, int, str]] = []
    for message_index, message in enumerate(messages):
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            continue
        for part_index, part in enumerate(content):
            if (
                isinstance(part, dict)
                and part.get("type") == "agent_image"
                and isinstance(part.get("data_url"), str)
            ):
                located.append((message_index, part_index, part["data_url"]))
    total = sum(len(url) for _message_index, _part_index, url in located)
    if total <= _PERSISTED_IMAGE_BUDGET:
        return messages
    expired: set[tuple[int, int]] = set()
    for message_index, part_index, url in located:
        if total <= _PERSISTED_IMAGE_BUDGET:
            break
        expired.add((message_index, part_index))
        total -= len(url)
    converted: list[Any] = []
    for message_index, message in enumerate(messages):
        if not any(index == message_index for index, _part_index in expired):
            converted.append(message)
            continue
        content = list(message["content"])
        for part_index in range(len(content)):
            if (message_index, part_index) in expired:
                content[part_index] = {"type": "text", "text": "[image expired]"}
        converted.append({**message, "content": content})
    return converted


def _serializable_context(messages: list[Any]) -> list[Any]:
    """复制一份可 JSON 的上下文。不改 service.messages 里的 AgentImage。"""

    return _drop_oldest_images([_serialize_message(message) for message in messages])


def _agent_image_from_part(part: Any) -> AgentImage | None:
    if not isinstance(part, dict) or part.get("type") != "agent_image":
        return None
    image = part.get("image")
    if isinstance(image, AgentImage):
        return image
    data_url = part.get("data_url")
    if not isinstance(data_url, str) or not data_url:
        return None
    payload = data_url.split(",", 1)[1] if "," in data_url else ""
    return AgentImage(
        data_url=data_url,
        mime_type=str(part.get("mime_type") or "image/webp"),
        data=payload,
        width=_as_int(part.get("width")),
        height=_as_int(part.get("height")),
        original_width=_as_int(part.get("original_width")),
        original_height=_as_int(part.get("original_height")),
        name=str(part.get("name") or ""),
        ref=str(part.get("ref") or ""),
    )


def _restore_context(messages: list[Any]) -> list[Any]:
    restored: list[Any] = []
    for message in messages:
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            restored.append(message)
            continue
        parts: list[Any] = []
        changed = False
        for part in content:
            image = _agent_image_from_part(part)
            if image is None:
                parts.append(part)
                continue
            parts.append({"type": "agent_image", "image": image})
            changed = True
        restored.append({**message, "content": parts} if changed else message)
    return restored


def _ui_images(images: list[AgentImage] | None, session_id: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for image in images or []:
        src = ""
        if image.ref:
            src = f"/api/agent/uploads?session_id={session_id}&filename={image.ref}"
        items.append({
            "name": image.name,
            "width": image.width,
            "height": image.height,
            "src": src,
        })
    return items

if TYPE_CHECKING:
    from module.Agent.AgentSessionStore import AgentSessionStore


class AgentSession:
    def __init__(
        self,
        service: AgentService,
        notify: Callable[[dict], None],
        store: "AgentSessionStore | None" = None,
    ) -> None:
        self.service = service
        self.notify = notify
        self.store = store
        # 会话目录给个上限，避免历史聊天把磁盘吃掉（prune 之前没有调用点）。
        if self.store is not None:
            try:
                self.store.prune()
            except Exception as exc:  # noqa: BLE001 - 清理失败不该挡住启动
                LogManager.get().warning(f"Agent 会话清理失败：{exc}")
        self.session_id = uuid.uuid4().hex
        self._bind_plan_session(self.session_id)
        self._created_at = time.time()
        self._lock = threading.Lock()
        self._revision = 0
        self._run_id = 0
        self._status = "idle"
        self._messages: list[dict[str, Any]] = []
        self._confirmation: dict[str, Any] | None = None
        self._confirmation_result: bool | str | None = None
        self._confirmation_event = threading.Event()
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._stage = ""
        self._budget: dict[str, Any] = {}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy({
                "session_id": self.session_id,
                "revision": self._revision,
                "run_id": self._run_id,
                "status": self._status,
                "messages": self._messages,
                "confirmation": self._confirmation,
                "stage": self._stage,
                "budget": self._budget,
                "metrics": self.service.metrics_summary(),
            })

    def _publish(self) -> None:
        with self._lock:
            data = {"session_id": self.session_id, "revision": self._revision}
        self.notify({"type": "event", "event": "AGENT_UPDATE", "data": data})

    def start(self, text: str, thinking_level: str, images: list[AgentImage] | None = None) -> dict[str, Any]:
        text = text.strip()
        if not text:
            raise ValueError("消息不能为空")
        with self._lock:
            if self._status != "idle":
                raise RuntimeError("Agent 正在处理任务，请先等待完成或停止")
            self._run_id += 1
            self._status = "running"
            self._cancel_event = threading.Event()
            self._confirmation = None
            message = {
                "id": f"{self._run_id}-assistant",
                "role": "assistant",
                "content": "",
                "reasoning": "",
                "tools": [],
                "status": "running",
                "error": "",
                "error_code": "",
            }
            user_message: dict[str, Any] = {
                "id": f"{self._run_id}-user",
                "role": "user",
                "content": text,
            }
            if images:
                user_message["images"] = _ui_images(images, self.session_id)
            self._messages.extend([user_message, message])
            self._messages = self._messages[-100:]
            self._revision += 1
            self._thread = threading.Thread(
                target=self._run,
                args=(text, thinking_level, message, self._cancel_event, images),
                name="renpybox-agent",
                daemon=True,
            )
            worker = self._thread
        self._publish()
        worker.start()
        return self.snapshot()

    def _event(self, message: dict[str, Any], event: str, payload: dict[str, Any]) -> None:
        with self._lock:
            if event == "reply_delta":
                message["content"] += str(payload.get("text", ""))
            elif event == "reply":
                message["content"] = str(payload.get("message", ""))
            elif event == "reasoning_delta":
                message["reasoning"] += str(payload.get("text", ""))
            elif event == "request":
                message["iteration"] = payload.get("iteration", 1)
            elif event == "error":
                message["error"] = str(payload.get("message", ""))
                message["error_code"] = str(payload.get("code") or "")
            elif event == "tool_start":
                entry = {**payload, "status": "running"}
                # 模型调工具前说的话挂到本轮第一张工具卡上，按时间顺序显示；
                # 否则多轮旁白会首尾相连，结束时又被最终回复整段替换掉。
                narration = message["content"].strip()
                if narration:
                    entry["note"] = narration
                    message["content"] = ""
                message["tools"].append(entry)
            elif event == "tool_done":
                tool = next((
                    entry for entry in reversed(message["tools"])
                    if entry["name"] == payload.get("name") and entry["status"] == "running"
                ), None)
                if tool is None:
                    tool = {}
                    message["tools"].append(tool)
                tool.update({**payload, "status": "done" if payload.get("success") else "failed"})
            elif event == "stage":
                self._stage = str(payload.get("stage") or "")
            elif event == "budget":
                self._budget = dict(payload or {})
            elif event == "tool_images":
                images = []
                for item in payload.get("images") or []:
                    data_url = item.get("data_url") if isinstance(item, dict) else None
                    if data_url:
                        images.append({
                            "name": item.get("name") or "",
                            "width": item.get("width") or 0,
                            "height": item.get("height") or 0,
                            "src": data_url,
                        })
                    else:
                        images.append(item)
                message.setdefault("tool_images", []).extend(images)
            elif event == "tool_progress":
                self._stage = str(payload.get("stage") or "")
                tools = message.get("tools") or []
                if tools and tools[-1].get("status") == "running":
                    tools[-1]["progress"] = {
                        "stage": payload.get("stage", ""),
                        "percent": payload.get("percent", -1),
                        "detail": payload.get("detail", ""),
                    }
            elif event == "context_compacted":
                message["context_compacted_count"] = int(message.get("context_compacted_count", 0) or 0) + 1
                message["context_compacted_last"] = {
                    "retries": payload.get("retries", 0),
                    "strategy": str(payload.get("strategy") or ""),
                    "message": str(payload.get("message") or ""),
                }
            self._revision += 1
        self._publish()

    def _request_confirmation(self, name: str, payload: dict[str, Any]) -> bool | str | None:
        confirmation_id = uuid.uuid4().hex
        with self._lock:
            if self._cancel_event.is_set():
                return False
            self._confirmation_result = None
            self._confirmation_event.clear()
            timeout = self.service.confirmation_timeout_for(name, payload)
            self._confirmation = {
                **copy.deepcopy(payload),
                "id": confirmation_id,
                "name": name,
                "expires_at": time.time() + timeout,
            }
            self._revision += 1
        self._publish()
        received = self._confirmation_event.wait(timeout)
        with self._lock:
            result = False if self._cancel_event.is_set() else (self._confirmation_result if received else None)
            self._confirmation = None
            self._revision += 1
        self._publish()
        return result

    def confirm(self, confirmation_id: str, approved: bool) -> dict[str, Any]:
        with self._lock:
            pending = self._confirmation
            if self._status != "running" or pending is None or pending["id"] != confirmation_id:
                raise RuntimeError("此确认已失效，请刷新当前会话")
            if time.time() >= pending["expires_at"]:
                raise RuntimeError("工具确认已超时")
            if str(pending.get("kind") or pending.get("name") or "") == "ask_user":
                raise RuntimeError("当前是用户提问，请提交回答")
            self._confirmation_result = approved
            self._confirmation = None
            self._confirmation_event.set()
            self._revision += 1
        self._publish()
        return self.snapshot()

    def answer(self, confirmation_id: str, answer: str) -> dict[str, Any]:
        with self._lock:
            pending = self._confirmation
            if self._status != "running" or pending is None or pending["id"] != confirmation_id:
                raise RuntimeError("此确认已失效，请刷新当前会话")
            if time.time() >= pending["expires_at"]:
                raise RuntimeError("工具确认已超时")
            if str(pending.get("kind") or pending.get("name") or "") != "ask_user":
                raise RuntimeError("当前等待的不是用户提问")
            self._confirmation_result = str(answer)
            self._confirmation = None
            self._confirmation_event.set()
            self._revision += 1
        self._publish()
        return self.snapshot()

    def _bind_plan_session(self, session_id: str) -> None:
        try:
            from module.Agent.tools.harness_tools import bind_agent_session

            bind_agent_session(session_id)
        except Exception as exc:  # noqa: BLE001 - 计划绑定失败不该挡住会话切换
            LogManager.get().warning(f"Agent 计划会话绑定失败：{exc}")

    def _apply_plan_session(self, session_id: str, payload: dict[str, Any] | None) -> None:
        try:
            from module.Agent.tools.harness_tools import apply_plan_from_session_load

            apply_plan_from_session_load(session_id, payload)
        except Exception as exc:  # noqa: BLE001 - 计划恢复失败不该挡住打开历史会话
            LogManager.get().warning(f"Agent 计划恢复失败：{exc}")

    def _persist(self) -> None:
        """把当前会话写进历史；没有消息或没有配置存储时静默跳过。"""
        if self.store is None:
            return
        try:
            self.store.save(
                session_id=self.session_id,
                messages=self._messages,
                context=_serializable_context(self.service.messages),
                created_at=self._created_at,
                metrics=self.service.metrics_summary(),
                stage=str(self._stage or ""),
                budget=self.service.budget_summary(),
            )
        except Exception as exc:
            # 历史落盘失败不该影响正在进行的对话。
            LogManager.get().warning(f"Agent 会话保存失败：{exc}")

    def _run(
        self,
        text: str,
        thinking_level: str,
        message: dict[str, Any],
        cancel_event: threading.Event,
        images: list[AgentImage] | None = None,
    ) -> None:
        # 工具在本 worker 线程同步执行；先绑会话上下文，避免其它 AgentSession 改掉全局绑定。
        session_id = self.session_id
        try:
            from module.Agent.tools.harness_tools import agent_session_context
        except Exception as exc:  # noqa: BLE001 - 计划上下文失败不该挡住对话
            LogManager.get().warning(f"Agent 计划会话上下文不可用：{exc}")
            self._run_with_plan_session(text, thinking_level, message, cancel_event, images)
            return
        with agent_session_context(session_id):
            self._run_with_plan_session(text, thinking_level, message, cancel_event, images)

    def _run_with_plan_session(
        self,
        text: str,
        thinking_level: str,
        message: dict[str, Any],
        cancel_event: threading.Event,
        images: list[AgentImage] | None = None,
    ) -> None:
        try:
            result = self.service.run(
                text,
                callback=lambda event, payload: self._event(message, event, payload),
                confirmation_callback=self._request_confirmation,
                thinking_level=thinking_level,
                cancel_event=cancel_event,
                images=images,
            )
        except Exception as exc:
            LogManager.get().error("Agent 执行失败", exc)
            result = AgentRunResult(False, "Agent 执行失败，请检查接口配置和后端日志", code="INTERNAL_ERROR")
        with self._lock:
            message["status"] = "cancelled" if cancel_event.is_set() or result.code in {"CANCELLED", "USER_CANCELLED"} else ("done" if result.success else "failed")
            if result.success:
                message["content"] = result.message
            else:
                message["error"] = result.message
                # 失败收尾也写入错误码：INTERNAL_ERROR 等路径可能没走过 error 事件。
                message["error_code"] = str(result.code or "")
            for tool in message["tools"]:
                if tool["status"] == "running":
                    tool["status"] = message["status"]
            self._confirmation = None
            self._status = "idle"
            self._revision += 1
        self._persist()
        self._publish()

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            running = self._status != "idle"
            if running:
                self._status = "stopping"
                self._cancel_event.set()
                self._confirmation_result = False
                self._confirmation = None
                self._confirmation_event.set()
                self._revision += 1
        if running:
            self.service.cancel()
            self._publish()
        return self.snapshot()

    def reset(self) -> dict[str, Any]:
        with self._lock:
            if self._status != "idle":
                raise RuntimeError("请先停止当前任务，再新建会话")
            # 先把旧会话写进历史，否则「新建任务」会把上一轮对话直接吞掉。
            self._persist()
            self.service.reset()
            self.session_id = uuid.uuid4().hex
            self._bind_plan_session(self.session_id)
            self._created_at = time.time()
            self._messages = []
            self._confirmation = None
            self._revision += 1
        self._publish()
        return self.snapshot()

    def list_sessions(self) -> list[dict[str, Any]]:
        """历史会话摘要，供界面左栏列表使用。"""
        if self.store is None:
            return []
        return self.store.list_sessions()

    def open_session(self, session_id: str) -> dict[str, Any]:
        """载入一个历史会话；当前会话先存盘。"""
        if self.store is None:
            raise RuntimeError("当前没有可用的会话存储")
        with self._lock:
            if self._status != "idle":
                raise RuntimeError("请先停止当前任务，再切换会话")
        payload = self.store.load(session_id)
        if payload is None:
            raise LookupError("会话不存在或已损坏")
        with self._lock:
            self._persist()
            self.service.reset()
            self.session_id = str(payload.get("id") or session_id)
            self._apply_plan_session(self.session_id, payload)
            self._created_at = float(payload.get("created_at") or time.time())
            messages = payload.get("messages")
            self._messages = copy.deepcopy(messages) if isinstance(messages, list) else []
            context = payload.get("context")
            raw_context = copy.deepcopy(context) if isinstance(context, list) else []
            self.service.messages = _restore_context(raw_context)
            self._run_id = max(
                [int(self._run_id)] + [
                    int(str(item.get("id", "")).split("-", 1)[0])
                    for item in self._messages
                    if isinstance(item, dict) and str(item.get("id", "")).split("-", 1)[0].isdigit()
                ]
            )
            self._confirmation = None
            # 恢复历史会话的阶段与用量：以前 stage 硬置空、metrics 被 reset 清零，
            # 打开一个译了 800 条的会话，状态栏会显示 0 轮 0 步。
            metrics = payload.get("metrics")
            if isinstance(metrics, dict):
                self.service.restore_metrics(metrics)
            self._stage = str(payload.get("stage") or "")
            self._revision += 1
        self._publish()
        return self.snapshot()

    def delete_session(self, session_id: str) -> bool:
        if self.store is None:
            return False
        value = str(session_id or "")
        with self._lock:
            deleting_current = value == self.session_id
            if deleting_current and self._status != "idle":
                raise RuntimeError("请先停止当前任务，再删除会话")
        removed = self.store.delete(value)
        if not removed:
            return False
        if deleting_current:
            # 删的正好是当前会话：切成一个干净的新会话，避免界面还挂着它的内容。
            # 这里不能复用 reset()：它开头的 _persist() 会把刚删掉的会话按原 id
            # 又写回磁盘，用户看到的就是「删一次没删掉，要再删一次」。
            with self._lock:
                self.service.reset()
                self.session_id = uuid.uuid4().hex
                self._bind_plan_session(self.session_id)
                self._created_at = time.time()
                self._messages = []
                self._confirmation = None
                self._revision += 1
            self._publish()
        return removed

    def close(self) -> None:
        self.cancel()
        worker = self._thread
        if worker is not None:
            worker.join(timeout=3)
        if worker is None or not worker.is_alive():
            self.service.reset()
