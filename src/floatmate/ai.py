import logging
import os
import threading
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from dotenv import dotenv_values
from openai import APIConnectionError, APIError, APIStatusError, DefaultHttpxClient, OpenAI
from openai.types.chat import ChatCompletionMessageParam
from PySide6.QtCore import QObject, QUrl, Signal, Slot


logger = logging.getLogger(__name__)


class AIConfigurationError(ValueError):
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


def _request_chat(
    signals: _RequestSignals,
    url: str,
    key: str,
    model: str,
    messages: list[ChatCompletionMessageParam],
) -> None:
    try:
        with OpenAI(
            base_url=url,
            api_key=key,
            timeout=60.0,
            max_retries=0,
            http_client=DefaultHttpxClient(follow_redirects=False),
        ) as client:
            response = client.chat.completions.create(
                model=model, messages=messages, stream=False
            )
        if not response.choices:
            signals.finished.emit("", "AI 服务返回的数据格式不正确或回复为空。")
            return
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            signals.finished.emit("", "AI 服务返回的数据格式不正确或回复为空。")
            return
        signals.finished.emit(content, "")
    except APIStatusError as error:
        signals.finished.emit("", f"AI 服务返回 HTTP {error.status_code}，请检查接口配置和服务状态。")
    except APIConnectionError:
        signals.finished.emit("", "无法连接 AI 服务或请求超时，请检查网络和接口配置。")
    except (APIError, AttributeError, IndexError, TypeError, ValueError):
        signals.finished.emit("", "AI 服务返回的数据格式不正确或请求失败。")
    except Exception as error:
        logger.error("AI 请求发生未预期错误：%s", type(error).__name__)
        signals.finished.emit("", "AI 请求发生未预期错误，请检查应用日志。")


class AIClient(QObject):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self._signals = _RequestSignals()
        self._signals.finished.connect(self._finish)
        self._cancelled = False
        self._busy = False

    def send(self, messages: list[dict[str, str]]) -> None:
        if self._busy or self._cancelled:
            self.failed.emit("AI 请求正在进行或已关闭。")
            return
        try:
            url, key, model = load_ai_config()
            sdk_messages: list[ChatCompletionMessageParam] = []
            for message in messages:
                role, content = message["role"], message["content"]
                if role == "user":
                    sdk_messages.append({"role": "user", "content": content})
                elif role == "assistant":
                    sdk_messages.append({"role": "assistant", "content": content})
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
            args=(self._signals, url, key, model, sdk_messages),
            daemon=True,
        )
        thread.start()

    def cancel(self) -> None:
        self._cancelled = True

    @Slot(str, str)
    def _finish(self, content: str, error: str) -> None:
        self._busy = False
        if not self._cancelled:
            if error:
                self.failed.emit(error)
            else:
                self.succeeded.emit(content)
