"""Uses every third-party package the way the app does, so a bad update fails here before it is merged.

Set ANKIJI_TEST_URL to send the uploads to an app that is already running (the built .exe in GitHub
Actions); otherwise the server is started from source.
"""
import io
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import docx
import pillow_heif
import pptx
import pymupdf
import requests
import uvicorn
from PIL import Image

from app import llm
from app.server import app

LINE = "This sentence is long enough to count as page text."


def pdf():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), LINE)
    return doc.tobytes()


def image(fmt):
    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(buf, fmt)
    return buf.getvalue()


def word():
    d, buf = docx.Document(), io.BytesIO()
    d.add_paragraph(LINE)
    d.add_table(1, 1).cell(0, 0).text = "in a table"
    d.save(buf)
    return buf.getvalue()


def slides():
    p, buf = pptx.Presentation(), io.BytesIO()
    slide = p.slides.add_slide(p.slide_layouts[0])
    slide.shapes.title.text = LINE
    slide.notes_slide.notes_text_frame.text = "a note"
    p.save(buf)
    return buf.getvalue()


class Uploads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url = os.environ.get("ANKIJI_TEST_URL")
        if cls.url:
            return
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        def stop():
            server.should_exit = True
            thread.join(10)

        cls.addClassCleanup(stop)
        deadline = time.time() + 20
        while not server.started:
            if time.time() > deadline or not thread.is_alive():
                raise RuntimeError("the server did not start")
            time.sleep(0.05)
        cls.url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    def extract(self, name, data, mode="auto"):
        r = requests.post(self.url + "/api/extract", files={"files": (name, data)}, data={"pdf_mode": mode}, timeout=30)
        r.raise_for_status()
        out = r.json()
        self.assertEqual(out["warnings"], [])
        return out

    def test_page(self):
        r = requests.get(self.url + "/", timeout=10)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Ankiji", r.text)

    def test_pdf_text(self):
        self.assertIn(LINE, self.extract("a.pdf", pdf())["text"])

    def test_pdf_as_image(self):
        self.assertEqual(len(self.extract("a.pdf", pdf(), "images")["images"]), 1)

    def test_photos(self):
        for name, fmt in (("a.png", "PNG"), ("a.jpg", "JPEG"), ("a.webp", "WEBP"), ("a.heic", "HEIF")):
            with self.subTest(name):
                self.assertTrue(self.extract(name, image(fmt))["images"][0]["thumb"])

    def test_word(self):
        text = self.extract("a.docx", word())["text"]
        self.assertIn(LINE, text)
        self.assertIn("in a table", text)

    def test_powerpoint(self):
        text = self.extract("a.pptx", slides())["text"]
        self.assertIn(LINE, text)
        self.assertIn("Notes: a note", text)


class FakeOpenAI(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.path_seen = self.path
        self.server.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        answer = json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": '{"ok": "yes"}'}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *args):
        pass


class OpenAICall(unittest.TestCase):
    def test_request_and_answer(self):
        server = HTTPServer(("127.0.0.1", 0), FakeOpenAI)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        schema = {"type": "object", "properties": {"ok": {"type": "string"}}, "required": ["ok"],
                  "additionalProperties": False}
        with mock.patch.dict(os.environ, {"OPENAI_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1"}):
            out = llm.ask("openai", {"openai_api_key": "test"}, "system", "user", schema, [{"name": "a", "b64": "AAAA"}])
        self.assertEqual(out, {"ok": "yes"})
        self.assertEqual(server.path_seen, "/v1/chat/completions")
        self.assertEqual(server.body["response_format"]["json_schema"]["schema"], schema)
        self.assertEqual(server.body["messages"][1]["content"][1]["type"], "image_url")


if __name__ == "__main__":
    unittest.main()
