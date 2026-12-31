import json
import logging
import os
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

import httpx
from dotenv import dotenv_values
from langchain.agents import create_agent
from langchain.agents.middleware import ModelRequest, ModelResponse, wrap_model_call
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.errors import GraphRecursionError
from langsmith import tracing_context
from openai import APIConnectionError, APIError, APIStatusError
from pydantic import SecretStr
from PySide6.QtCore import QObject, QUrl, Signal, Slot

from floatmate.ai_tools import ToolRequestCancelled, create_skill_tools


logger = logging.getLogger(__name__)


class AIConfigurationError(ValueError):
    pass


class _RequestCancelled(Exception):
    pass


def load_ai_config(path: Path | None = None) -> tuple[str, str, str]:
    path = path if path is not None else Path.cwd() / ".env"
    try:
        values = dotenv_values(path, interpolate=False)
    except (OSError, UnicodeError) as error:
        raise AIConfigurationError("无法读取 .env 文件，请检查文件权限和编码。") from error
    names = ("MODEL_URL", "MODEL_API_KEY", "MODEL_NAME")
    config = [os.environ.get(name, values.get(name) or "").strip() for name in names]
    missing = [name for name, value in zip(names, config) if not value]
    if missing:
        raise AIConfigurationError("请在 .env 中填写：" + "、".join(missing))

    url, key, model = config
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError as error:
        raise AIConfigurationError("MODEL_URL 不是有效的接口地址。") from error
    if (
        not hostname
        or not QUrl(url).isValid()
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or (parts.scheme != "https" and not (
            parts.scheme == "http" and hostname in ("localhost", "127.0.0.1", "::1")
        ))
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise AIConfigurationError("MODEL_URL 必须是 HTTPS 地址（本机接口可使用 HTTP），且不含账号、查询参数或片段。")
    try:
        key.encode("ascii")
    except UnicodeEncodeError as error:
        raise AIConfigurationError("MODEL_API_KEY 必须只包含 ASCII 字符。") from error
    if any(ord(char) < 33 or ord(char) == 127 for char in key):
        raise AIConfigurationError("MODEL_API_KEY 不能包含空格或控制字符。")

    api_path = parts.path.rstrip("/")
    if api_path.endswith("/chat/completions"):
        api_path = api_path[:-len("/chat/completions")]
    return urlunsplit((parts.scheme, parts.netloc, api_path, "", "")), key, model


class _RequestSignals(QObject):
    finished = Signal(str, str)
    write_requested = Signal(object)


@dataclass
class WriteRequest:
    action: str
    arguments: dict[str, object]
    cancelled: threading.Event
    completed: threading.Event = field(default_factory=threading.Event)
    result: str = ""


def _request_chat(
    signals: _RequestSignals,
    url: str,
    key: str,
    model: str,
    agent_messages: list[AnyMessage | dict[str, object]],
    database_path: Path,
    cancelled: threading.Event,
) -> None:
    applied: list[str] = []

    def finish(content: str, error: str) -> None:
        if applied:
            report = "本次已执行的操作：\n" + "\n".join(f"- {item}" for item in applied)
            if error:
                error = f"{error}\n\n{report}\n请勿直接重试，以免重复操作。"
            else:
                content = f"{content}\n\n{report}"
        signals.finished.emit(content, error)

    def execute_write(action: str, arguments: dict[str, object]) -> str:
        request = WriteRequest(action, arguments, cancelled)
        signals.write_requested.emit(request)
        while not request.completed.wait(0.1):
            if cancelled.is_set():
                raise ToolRequestCancelled()
        result = json.loads(request.result)
        if result.get("status") == "applied":
            applied.append(result["summary"])
        if cancelled.is_set():
            raise ToolRequestCancelled()
        return request.result

    try:
        @wrap_model_call
        def check_cancelled(
            request: ModelRequest, handler: Callable[[ModelRequest], ModelResponse]
        ) -> ModelResponse:
            if cancelled.is_set():
                raise _RequestCancelled()
            response = handler(request)
            if cancelled.is_set():
                raise _RequestCancelled()
            return response

        with httpx.Client(follow_redirects=False) as http_client, tracing_context(enabled=False):
            chat_model = ChatOpenAI(
                model=model, base_url=url, api_key=SecretStr(key), timeout=60.0,
                max_retries=0, http_client=http_client,
                use_responses_api=False,
            )
            agent = create_agent(
                model=chat_model,
                tools=create_skill_tools(database_path, cancelled, execute_write),
                middleware=[check_cancelled],
                system_prompt=(
                    "你是 FloatMate 的 AI 助手。请根据用户当前请求和对话上下文，"
                    "自行判断是否需要使用可用工具；工具调用不是默认步骤，"
                    "仅在有助于完成请求时使用，不主动推荐无关功能。"
                    f"当前本地时间：{datetime.now().astimezone().isoformat(timespec='minutes')}。"
                    "回答应准确简洁；如果使用工具，以工具实际返回为准；"
                    "若工具结果提示存在截断，明确告知用户。"
                    "任何会修改数据的操作都必须取得用户确认，只能在工具返回 applied 后报告成功；"
                    "用户拒绝后不得重复请求同一操作。"
                ),
            )
            result = agent.invoke(
                {"messages": agent_messages},
                config={"recursion_limit": 12, "max_concurrency": 1},
            )
        last_message = result["messages"][-1]
        content = last_message.content if isinstance(last_message, AIMessage) else None
        if not isinstance(content, str) or not content.strip():
            finish("", "AI 服务返回的数据格式不正确或回复为空。")
            return
        finish(content, "")
    except (_RequestCancelled, ToolRequestCancelled):
        finish("", "AI 请求已取消。")
    except GraphRecursionError:
        finish("", "AI 工具调用次数超过限制，请简化请求后重试。")
    except APIStatusError as error:
        finish("", f"AI 服务返回 HTTP {error.status_code}，请检查接口配置和服务状态。")
    except APIConnectionError:
        finish("", "无法连接 AI 服务或请求超时，请检查网络和接口配置。")
    except sqlite3.Error:
        logger.exception("AI 查询待办或日程失败")
        finish("", "无法读取待办或日程，请检查应用日志。")
    except (APIError, AttributeError, IndexError, TypeError, ValueError):
        finish("", "AI 服务返回的数据格式不正确或请求失败。")
    except Exception as error:
        logger.error("AI 请求发生未预期错误：%s", type(error).__name__)
        finish("", "AI 请求发生未预期错误，请检查应用日志。")


class AIClient(QObject):
    succeeded = Signal(str)
    failed = Signal(str)
    write_requested = Signal(object)

    def __init__(self, parent: QObject, database_path: Path) -> None:
        super().__init__(parent)
        self._database_path = database_path
        self._signals = _RequestSignals()
        self._signals.finished.connect(self._finish)
        self._signals.write_requested.connect(self.write_requested)
        self._cancelled = False
        self._cancel_event = threading.Event()
        self._busy = False

    def send(self, messages: list[dict[str, str]]) -> None:
        if self._busy or self._cancelled:
            self.failed.emit("AI 请求正在进行或已关闭。")
            return
        try:
            url, key, model = load_ai_config()
            agent_messages: list[AnyMessage | dict[str, object]] = []
            for message in messages:
                role, content = message["role"], message["content"]
                if role == "user":
                    agent_messages.append(HumanMessage(content=content))
                elif role == "assistant":
                    agent_messages.append(AIMessage(content=content))
                else:
                    raise AIConfigurationError("对话历史包含不支持的消息角色。")
        except AIConfigurationError as error:
            self.failed.emit(str(error))
            return
        except KeyError:
            self.failed.emit("对话历史的消息格式不正确。")
            return
        self._busy = True
        thread = threading.Thread(
            target=_request_chat,
            args=(
                self._signals, url, key, model, agent_messages,
                self._database_path, self._cancel_event,
            ),
            daemon=True,
        )
        thread.start()

    def cancel(self) -> None:
        self._cancelled = True
        self._cancel_event.set()

    @Slot(str, str)
    def _finish(self, content: str, error: str) -> None:
        self._busy = False
        if not self._cancelled:
            if error:
                self.failed.emit(error)
            else:
                self.succeeded.emit(content)
