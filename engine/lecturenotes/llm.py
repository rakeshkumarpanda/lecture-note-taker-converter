"""The AI that writes the notes.

Order when the backend is "auto":
  1. Claude, through Claude Code signed in with a Claude subscription (no extra cost)
  2. ChatGPT, through OpenAI's Codex CLI signed in with a ChatGPT subscription
  3. Gemini, through the Gemini CLI with a key from Google AI Studio (free to get)
  4. A free local model through Ollama
  5. The Claude API, when the user has added an API key
When the user picks one AI in the app, that one goes first and the rest follow.

If one fails during a run, the next one takes over, so a run never stops just
because an AI is missing. With "only on this computer" on, just number 4 is allowed, and that
is checked again before every request. With no AI at all, the engine still builds notes from
the transcript and slides (see notes.basic_notes).
"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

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
    on_this_computer = False    # True only when nothing leaves the computer
    s = Settings()

    def available(self) -> tuple[bool, str]:
        raise NotImplementedError

    def generate(self, req: Request) -> str:
        raise NotImplementedError


# ---------------------------------------------------------------- command line AI tools
@dataclass
class Tool:
    cmd: list[str]
    env: dict

    def run(self, args: list[str], timeout: int, **kw) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        # A None value (null from the app) means the variable is removed.
        for k, v in {**self.env, **kw.pop("env_extra", {})}.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        if "input" not in kw:
            kw.setdefault("stdin", subprocess.DEVNULL)
        return subprocess.run(self.cmd + args, capture_output=True, text=True, timeout=timeout, env=env,
                              encoding="utf-8", errors="replace", **kw)


_COMMON_DIRS = [Path.home() / ".local/bin", Path.home() / ".claude/local", Path.home() / "AppData/Roaming/npm",
                Path("/opt/homebrew/bin"), Path("/usr/local/bin")]


def find_tool(name: str, env_var: str = "") -> Tool | None:
    """Find an AI command line tool.

    The desktop app installs tools into its own folder and passes their location
    as LNC_TOOL_<NAME> (JSON: {"cmd": [...], "env": {...}}). A tool installed by
    the user on PATH is used too.
    """
    raw = os.environ.get(f"LNC_TOOL_{name.upper()}")
    if raw:
        try:
            data = json.loads(raw)
            if data.get("cmd") and Path(data["cmd"][-1]).exists():
                return Tool(list(data["cmd"]), dict(data.get("env", {})))
        except Exception:
            pass
    if env_var and os.environ.get(env_var) and Path(os.environ[env_var]).exists():
        return Tool([os.environ[env_var]], {})
    found = shutil.which(name)
    if found:
        return Tool([found], {})
    for d in _COMMON_DIRS:
        for cand in (d / name, d / f"{name}.cmd", d / f"{name}.exe"):
            if cand.exists():
                return Tool([str(cand)], {})
    return None


# ---------------------------------------------------------------- Claude Code
class ClaudeCodeBackend(Backend):
    name = "claude-code"
    label = "Claude (your Claude subscription)"
    image_mode = "files"

    def __init__(self, s: Settings):
        self.s = s
        self.tool = find_tool("claude", "CLAUDE_CODE_BIN")

    def available(self) -> tuple[bool, str]:
        if not self.tool:
            return False, "not installed"
        try:
            proc = self.tool.run(["auth", "status", "--json"], timeout=30)
            info = json.loads(proc.stdout or "{}")
        except Exception as exc:
            return False, f"could not check sign-in ({exc})"
        if not info.get("loggedIn"):
            return False, "not signed in"
        return True, f"signed in ({info.get('authMethod', 'unknown')})"

    def generate(self, req: Request) -> str:
        args = ["-p", "--output-format", "json", "--no-session-persistence",
                "--tools", "Read", "--allowedTools", "Read", "--add-dir", str(req.workdir)]
        if self.s.claude_model:
            args += ["--model", self.s.claude_model]
        if self.s.claude_effort:
            args += ["--effort", self.s.claude_effort]
        try:
            # Make sure the subscription is used, not an API key that happens to be set.
            proc = self.tool.run(args, timeout=self.s.claude_timeout, input=req.prompt, cwd=str(req.workdir),
                                 env_extra={"ANTHROPIC_API_KEY": None})
        except subprocess.TimeoutExpired as exc:
            raise BackendError("Claude took too long") from exc
        out = (proc.stdout or "").strip()
        try:
            data = json.loads(out.splitlines()[-1] if out else "{}")
        except json.JSONDecodeError:
            data = {}
        if proc.returncode != 0 or data.get("is_error") or not data.get("result"):
            detail = data.get("result") or (proc.stderr or "").strip()[-400:] or out[-400:]
            raise BackendError(f"Claude failed: {detail}")
        return str(data["result"])


# ---------------------------------------------------------------- ChatGPT (Codex CLI)
class ChatGPTBackend(Backend):
    """ChatGPT Plus, Pro, Business or Edu, through OpenAI's Codex CLI signed in with ChatGPT."""
    name = "chatgpt"
    label = "ChatGPT (your ChatGPT subscription)"
    image_mode = "attached"

    def __init__(self, s: Settings):
        self.s = s
        self.tool = find_tool("codex", "CODEX_BIN")

    def available(self) -> tuple[bool, str]:
        if not self.tool:
            return False, "not installed"
        try:
            proc = self.tool.run(["login", "status"], timeout=30)
        except Exception as exc:
            return False, f"could not check sign-in ({exc})"
        text = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode == 0 and "logged in" in text.lower() and "not logged in" not in text.lower():
            return True, text.strip().splitlines()[0][:80] if text.strip() else "signed in"
        return False, "not signed in"

    def generate(self, req: Request) -> str:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "answer.md"
            # "-" = read the prompt from standard input. It goes first, because --image takes several values.
            args = ["exec", "-", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only",
                    "--cd", str(req.workdir), "--output-last-message", str(out_file)]
            if self.s.chatgpt_model:
                args += ["--model", self.s.chatgpt_model]
            if self.s.chatgpt_effort:
                args += ["-c", f"model_reasoning_effort={self.s.chatgpt_effort}"]
            for img in req.images[:10]:
                args += ["--image", str(img)]
            try:
                proc = self.tool.run(args, timeout=self.s.claude_timeout, input=req.prompt, cwd=str(req.workdir),
                                     env_extra={"OPENAI_API_KEY": None})
            except subprocess.TimeoutExpired as exc:
                raise BackendError("ChatGPT took too long") from exc
            text = out_file.read_text(encoding="utf-8", errors="replace").strip() if out_file.exists() else ""
            if proc.returncode != 0 or not text:
                raise BackendError(f"ChatGPT failed: {(proc.stderr or proc.stdout or '').strip()[-400:]}")
            return text


# ---------------------------------------------------------------- Gemini (Gemini CLI)
class GeminiBackend(Backend):
    """Google Gemini through the Gemini CLI, with a key from Google AI Studio."""
    name = "gemini"
    label = "Gemini (your key)"
    image_mode = "files"

    def __init__(self, s: Settings):
        self.s = s
        self.tool = find_tool("gemini", "GEMINI_BIN")

    def available(self) -> tuple[bool, str]:
        if not self.tool:
            return False, "not installed"
        # Google does not let other programs use a Google plan sign-in of the Gemini CLI, and can
        # close the account of someone who does. So only a key from Google AI Studio is used.
        if self.s.gemini_api_key or os.environ.get("GEMINI_API_KEY"):
            return True, "using your Gemini key"
        return False, "no Gemini key yet"

    def generate(self, req: Request) -> str:
        import re

        # Gemini reads files named with @ in the prompt, so slide pictures are attached that way.
        paths = re.findall(r"PATH: (\S+)", req.prompt)[:12]
        head = "Follow the instructions given on standard input exactly."
        if paths:
            head += " Slide pictures for this part: " + " ".join(f"@{p}" for p in paths)
        args = ["-p", head]
        if self.s.gemini_model:
            args += ["-m", self.s.gemini_model]
        # Without this it refuses to run in a folder it has not asked about.
        extra = {"GEMINI_CLI_TRUST_WORKSPACE": "true"}
        if self.s.gemini_api_key:
            extra["GEMINI_API_KEY"] = self.s.gemini_api_key
        try:
            proc = self.tool.run(args, timeout=self.s.claude_timeout, input=req.prompt, cwd=str(req.workdir),
                                 env_extra=extra)
        except subprocess.TimeoutExpired as exc:
            raise BackendError("Gemini took too long") from exc
        text = (proc.stdout or "").strip()
        if proc.returncode != 0 or not text:
            raise BackendError(f"Gemini failed: {(proc.stderr or '').strip()[-400:]}")
        return text


# ---------------------------------------------------------------- Ollama
PREFERRED_OLLAMA = ["qwen3", "gemma3", "llama3.3", "qwen2.5", "llama3.1", "mistral-small", "phi4", "llama3.2",
                    "mistral", "gemma2"]
VISION_HINTS = ("vl", "vision", "llava", "gemma3", "minicpm-v", "moondream", "llama4")


class OllamaBackend(Backend):
    name = "ollama"
    label = "free local AI (Ollama)"
    on_this_computer = True

    def __init__(self, s: Settings):
        self.s = s
        self.model = s.ollama_model
        self.host = s.ollama_host.rstrip("/")
        self.web = requests.Session()
        self.here = (urlsplit(self.host).hostname or "") in ("localhost", "127.0.0.1", "::1", "0.0.0.0")
        if self.here:
            self.web.trust_env = False       # a proxy set for the internet must not see it

    @property
    def image_mode(self) -> str:  # type: ignore[override]
        return "attached" if any(h in (self.model or "").lower() for h in VISION_HINTS) else "text"

    def _installed(self) -> list[str]:
        r = self.web.get(f"{self.host}/api/tags", timeout=5, allow_redirects=not self.s.local_only)
        r.raise_for_status()
        models = r.json().get("models", [])
        if self.s.local_only:
            models = [m for m in models if not self.runs_elsewhere(m)]
        return [m["name"] for m in models]

    @staticmethod
    def runs_elsewhere(model: dict) -> bool:
        """Ollama also lists models that run on its own servers. Their names end in "cloud"."""
        return bool(model.get("remote_host") or model.get("remote_model")) or model["name"].lower().endswith("cloud")

    def available(self) -> tuple[bool, str]:
        if self.s.local_only and not self.here:
            return False, "Ollama is set to another computer, which is not allowed now"
        try:
            names = self._installed()
        except Exception:
            return False, "Ollama is not running (install from https://ollama.com)"
        if not names:
            return False, "Ollama is running but has no AI model yet"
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
        if self.s.ollama_think in ("on", "off"):
            body["think"] = self.s.ollama_think == "on"
        try:
            r = self.web.post(f"{self.host}/api/chat", json=body, timeout=self.s.ollama_timeout,
                              allow_redirects=not self.s.local_only)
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
        if self.s.anthropic_effort:
            body["output_config"] = {"effort": self.s.anthropic_effort}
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
    on_this_computer = True
    image_mode = "files"

    def __init__(self, s: Settings | None = None):
        self.calls: list[Request] = []

    def available(self) -> tuple[bool, str]:
        return True, "mock"

    def generate(self, req: Request) -> str:
        self.calls.append(req)
        p = req.prompt
        if "making slides to teach from" in p:
            return self._slides(p)
        if "NOTES TO WORK FROM\n" in p:
            name = "cheatsheet" if "CHEATSHEET" in p else "summary"
            return (f"## The lecture in short\n\nA test {name}.\n\n## Topic 1\n\n- We utilize $a^2 + b^2 = c^2$.\n\n"
                    "$$c = \\sqrt{a^2 + b^2}$$\n")
        if "NOTES TO SUM UP\n" in p:
            heads = p.split("exactly as given, then its summary:\n", 1)[1].split("\n\n", 1)[0]
            return "\n\n".join(f"{h}\n\n- Late recap." for h in heads.splitlines())
        if "TITLE:" in p and "Write the parts that go around those notes" in p:
            return ("TITLE: Test Lecture\n\n## Overview\n\n- The lecture covers a test topic.\n\n"
                    "## Concept map\n\n```mermaid\nflowchart LR\n  A[\"Idea\"] --> B[\"Result\"]\n```\n\n"
                    "## Formula sheet\n\n$$E = mc^2$$\n\n## Glossary\n\n| Term | Meaning |\n| --- | --- |\n"
                    "| Energy | The ability to do work |\n\n## Where to go next\n\n- Physics basics\n")
        if p.startswith("You are a careful professor checking study notes"):
            body = p.split("NOTES TO CHECK\n", 1)[1].strip()
            return body.replace("Idea from part", "Checked idea from part")
        if "STUDENT QUESTIONS\n" in p:
            import re
            listed = p.split("\nTOPICS\n", 1)[1].split("\nSTUDENT QUESTIONS\n")
            topic = listed[0].strip().split("\n")[0].lstrip("- ")
            return "\n\n".join(f"=== ANSWER {n} ===\nTOPIC: {topic}\nCOVERED: no\nThe answer to question {n} is $c$."
                               for n in re.findall(r"^QUESTION (\d+) ", listed[1], re.M))
        if "QUESTION\n" in p and "Answer the student's question" in p:
            return "## Answer\n\nThe answer uses $a^2 + b^2 = c^2$. See **Topic 1**."
        if "LECTURES IN THE COURSE\n" in p:
            return ("## How the course fits together\n\n- We utilize the first idea in the second. (Lectures 1 and 2)\n"
                    "- A wrong one. (Lecture 99)\n\n## The big ideas\n\n### Squares\n\n- $a^2 + b^2 = c^2$ (Lecture 1)\n")
        if "NOTES TO TEST\n" in p:
            import re
            topic = re.search(r"^## (.+)$", p.split("NOTES TO TEST\n", 1)[1], re.M).group(1)
            return (f"=== CARD\nTOPIC: {topic}\nQ: What is energy?\nA: The ability to do work.\n\n"
                    f"=== CARD\nTOPIC: {topic}\nQ: What is $c$?\nA: The speed of light.\n\n"
                    f"=== QUIZ\nTOPIC: {topic}\nQ: What does $a^2 + b^2$ equal?\nA: $c$\nB: $c^2$\nC: $2c$\nD: $ab$\n"
                    "ANSWER: B\nWHY: This is the rule for right triangles.\n")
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
                "$c = \\sqrt{9 + 16} = 5$\n\n</details>\n\n"
                f"### Section summary\n\n- Recap of part {n}: $a^2 + b^2 = c^2$.\n")

    @staticmethod
    def _slides(p: str) -> str:
        if "Write the opening and the closing" in p:
            return ("=== concept\ntitle: What you will be able to do\npoint: Explain :: Say what energy is.\n\n"
                    "=== section\ntitle: Recap\n\n=== question\ntitle: Check yourself\nquestion: What is energy?\n"
                    "answer: The ability to do work.\n")
        import re
        head = re.search(r"NOTES\n## (.+)", p)
        img = re.search(r"\]\((assets/[^)]+)\)", p)
        return (f"=== section\ntitle: {head.group(1) if head else 'Topic'}\ntext: What this is about.\n\n"
                "=== concept\ntitle: The main idea\npoint: Idea :: We utilize simple words.\npoint: Reason :: It is clear.\n"
                + (f"image: {img.group(1)}\n" if img else "") + "say: Start with the idea.\n\n"
                "=== formula\ntitle: The formula\nmath: a^2 + b^2 = c^2\nsymbol: $c$ :: the longest side\n\n"
                "=== diagram\ntitle: The flow\nnode: a :: Start\nnode: b :: Is x > 0?\nedge: a -> b\n")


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
    "chatgpt": ChatGPTBackend,
    "gemini": GeminiBackend,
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
    if s.local_only and log:
        log("Only on this computer: no AI on the internet is used.")
    for name in names:
        cls = BACKENDS.get(name)
        if not cls:
            continue
        if s.local_only and not cls.on_this_computer:
            continue
        be = cls(s)
        ok, why = be.available()
        if log:
            log(f"{be.label}: {'ready' if ok else 'not used'} ({why})")
        if ok:
            chain.append(be)
    return chain


class FallbackWriter:
    """Calls the first backend; on failure moves to the next one for the rest of the run.

    A short hiccup (the service is busy, the network dropped) is tried again on the
    same AI after a pause, so one blip does not lose the best AI for the whole run.
    A lasting problem (not signed in, usage limit reached, too slow) moves on at once.
    """

    RETRY_WAITS = (15, 45)
    LASTING = ("usage limit", "limit reached", "limit will reset", "resets at", "not signed in", "not logged in",
               "please log in", "please run /login", "authentication", "unauthorized", "401", "403",
               "credit balance", "quota", "billing", "not installed", "took too long", "not found")
    PASSING = ("overloaded", "529", "500", "502", "503", "504", "econnreset", "connection", "network",
               "temporarily", "try again", "timed out", "socket", "429", "rate limit", "internal server error")

    def __init__(self, chain: list[Backend], log=None, store=None):
        self.chain = list(chain)
        self.store = store           # keeps finished answers on disk, see keep.AnswerStore
        self.reused = 0              # answers taken from disk
        self.failed = 0              # requests no AI could answer
        self.log = log or (lambda m: None)
        self.used: list[str] = []

    @property
    def current(self) -> Backend | None:
        return self.chain[0] if self.chain else None

    @classmethod
    def passing(cls, exc: Exception) -> bool:
        text = str(exc).lower()
        if any(w in text for w in cls.LASTING):
            return False
        return any(w in text for w in cls.PASSING)

    def generate(self, build) -> str | None:
        """`build(image_mode)` returns the Request, so the prompt matches each AI's image support."""
        # The text form of the prompt is the same for every AI, so a part stays finished
        # when the next run uses another one.
        key = build("text").prompt if self.store else ""
        kept = self.store.get(key) if self.store else None
        if kept:
            self.reused += 1
            self._mark_used(kept[1])
            return kept[0]
        while self.chain:
            be = self.chain[0]
            # The lock can be switched on while notes are being made.
            if not be.on_this_computer and be.s.locked_now():
                self.log(f"{be.label} is not used any more, because only this computer may be used now.")
                self.chain.pop(0)
                continue
            for attempt, wait in enumerate((*self.RETRY_WAITS, None)):
                try:
                    text = be.generate(build(be.image_mode))
                    self._mark_used(be.label)
                    if self.store:
                        self.store.put(key, text, be.label)
                    return text
                except Exception as exc:
                    if wait is not None and self.passing(exc) and (be.on_this_computer or not be.s.locked_now()):
                        self.log(f"{be.label} had a short problem ({str(exc)[:160]}). Trying again in {wait} seconds.")
                        time.sleep(wait)
                        continue
                    self.log(f"{be.label} failed ({str(exc)[:300]}). Switching to the next AI.")
                    self.chain.pop(0)
                    break
        self.failed += 1
        return None

    def _mark_used(self, label: str) -> None:
        if label not in self.used:
            self.used.append(label)
