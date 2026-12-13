"""The AI that writes the notes.

Order when the backend is "auto":
  1. Claude Code on this computer, signed in with a Claude subscription (no extra cost)
  2. A free local model through Ollama
  3. The Claude API, when the user has added an API key

If one fails during a run, the next one takes over, so a run never stops just
because an AI is missing. With no AI at all, the engine still builds notes from
the transcript and slides (see notes.basic_notes).
"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import requests

from .config import Settings


class BackendError(RuntimeError):
    pass


@dataclass
class Request:
    prompt: str
    images: list[Path]          # absolute paths of slide images for this request
    workdir: Path               # notes output folder (image paths in the prompt are relative to it)


class Backend:
    name = "base"
    label = "AI"
    image_mode = "text"         # 'files', 'attached' or 'text'

    def available(self) -> tuple[bool, str]:
        raise NotImplementedError

    def generate(self, req: Request) -> str:
        raise NotImplementedError


# ---------------------------------------------------------------- Claude Code
def _claude_bin() -> str | None:
    env = os.environ.get("CLAUDE_CODE_BIN")
    if env and Path(env).exists():
        return env
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for cand in (home / ".claude/local/claude", home / ".local/bin/claude",
                 home / "AppData/Roaming/npm/claude.cmd", Path("/opt/homebrew/bin/claude"),
                 Path("/usr/local/bin/claude")):
        if cand.exists():
            return str(cand)
    return None


class ClaudeCodeBackend(Backend):
    name = "claude-code"
    label = "Claude (your Claude subscription, through Claude Code)"
    image_mode = "files"

    def __init__(self, s: Settings):
        self.s = s
        self.bin = _claude_bin()

    def available(self) -> tuple[bool, str]:
        if not self.bin:
            return False, "Claude Code is not installed"
        try:
            proc = subprocess.run([self.bin, "auth", "status", "--json"], capture_output=True, text=True, timeout=30)
            info = json.loads(proc.stdout or "{}")
        except Exception as exc:
            return False, f"could not check Claude Code sign-in ({exc})"
        if not info.get("loggedIn"):
            return False, "Claude Code is not signed in (run: claude auth login)"
        return True, f"signed in ({info.get('authMethod', 'unknown')})"

    def generate(self, req: Request) -> str:
        cmd = [self.bin, "-p", "--output-format", "json", "--no-session-persistence",
               "--tools", "Read", "--allowedTools", "Read", "--add-dir", str(req.workdir)]
        if self.s.claude_model:
            cmd += ["--model", self.s.claude_model]
        env = dict(os.environ)
        # Make sure the subscription is used, not an API key that happens to be set.
        env.pop("ANTHROPIC_API_KEY", None)
        try:
            proc = subprocess.run(cmd, input=req.prompt, capture_output=True, text=True, cwd=str(req.workdir),
                                  timeout=self.s.claude_timeout, env=env, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            raise BackendError("Claude Code took too long") from exc
        out = (proc.stdout or "").strip()
        try:
            data = json.loads(out.splitlines()[-1] if out else "{}")
        except json.JSONDecodeError:
            data = {}
        if proc.returncode != 0 or data.get("is_error") or not data.get("result"):
            detail = data.get("result") or proc.stderr.strip()[-400:] or out[-400:]
            raise BackendError(f"Claude Code failed: {detail}")
        return str(data["result"])


# ---------------------------------------------------------------- Ollama
PREFERRED_OLLAMA = ["qwen3", "gemma3", "llama3.3", "qwen2.5", "llama3.1", "mistral-small", "phi4", "llama3.2",
                    "mistral", "gemma2"]
VISION_HINTS = ("vl", "vision", "llava", "gemma3", "minicpm-v", "moondream", "llama4")


class OllamaBackend(Backend):
    name = "ollama"
    label = "free local AI (Ollama)"

    def __init__(self, s: Settings):
        self.s = s
        self.model = s.ollama_model
        self.host = s.ollama_host.rstrip("/")

    @property
    def image_mode(self) -> str:  # type: ignore[override]
        return "attached" if any(h in (self.model or "").lower() for h in VISION_HINTS) else "text"

    def _installed(self) -> list[str]:
        r = requests.get(f"{self.host}/api/tags", timeout=5)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]

    def available(self) -> tuple[bool, str]:
        try:
            names = self._installed()
        except Exception:
            return False, "Ollama is not running (install from https://ollama.com)"
        if not names:
            return False, "Ollama has no models (run: ollama pull qwen3:8b)"
        if self.model and not any(n == self.model or n.split(":")[0] == self.model for n in names):
            return False, f"Ollama model {self.model} is not installed"
        if not self.model:
            self.model = self.pick(names)
        self.label = f"free local AI (Ollama, {self.model})"
        return True, self.model

    @staticmethod
    def pick(names: list[str]) -> str:
        chat = [n for n in names if "embed" not in n.lower()]
        for fam in PREFERRED_OLLAMA:
            matches = [n for n in chat if n.lower().startswith(fam)]
            if matches:
                return sorted(matches)[0]
        return (chat or names)[0]

    def generate(self, req: Request) -> str:
        msg: dict = {"role": "user", "content": req.prompt}
        if self.image_mode == "attached" and req.images:
            msg["images"] = [_b64_image(p, 1280) for p in req.images[:8]]
        body = {"model": self.model, "messages": [msg], "stream": False,
                "options": {"num_ctx": 32768, "temperature": 0.3}}
        try:
            r = requests.post(f"{self.host}/api/chat", json=body, timeout=self.s.ollama_timeout)
            r.raise_for_status()
            text = r.json().get("message", {}).get("content", "")
        except Exception as exc:
            raise BackendError(f"Ollama failed: {exc}") from exc
        # Reasoning models wrap their thinking in <think> tags. Drop it.
        if "</think>" in text:
            text = text.split("</think>", 1)[1]
        if not text.strip():
            raise BackendError("Ollama returned an empty answer")
        return text.strip()


# ---------------------------------------------------------------- Claude API
class AnthropicAPIBackend(Backend):
    name = "anthropic-api"
    label = "Claude API (your API key)"
    image_mode = "attached"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self, s: Settings):
        self.s = s

    def available(self) -> tuple[bool, str]:
        if not self.s.anthropic_api_key:
            return False, "no Claude API key set"
        return True, self.s.anthropic_model

    def generate(self, req: Request) -> str:
        content: list[dict] = []
        for p in req.images[:20]:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                         "data": _b64_image(p, 1568)}})
        content.append({"type": "text", "text": req.prompt})
        body = {"model": self.s.anthropic_model, "max_tokens": 16000,
                "messages": [{"role": "user", "content": content}]}
        headers = {"x-api-key": self.s.anthropic_api_key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        try:
            r = requests.post(self.url, json=body, headers=headers, timeout=600)
        except Exception as exc:
            raise BackendError(f"Claude API failed: {exc}") from exc
        if r.status_code != 200:
            raise BackendError(f"Claude API error {r.status_code}: {r.text[:300]}")
        data = r.json()
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()


# ---------------------------------------------------------------- test double
class MockBackend(Backend):
    """Writes predictable notes. Used by the tests and by --backend mock."""
    name = "mock"
    label = "test AI"
    image_mode = "files"

    def __init__(self, s: Settings | None = None):
        self.calls: list[Request] = []

    def available(self) -> tuple[bool, str]:
        return True, "mock"

    def generate(self, req: Request) -> str:
        self.calls.append(req)
        p = req.prompt
        if "TITLE:" in p and "Write the parts that go around those notes" in p:
            return ("TITLE: Test Lecture\n\n## Overview\n\n- The lecture covers a test topic.\n\n"
                    "## Concept map\n\n```mermaid\nflowchart LR\n  A[\"Idea\"] --> B[\"Result\"]\n```\n\n"
                    "## Formula sheet\n\n$$E = mc^2$$\n\n## Glossary\n\n| Term | Meaning |\n| --- | --- |\n"
                    "| Energy | The ability to do work |\n\n## Self-test quiz\n\n1. What is energy?\n\n"
                    "<details><summary>Show answer</summary>\n\nThe ability to do work.\n\n</details>\n\n"
                    "## Where to go next\n\n- Physics basics\n")
        if p.startswith("You are a careful professor checking study notes"):
            body = p.split("NOTES TO CHECK\n", 1)[1].strip()
            return body.replace("Idea from part", "Checked idea from part")
        if "QUESTION\n" in p and "Answer the student's question" in p:
            return "## Answer\n\nThe answer uses $a^2 + b^2 = c^2$. See **Topic 1**."
        if "flashcards" in p:
            return "What is energy?\tThe ability to do work.\nWhat is c?\tThe speed of light."
        import re
        part = re.search(r"This is part (\d+)", p)
        n = part.group(1) if part else "1"
        imgs = re.findall(r"PATH: (\S+)", p)
        img_md = "\n\n".join(f"![Slide]({i})" for i in imgs[:2])
        return (f"## Topic {n}\n\n### Key ideas\n\n- Idea from part {n}. We utilize simple words.\n\n{img_md}\n\n"
                "### Formulas and proofs\n\n$$a^2 + b^2 = c^2$$\n\n"
                "### Diagrams and decision trees\n\n```mermaid\nflowchart TD\n  A[\"Start\"] --> B{\"Is x > 0?\"}\n"
                "  B -->|yes| C[\"Positive\"]\n  B -->|no| D[\"Not positive\"]\n```\n\n"
                "### Code\n\n```python\nprint('hello')\n```\n\n"
                "### Practice problems\n\n1. Find c when a = 3 and b = 4.\n\n<details><summary>Show solution</summary>\n\n"
                "$c = \\sqrt{9 + 16} = 5$\n\n</details>\n")


# ---------------------------------------------------------------- helpers
def _b64_image(path: Path, max_side: int) -> str:
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


BACKENDS = {
    "claude-code": ClaudeCodeBackend,
    "ollama": OllamaBackend,
    "anthropic-api": AnthropicAPIBackend,
    "mock": MockBackend,
}


def resolve_chain(s: Settings, log=None) -> list[Backend]:
    """All usable backends, best first. An empty list means 'no AI available'."""
    if s.backend == "none":
        return []
    names = s.backend_order if s.backend == "auto" else [s.backend] + [n for n in s.backend_order if n != s.backend]
    chain: list[Backend] = []
    for name in names:
        cls = BACKENDS.get(name)
        if not cls:
            continue
        be = cls(s)
        ok, why = be.available()
        if log:
            log(f"{be.label}: {'ready' if ok else 'not used'} ({why})")
        if ok:
            chain.append(be)
    return chain


class FallbackWriter:
    """Calls the first backend; on failure moves to the next one for the rest of the run."""

    def __init__(self, chain: list[Backend], log=None):
        self.chain = list(chain)
        self.log = log or (lambda m: None)
        self.used: list[str] = []

    @property
    def current(self) -> Backend | None:
        return self.chain[0] if self.chain else None

    def generate(self, build) -> str | None:
        """`build(image_mode)` returns the Request, so the prompt matches each AI's image support."""
        while self.chain:
            be = self.chain[0]
            try:
                text = be.generate(build(be.image_mode))
                if be.label not in self.used:
                    self.used.append(be.label)
                return text
            except Exception as exc:
                self.log(f"{be.label} failed ({exc}). Switching to the next AI.")
                self.chain.pop(0)
        return None
