import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QObject, QTimer
from PySide6.QtWidgets import QApplication

from floatmate.ai import AIClient, AIConfigurationError, load_ai_config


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
    response = b'{"choices":[{"message":{"content":"ok"}}]}'
    last_request = None
    request_count = 0
    started = threading.Event()
    resume = threading.Event()
    block = False

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        type(self).last_request = (self.path, self.headers, self.rfile.read(length))
        type(self).request_count += 1
        type(self).started.set()
        if type(self).block:
            type(self).resume.wait(5)
        self.send_response(type(self).status)
        if type(self).status == 302:
            self.send_header("Location", "/redirected")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response)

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
        Handler.response = b'{"choices":[{"message":{"content":"ok"}}]}'
        Handler.last_request = None
        Handler.request_count = 0
        Handler.started.clear()
        Handler.resume.clear()
        Handler.block = False
        self.parent = QObject()
        self.client = AIClient(self.parent)

    def send(self):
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
            self.client.send([{"role": "user", "content": "你好"}])
            loop.exec()
        self.assertTrue(result, "request did not finish")
        return result[0]

    def test_posts_openai_compatible_request(self):
        self.assertEqual(self.send(), ("ok", "ok"))
        path, headers, body = Handler.last_request
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer " + "test-key")
        self.assertEqual(json.loads(body), {
            "model": "test-model",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": False,
        })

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
