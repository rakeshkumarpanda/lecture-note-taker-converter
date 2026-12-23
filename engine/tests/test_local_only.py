"""The lock "only on this computer": nothing reaches an AI on the internet, not even when the local one fails."""
import http.server
import json
import threading

import pytest

from lecturenotes import llm
from lecturenotes.cli import main
from lecturenotes.config import Settings

NOTES = "## Trees\n\nA tree has a root.\n\n### Section summary\n\n- A tree has a root.\n"


class Ollama(http.server.BaseHTTPRequestHandler):
    models = [{"name": "gpt-oss:120b-cloud"}, {"name": "mine:latest", "remote_host": "https://ollama.com:443"}, {"name": "llama3.2:3b"}]
    works = True
    asked: list = []

    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({"models": self.models})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append(body["model"])
        self._send({"message": {"content": "## Trees\n\nFrom here."}} if self.works else {}, 200 if self.works else 404)


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setattr(Ollama, "asked", [])
    monkeypatch.setattr(Ollama, "works", True)
    srv = http.server.HTTPServer(("127.0.0.1", 0), Ollama)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def cloud(monkeypatch):
    """Every AI on the internet is signed in and ready. Using one is written down."""
    used = []
    for cls in (llm.ClaudeCodeBackend, llm.ChatGPTBackend, llm.GeminiBackend, llm.AnthropicAPIBackend):
        monkeypatch.setattr(cls, "available", lambda self: (used.append(self.name + " looked at"), (True, "ready"))[1])
        monkeypatch.setattr(cls, "generate", lambda self, req: used.append(self.name) or "## Trees\n\nFrom the internet.")
    # A proxy for the internet must not see requests to this computer either.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    return used


def settings_file(tmp_path, host, **more):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"local_only": True, "ollama_host": host, **more}))
    return f


@pytest.mark.parametrize("works", [True, False], ids=["local AI works", "local AI fails"])
@pytest.mark.parametrize("backend", ["auto", "claude-code", "gemini", "anthropic-api"])
def test_every_job_stays_on_this_computer(tmp_path, ollama, cloud, monkeypatch, capsys, works, backend):
    monkeypatch.setattr(Ollama, "works", works)
    f = settings_file(tmp_path, ollama, backend=backend)
    txt = tmp_path / "class.txt"
    txt.write_text("[00:00:01] Prof: A tree has a root.\n[00:00:09] Prof: It has leaves.\n")
    out, other = tmp_path / "out", tmp_path / "course"
    other.mkdir()
    main(["process", str(txt), "-o", str(out), "--settings", str(f), "--json"])
    (out / "notes.md").write_text(NOTES)
    for job in (["rebuild", str(out)], ["ask", str(out), "Why?"], ["sheet", str(out), "summary"], ["slides", str(out)],
                ["course", str(out), "-o", str(other), "--name", "Trees"], ["doctor"]):
        (out / "notes.md").write_text(NOTES)
        main([*job, "--settings", str(f), "--json"])
    assert cloud == []
    assert Ollama.asked and set(Ollama.asked) == {"llama3.2:3b"}


def test_ollama_on_another_computer_or_in_its_cloud_is_refused(ollama, monkeypatch):
    for host in ("http://192.168.1.5:11434", "https://ollama.com", "http://localhost.example.com:1"):
        assert llm.resolve_chain(Settings(local_only=True, ollama_host=host)) == []
    assert llm.resolve_chain(Settings(local_only=True, ollama_host=ollama, ollama_model="gpt-oss:120b-cloud")) == []
    monkeypatch.setattr(Ollama, "models", Ollama.models[:2])
    assert llm.resolve_chain(Settings(local_only=True, ollama_host=ollama)) == []


def test_lock_switched_on_while_notes_are_made(tmp_path, cloud):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"local_only": False, "ollama_host": "http://127.0.0.1:9"}))
    writer = llm.FallbackWriter(llm.resolve_chain(Settings.load(f)))
    cloud.clear()
    ask = lambda: writer.generate(lambda mode: llm.Request("x", [], tmp_path))  # noqa: E731
    assert ask() and cloud == ["claude-code"]
    f.write_text(json.dumps({"local_only": True}))
    assert ask() is None and cloud == ["claude-code"]
