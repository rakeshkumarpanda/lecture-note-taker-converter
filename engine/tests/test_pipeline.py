import http.server
import json
import os
import stat
import sys
import threading
from pathlib import Path

import pymupdf as fitz
import pytest
from conftest import FFMPEG, write_video

from lecturenotes import llm
from lecturenotes.config import Settings
from lecturenotes.pipeline import run
from lecturenotes.progress import Silent

needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")


def make_pdf(path: Path, pages: list[str]) -> Path:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 100), text, fontsize=24)
        page.draw_rect(fitz.Rect(72, 200, 300, 400), color=(0, 0, 1))
    doc.save(path)
    return path


def make_docx(path: Path) -> Path:
    import docx

    d = docx.Document()
    d.add_paragraph("Reading list: Euclid's Elements, Book I, Proposition 47.")
    d.save(path)
    return path


@needs_ffmpeg
def test_full_run_with_mock_ai(tmp_path, fake_whisper):
    video = write_video(tmp_path / "lecture.mp4", [("Pythagoras", 6), ("Proof", 8), ("Code", 8)])
    pdf = make_pdf(tmp_path / "slides.pdf", ["Right triangles", "a^2 + b^2 = c^2"])
    doc = make_docx(tmp_path / "reading.docx")
    out = tmp_path / "out"
    mock = llm.MockBackend()
    meta = run([str(video), str(pdf), str(doc)], out, Settings(), Silent(), backend_override=mock)

    md = (out / "notes.md").read_text()
    html = (out / "notes.html").read_text()
    assert meta["title"] == "Test Lecture"
    assert md.startswith("# Test Lecture")
    assert "## Overview" in md and "## Glossary" in md and "## Self-test quiz" in md
    assert "## Topic 1" in md
    assert "utilize" not in md                       # plain English pass ran
    assert "## Appendix: full transcript" in md
    assert "Student" in md
    assert meta["slides"] == 5 and meta["questions"] >= 1
    assert '<pre class="mermaid">' in html and 'class="math' in html
    assert (out / "flashcards.txt").read_text().startswith("What is energy?\t")
    for img in [l.split("](")[1].rstrip(")") for l in md.splitlines() if l.startswith("![")]:
        assert (out / img).exists()
    # The AI saw the slides, the questions and the reading list
    first = mock.calls[0].prompt
    assert "PATH: assets/slide_001.png" in first
    assert "Why does it only work for right triangles?" in first
    assert any("Euclid" in c.prompt for c in mock.calls)
    assert not (out / ".work").exists()


@needs_ffmpeg
def test_recording_folder_with_mic_and_bookmarks(tmp_path, fake_whisper):
    rec = tmp_path / "rec"
    rec.mkdir()
    write_video(rec / "screen.webm", [("Intro", 4), ("Details", 4)])
    import subprocess
    for name in ("meeting.webm", "mic.webm"):
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=5",
                        "-c:a", "libopus", str(rec / name)], check=True)
    (rec / "session.json").write_text(json.dumps({
        "title": "Networks week 3",
        "files": {"meeting": "meeting.webm", "mic": "mic.webm", "screen": "screen.webm"},
        "bookmarks": [{"time": 10, "label": "Exam hint"}],
        "voiceSpans": [{"start": 28, "end": 35}]}))
    out = tmp_path / "out"
    mock = llm.MockBackend()
    meta = run([str(rec)], out, Settings(), Silent(), backend_override=mock)
    md = (out / "notes.md").read_text()
    assert md.startswith("# Networks week 3")
    assert "Exam hint" in md
    assert "Me:** Can you repeat the formula" in md
    assert meta["slides"] == 2
    assert "MOMENTS THE USER MARKED" in mock.calls[0].prompt
    assert "THE NOTE-TAKER SPOKE IN THIS PART" in mock.calls[0].prompt
    assert "**My answer:**" in mock.calls[0].prompt


def test_voice_switch_keeps_only_switched_on_speech(tmp_path, fake_whisper):
    import subprocess
    rec = tmp_path / "rec"
    rec.mkdir()
    for name in ("meeting.webm", "mic.webm"):
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=300:duration=5",
                        "-c:a", "libopus", str(rec / name)], check=True)
    # The fake mic speech is at 30-33 s, but the switch was only on at 100-110 s.
    (rec / "session.json").write_text(json.dumps({"title": "x", "files": {"meeting": "meeting.webm", "mic": "mic.webm"},
                                                  "voiceSpans": [{"start": 100, "end": 110}]}))
    out = tmp_path / "out"
    run([str(rec)], out, Settings(backend="none"), Silent())
    assert "Can you repeat the formula" not in (out / "notes.md").read_text()


def test_no_ai_still_makes_notes(tmp_path):
    srt = tmp_path / "class.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:04,000\nProf: Sorting puts items in order.\n\n"
                   "2\n00:00:05,000 --> 00:00:08,000\nStudent: Why is merge sort stable?\n\n"
                   "3\n00:00:09,000 --> 00:00:12,000\nProf: Because equal items keep their order when merged.\n")
    out = tmp_path / "out"
    meta = run([str(srt)], out, Settings(backend="none"), Silent())
    md = (out / "notes.md").read_text()
    assert "No AI was available" in md
    assert "Why is merge sort stable?" in md and "### Questions from the lecture" in md
    assert meta["ai_parts"] == 0 and (out / "notes.html").exists()


class Boom(llm.Backend):
    name = "boom"
    label = "broken AI"

    def available(self):
        return True, ""

    def generate(self, req):
        raise llm.BackendError("down")


def test_fallback_moves_to_next_ai(tmp_path):
    notes = []
    w = llm.FallbackWriter([Boom(), llm.MockBackend()], notes.append)
    text = w.generate(lambda mode: llm.Request("This is part 1", [], tmp_path))
    assert "Topic 1" in text and w.used == ["test AI"]
    assert "broken AI failed" in notes[0]
    w2 = llm.FallbackWriter([Boom()])
    assert w2.generate(lambda mode: llm.Request("x", [], tmp_path)) is None


def fake_cli(tmp_path, body: str) -> Path:
    """A stand-in `claude` command that works on Windows, Mac and Linux."""
    script = tmp_path / "fake_claude.py"
    script.write_text(body)
    if os.name == "nt":
        cmd = tmp_path / "claude.cmd"
        cmd.write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        return cmd
    exe = tmp_path / "claude"
    exe.write_text(f"#!{sys.executable}\n" + body)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def test_auto_order_prefers_claude_code(tmp_path, monkeypatch):
    fake = fake_cli(tmp_path, f"""import json, sys
if sys.argv[1:3] == ['auth', 'status']:
    print(json.dumps({{"loggedIn": True, "authMethod": "claude.ai"}}))
    sys.exit(0)
prompt = sys.stdin.read()
assert '-p' in sys.argv and '--tools' in sys.argv
a = sys.argv
extra = a[a.index('--model') + 1] + '/' + a[a.index('--effort') + 1]
print(json.dumps({{"type": "result", "is_error": False, "result": "## From Claude\\n\\n- ok " + extra + " " + str(len(prompt))}}))
""")
    monkeypatch.setenv("CLAUDE_CODE_BIN", str(fake))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("LNC_GEMINI_HOME", str(tmp_path / "nohome"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = Settings(ollama_host="http://127.0.0.1:9", claude_model="opus", claude_effort="xhigh")
    chain = llm.resolve_chain(s)
    assert [b.name for b in chain] == ["claude-code"]
    out = chain[0].generate(llm.Request("hello", [], tmp_path))
    assert out.startswith("## From Claude") and "opus/xhigh" in out


def test_claude_code_not_signed_in_falls_to_ollama(tmp_path, monkeypatch):
    fake = fake_cli(tmp_path, "import json\nprint(json.dumps({'loggedIn': False}))\n")
    monkeypatch.setenv("CLAUDE_CODE_BIN", str(fake))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("LNC_GEMINI_HOME", str(tmp_path / "nohome"))

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj):
            data = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send({"models": [{"name": "nomic-embed-text:latest"}, {"name": "llama3.2:3b"},
                                   {"name": "qwen3:8b"}]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self._send({"message": {"content": f"<think>hmm</think>## Local\n\nmodel {body['model']}"}})

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s = Settings(ollama_host=f"http://127.0.0.1:{srv.server_port}", anthropic_api_key="")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        chain = llm.resolve_chain(s)
        assert [b.name for b in chain] == ["ollama"]
        assert chain[0].model == "qwen3:8b"
        assert chain[0].generate(llm.Request("x", [], tmp_path)) == "## Local\n\nmodel qwen3:8b"
    finally:
        srv.shutdown()


def test_cli_doctor_and_process(tmp_path, capsys):
    from lecturenotes.cli import main

    assert main(["doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert "claude-code" in report["ai"]
    txt = tmp_path / "lecture_transcript.txt"
    txt.write_text("[00:00:01] Prof: Hello.\n[00:00:04] Prof: Recursion calls itself.\n")
    code = main(["process", str(txt), "-o", str(tmp_path / "o"), "--backend", "mock", "--json"])
    lines = [json.loads(l) for l in capsys.readouterr().out.splitlines()]
    assert code == 0 and lines[-1]["type"] == "done"
    assert lines[-1]["out_dir"].endswith("o")


def test_review_pass_and_ask(tmp_path, capsys):
    from lecturenotes.cli import main

    srt = tmp_path / "class.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:04,000\nProf: Triangles have three sides.\n")
    out = tmp_path / "out"
    mock = llm.MockBackend()
    run([str(srt)], out, Settings(review="on"), Silent(), backend_override=mock)
    md = (out / "notes.md").read_text()
    assert "Checked idea from part 1" in md
    assert any(c.prompt.startswith("You are a careful professor") for c in mock.calls)

    assert main(["ask", str(out), "Why is c longest?", "--backend", "mock", "--json"]) == 0
    ans = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert ans["type"] == "answer" and "a^2" in ans["markdown"]
    assert "Why is c longest?" in (out / "questions_and_answers.md").read_text()


def test_chatgpt_and_gemini_backends(tmp_path, monkeypatch):
    codex_dir = tmp_path / "codex"
    codex_dir.mkdir()
    codex = fake_cli(codex_dir, """import sys
args = sys.argv[1:]
if args[:2] == ['login', 'status']:
    print('Logged in using ChatGPT')
    sys.exit(0)
assert args[:2] == ['exec', '-'] and '--sandbox' in args
prompt = sys.stdin.read()
out = args[args.index('--output-last-message') + 1]
imgs = [args[i + 1] for i, a in enumerate(args) if a == '--image']
cfg = args[args.index('-c') + 1] if '-c' in args else ''
model = args[args.index('--model') + 1] if '--model' in args else ''
open(out, 'w').write('## From ChatGPT\\n\\nimages ' + str(len(imgs)) + ' ' + model + ' ' + cfg + ' prompt ' + str(len(prompt)))
""")
    gem_dir = tmp_path / "gem"
    gem_dir.mkdir()
    gemini = fake_cli(gem_dir, """import sys
head = sys.argv[sys.argv.index('-p') + 1]
body = sys.stdin.read()
print('## From Gemini\\n\\n' + str(head.count('@assets/')) + ' pictures, ' + str(len(body)))
""")
    home = tmp_path / "home" / ".gemini"
    home.mkdir(parents=True)
    (home / "oauth_creds.json").write_text("{}")
    monkeypatch.setenv("LNC_GEMINI_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LNC_TOOL_CODEX", json.dumps({"cmd": [str(codex)], "env": {}}))
    monkeypatch.setenv("LNC_TOOL_GEMINI", json.dumps({"cmd": [str(gemini)], "env": {"X": "1"}}))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.delenv("CLAUDE_CODE_BIN", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    img = tmp_path / "a.png"
    img.write_bytes(b"x")

    s = Settings(backend="gemini", ollama_host="http://127.0.0.1:9", chatgpt_model="gpt-x", chatgpt_effort="high")
    chain = llm.resolve_chain(s)
    assert [b.name for b in chain] == ["gemini", "chatgpt"]
    g = chain[0].generate(llm.Request("PATH: assets/s1.png and PATH: assets/s2.png", [], tmp_path))
    assert g.startswith("## From Gemini") and "2 pictures" in g
    c = chain[1].generate(llm.Request("hello", [img], tmp_path))
    assert c.startswith("## From ChatGPT") and "images 1" in c
    assert "gpt-x model_reasoning_effort=high" in c
