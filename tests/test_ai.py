import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QObject, QThread, QTimer
from PySide6.QtWidgets import QApplication

from floatmate.ai import AIClient, AIConfigurationError, load_ai_config
from floatmate.ai_tools import ToolRequestCancelled, _query_entries, create_read_only_tools


def skill_response():
    return json.dumps({
        "id": "skill", "model": "test-model", "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "skill", "type": "function",
                            "function": {"name": "load_skill", "arguments": '{"name":"organizer"}'}}],
        }}],
    }).encode()


class AIConfigTests(unittest.TestCase):
    def test_reads_file_and_environment_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                'MODEL_URL="https://example.test/v1/"\n'
                "MODEL_API_KEY=file-key\nMODEL_NAME=file-model\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"MODEL_NAME": "env-model"}, clear=True):
                self.assertEqual(
                    load_ai_config(path),
                    ("https://example.test/v1", "file-key", "env-model"),
                )

    def test_full_endpoint_and_invalid_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            base = {
                "MODEL_URL": "https://example.test/v1/chat/completions",
                "MODEL_API_KEY": "test-key",
                "MODEL_NAME": "model",
            }
            with patch.dict(os.environ, base, clear=True):
                self.assertEqual(load_ai_config(path)[0], "https://example.test/v1")
            for url in ("http://example.test/v1", "https://user@example.test/v1", "https://example.test/v1?x=1"):
                with self.subTest(url=url), patch.dict(os.environ, {**base, "MODEL_URL": url}, clear=True):
                    with self.assertRaises(AIConfigurationError):
                        load_ai_config(path)
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(AIConfigurationError, "MODEL_API_KEY"):
                    load_ai_config(path)


class Handler(BaseHTTPRequestHandler):
    status = 200
    response = b'{"choices":[{"message":{"role":"assistant","content":"ok"}}]}'
    last_request = None
    request_count = 0
    requests = []
    responses = []
    started = threading.Event()
    resume = threading.Event()
    block = False

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        type(self).last_request = (self.path, self.headers, self.rfile.read(length))
        type(self).requests.append(type(self).last_request)
        type(self).request_count += 1
        type(self).started.set()
        if type(self).block:
            type(self).resume.wait(5)
        self.send_response(type(self).status)
        if type(self).status == 302:
            self.send_header("Location", "/redirected")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        responses = type(self).responses
        response = responses.pop(0) if responses else type(self).response
        self.wfile.write(response)

    def log_message(self, format, *args):
        pass


class AIClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        Handler.status = 200
        Handler.response = b'{"choices":[{"message":{"role":"assistant","content":"ok"}}]}'
        Handler.last_request = None
        Handler.request_count = 0
        Handler.requests = []
        Handler.responses = []
        Handler.started.clear()
        Handler.resume.clear()
        Handler.block = False
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database_path = Path(self.directory.name) / "data # 中文.sqlite3"
        with sqlite3.connect(self.database_path) as connection:
            connection.executescript(
                "CREATE TABLE todos (id INTEGER PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL);"
                "CREATE TABLE events (id INTEGER PRIMARY KEY, title TEXT NOT NULL, starts_at TEXT NOT NULL);"
            )
        self.parent = QObject()
        self.client = AIClient(self.parent, self.database_path)

    def send(self, messages=None):
        loop = QEventLoop()
        result = []
        self.client.succeeded.connect(lambda text: (result.append(("ok", text)), loop.quit()))
        self.client.failed.connect(lambda text: (result.append(("error", text)), loop.quit()))
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(5000)
        url = f"http://127.0.0.1:{self.server.server_port}/v1"
        with patch("floatmate.ai.load_ai_config", return_value=(url, "test-key", "test-model")):
            self.client.send(
                messages if messages is not None else [{"role": "user", "content": "你好"}],
            )
            loop.exec()
        self.assertTrue(result, "request did not finish")
        return result[0]

    def test_posts_openai_compatible_request(self):
        with patch("floatmate.ai_tools.sqlite3.connect", side_effect=AssertionError("unexpected query")):
            self.assertEqual(self.send(), ("ok", "ok"))
        path, headers, body = Handler.last_request
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer " + "test-key")
        request = json.loads(body)
        self.assertEqual(request["model"], "test-model")
        self.assertEqual(request["messages"][-1], {"role": "user", "content": "你好"})
        self.assertFalse(request["stream"])
        self.assertEqual(
            {entry["function"]["name"] for entry in request["tools"]},
            {"load_skill", "list_todos", "list_events", "create_todo", "update_todo",
             "delete_todo", "create_event", "update_event", "delete_event"},
        )

    def test_system_prompt_leaves_tool_choice_to_model(self):
        history = [
            {"role": "user", "content": "今天有哪些待办？"},
            {"role": "assistant", "content": "你有一项待办：买牛奶。"},
            {"role": "user", "content": "今天天气怎么样？"},
        ]
        with patch("floatmate.ai_tools.sqlite3.connect", side_effect=AssertionError("unexpected query")):
            self.assertEqual(self.send(history), ("ok", "ok"))
        request = json.loads(Handler.last_request[2])
        self.assertEqual(request["messages"][-3:], history)
        prompt = request["messages"][0]["content"]
        self.assertIn("根据用户当前请求和对话上下文", prompt)
        self.assertIn("自行判断是否需要使用可用工具", prompt)
        self.assertIn("工具调用不是默认步骤", prompt)
        self.assertIn("否则直接回答", prompt)
        self.assertNotIn("日程", prompt)
        self.assertNotIn("待办", prompt)

    def test_http_and_invalid_response_errors(self):
        for status, response in ((429, b"private details"), (200, b"{}"), (302, b"")):
            with self.subTest(status=status, response=response):
                Handler.status, Handler.response = status, response
                result, message = self.send()
                self.assertEqual(result, "error")
                self.assertNotIn("private details", message)
                if status != 200:
                    self.assertIn(str(status), message)
                self.assertEqual(Handler.request_count, 1)
                Handler.request_count = 0

    def test_cancel_suppresses_completed_request(self):
        Handler.block = True
        results = []
        self.client.succeeded.connect(lambda text: results.append(text))
        self.client.failed.connect(lambda text: results.append(text))
        url = f"http://127.0.0.1:{self.server.server_port}/v1"
        with patch("floatmate.ai.load_ai_config", return_value=(url, "test-key", "test-model")):
            self.client.send([{"role": "user", "content": "hello"}])
        self.assertTrue(Handler.started.wait(5))
        self.client.cancel()
        Handler.resume.set()
        loop = QEventLoop()
        QTimer.singleShot(500, loop.quit)
        loop.exec()
        self.assertEqual(results, [])
        self.assertFalse(self.client._busy)

    def test_request_does_not_block_qt_event_loop(self):
        Handler.block = True
        results = []
        loop = QEventLoop()
        self.client.succeeded.connect(lambda text: (results.append(text), loop.quit()))
        url = f"http://127.0.0.1:{self.server.server_port}/v1"
        with patch("floatmate.ai.load_ai_config", return_value=(url, "test-key", "test-model")):
            self.client.send([{"role": "user", "content": "hello"}])
        self.assertTrue(Handler.started.wait(5))
        QTimer.singleShot(50, Handler.resume.set)
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
        self.assertEqual(results, ["ok"])

    def test_agent_dispatches_tools_and_returns_results_to_model(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("INSERT INTO todos VALUES (1, ?, 0)", ("买牛奶",))
            connection.executemany(
                "INSERT INTO todos (title, done) VALUES (?, 1)", [("其他",)] * 100
            )
            connection.execute("INSERT INTO events VALUES (2, ?, ?)", ("开会", "2030-01-02 15:00"))
        Handler.responses = [
            skill_response(),
            json.dumps({
                "id": "test", "model": "test-model", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [
                        {"id": "call-1", "type": "function",
                         "function": {"name": "list_todos", "arguments": "{}"}},
                        {"id": "call-2", "type": "function",
                         "function": {"name": "list_events", "arguments": "{}"}},
                    ],
                }}],
            }).encode(),
            json.dumps({
                "id": "test2", "model": "test-model", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "查询完成"}}],
            }).encode(),
        ]
        history = [
            {"role": "user", "content": "之前的问题"},
            {"role": "assistant", "content": "之前的回答"},
            {"role": "user", "content": "查询"},
        ]
        self.assertEqual(self.send(history), ("ok", "查询完成"))
        self.assertEqual(Handler.request_count, 3)
        first = json.loads(Handler.requests[0][2])
        self.assertEqual(first["messages"][-3:], history)
        self.assertEqual({tool["function"]["name"] for tool in first["tools"]},
                         {"load_skill", "list_todos", "list_events", "create_todo",
                          "update_todo", "delete_todo", "create_event", "update_event",
                          "delete_event"})
        self.assertNotIn("买牛奶", json.dumps(first, ensure_ascii=False))
        self.assertNotIn("开会", json.dumps(first, ensure_ascii=False))
        second = json.loads(Handler.requests[2][2])
        results = {
            message["tool_call_id"]: json.loads(message["content"])
            for message in second["messages"]
            if message["role"] == "tool" and message["tool_call_id"] in ("call-1", "call-2")
        }
        self.assertEqual(results["call-1"]["items"][0]["title"], "买牛奶")
        self.assertTrue(results["call-1"]["truncated"])
        self.assertEqual(results["call-2"]["items"][0]["title"], "开会")
        self.assertFalse(results["call-2"]["truncated"])

    def test_agent_stops_repeated_tool_calls(self):
        Handler.response = json.dumps({
            "id": "test", "model": "test-model", "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call", "type": "function",
                                "function": {"name": "list_todos", "arguments": "{}"}}],
            }}],
        }).encode()
        status, message = self.send()
        self.assertEqual(status, "error")
        self.assertIn("超过限制", message)

    def test_agent_surfaces_provider_errors_without_retrying(self):
        Handler.status = 400
        Handler.response = b"private details"
        status, message = self.send()
        self.assertEqual(status, "error")
        self.assertIn("400", message)
        self.assertNotIn("private details", message)
        self.assertEqual(Handler.request_count, 1)

    def test_agent_loads_skill_and_requests_confirmed_write(self):
        def tool_response(name, arguments, call_id):
            return json.dumps({
                "id": call_id, "model": "test-model", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [{"id": call_id, "type": "function",
                                    "function": {"name": name, "arguments": json.dumps(arguments)}}],
                }}],
            }).encode()

        Handler.responses = [
            tool_response("load_skill", {"name": "organizer"}, "skill-call"),
            tool_response("create_todo", {"title": "买牛奶"}, "write-call"),
            '{"choices":[{"message":{"role":"assistant","content":"完成"}}]}'.encode(),
        ]
        requests = []
        def confirm_write(request):
            requests.append((request.action, request.arguments, QThread.currentThread()))
            request.result = json.dumps({"status": "applied", "summary": "新增待办：买牛奶"})
            request.completed.set()

        self.client.write_requested.connect(confirm_write)
        status, reply = self.send()
        self.assertEqual(status, "ok")
        self.assertIn("新增待办：买牛奶", reply)
        self.assertEqual(requests[0][:2], ("create_todo", {"title": "买牛奶"}))
        self.assertEqual(requests[0][2], self.app.thread())
        self.assertEqual(Handler.request_count, 3)
        messages = json.loads(Handler.requests[1][2])["messages"]
        loaded = next(m for m in messages if m["role"] == "tool")
        self.assertIn("日程与待办管理", loaded["content"])
        self.assertIn("结合上下文能够明确判断的后续请求", loaded["content"])
        self.assertIn("用户只问待办时不要顺便查询日程", loaded["content"])

    def test_successful_write_is_reported_when_later_model_request_fails(self):
        def call(name, arguments):
            return json.dumps({
                "id": name, "model": "test-model", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [{"id": name, "type": "function",
                                    "function": {"name": name, "arguments": json.dumps(arguments)}}],
                }}],
            }).encode()
        Handler.responses = [
            call("load_skill", {"name": "organizer"}),
            call("create_todo", {"title": "已创建"}),
            b"{}",
        ]
        def confirm(request):
            request.result = json.dumps({"status": "applied", "summary": "新增待办：已创建"})
            request.completed.set()
        self.client.write_requested.connect(confirm)
        status, error = self.send()
        self.assertEqual(status, "error")
        self.assertIn("新增待办：已创建", error)
        self.assertIn("请勿直接重试", error)

    def test_tool_reads_changes_made_after_chat_request(self):
        Handler.block = True
        Handler.responses = [
            skill_response(),
            json.dumps({
                "id": "test", "model": "test-model", "object": "chat.completion",
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None,
                    "tool_calls": [{"id": "call", "type": "function",
                                    "function": {"name": "list_todos", "arguments": "{}"}}],
                }}],
            }).encode(),
            b'{"choices":[{"message":{"role":"assistant","content":"done"}}]}',
        ]
        results = []
        loop = QEventLoop()
        self.client.succeeded.connect(lambda text: (results.append(text), loop.quit()))
        self.client.failed.connect(lambda text: (results.append(text), loop.quit()))
        url = f"http://127.0.0.1:{self.server.server_port}/v1"
        with patch("floatmate.ai.load_ai_config", return_value=(url, "test-key", "test-model")):
            self.client.send([{"role": "user", "content": "查询"}])
            self.assertTrue(Handler.started.wait(5))
            with sqlite3.connect(self.database_path) as connection:
                connection.execute("INSERT INTO todos VALUES (1, '最新待办', 0)")
            Handler.resume.set()
            QTimer.singleShot(5000, loop.quit)
            loop.exec()
        self.assertEqual(results, ["done"])
        second = json.loads(Handler.requests[2][2])
        tool_message = next(
            m for m in second["messages"]
            if m["role"] == "tool" and m["tool_call_id"] == "call"
        )
        self.assertEqual(json.loads(tool_message["content"])["items"][0]["title"], "最新待办")

    def test_tool_query_error_is_reported_without_second_model_call(self):
        self.database_path.unlink()
        Handler.responses = [skill_response(), json.dumps({
            "id": "test", "model": "test-model", "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call", "type": "function",
                                "function": {"name": "list_todos", "arguments": "{}"}}],
            }}],
        }).encode()]
        status, message = self.send()
        self.assertEqual(status, "error")
        self.assertIn("无法读取", message)
        self.assertEqual(Handler.request_count, 2)
        self.assertFalse(self.database_path.exists())

    def test_read_only_tool_limits_and_does_not_create_database(self):
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("INSERT INTO todos VALUES (1, ?, 0)", ("x" * 1001,))
            connection.executemany("INSERT INTO todos (title, done) VALUES (?, 1)", [("a",)] * 100)
        result = json.loads(_query_entries(self.database_path, "todos"))
        self.assertEqual(result["total"], 101)
        self.assertEqual(len(result["items"]), 100)
        self.assertTrue(result["truncated"])
        self.assertTrue(result["items"][0]["title_truncated"])
        self.assertEqual(len(result["items"][0]["title"]), 1000)
        missing = self.database_path.with_name("missing.sqlite3")
        with self.assertRaises(sqlite3.OperationalError):
            _query_entries(missing, "events")
        self.assertFalse(missing.exists())

    def test_tools_cancel_before_opening_database(self):
        cancelled = threading.Event()
        cancelled.set()
        tools = create_read_only_tools(self.database_path, cancelled)
        with patch("floatmate.ai_tools.sqlite3.connect", side_effect=AssertionError("unexpected query")):
            with self.assertRaises(ToolRequestCancelled):
                tools[0].invoke({})

    def test_tool_uses_read_only_connection_and_only_queries_selected_table(self):
        connect = sqlite3.connect
        statements = []

        def open_read_only(*args, **kwargs):
            connection = connect(*args, **kwargs)
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("INSERT INTO todos VALUES (1, 'blocked', 0)")
            connection.rollback()
            connection.set_trace_callback(statements.append)
            return connection

        with patch("floatmate.ai_tools.sqlite3.connect", side_effect=open_read_only):
            tools = create_read_only_tools(self.database_path, threading.Event())
            result = json.loads(tools[1].invoke({}))
        self.assertEqual(result["items"], [])
        self.assertTrue(any("FROM events" in sql for sql in statements))
        self.assertFalse(any("FROM todos" in sql for sql in statements))

    def test_cancelling_agent_prevents_further_tool_requests(self):
        Handler.block = True
        Handler.response = json.dumps({
            "id": "test", "model": "test-model", "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call", "type": "function",
                                "function": {"name": "list_todos", "arguments": "{}"}}],
            }}],
        }).encode()
        results = []
        self.client.succeeded.connect(lambda text: results.append(text))
        self.client.failed.connect(lambda text: results.append(text))
        url = f"http://127.0.0.1:{self.server.server_port}/v1"
        with patch("floatmate.ai.load_ai_config", return_value=(url, "test-key", "test-model")):
            self.client.send([{"role": "user", "content": "查询"}])
        self.assertTrue(Handler.started.wait(5))
        self.client.cancel()
        Handler.resume.set()
        loop = QEventLoop()
        QTimer.singleShot(500, loop.quit)
        loop.exec()
        self.assertEqual(results, [])
        self.assertEqual(Handler.request_count, 1)
        self.assertFalse(self.client._busy)
