"""Settings for one run. Every field can come from a JSON file or the CLI."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class Settings:
    # Which AI writes the notes: auto, claude-code, chatgpt, gemini, ollama, anthropic-api, none, mock
    backend: str = "auto"
    # Order tried when backend is auto. Subscriptions first, free local AI next.
    backend_order: list[str] = field(default_factory=lambda: ["claude-code", "chatgpt", "gemini", "ollama",
                                                              "anthropic-api"])
    claude_model: str = ""                     # empty = Claude Code default
    claude_effort: str = ""                    # empty = default, or low, medium, high, xhigh, max
    chatgpt_model: str = ""                    # empty = Codex default
    chatgpt_effort: str = ""                   # empty = default, or a level the model supports
    gemini_model: str = ""                     # empty = Gemini CLI default
    gemini_api_key: str = ""
    ollama_model: str = ""                     # empty = best installed model
    ollama_host: str = "http://localhost:11434"
    ollama_think: str = ""                     # empty = model default, "on" or "off"
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_effort: str = ""                 # empty = default, or low, medium, high, max
    anthropic_api_key: str = ""                # falls back to ANTHROPIC_API_KEY

    local_only: bool = False                   # never send anything to an AI on the internet
    source: str = ""                           # the settings file, read again by locked_now()

    board_capture: bool = True                 # also save full boards (handwriting, drawn diagrams)
    whisper_model: str = "auto"                # auto, tiny, base, small, medium, large-v3
    language: str = ""                         # empty = detect, "hinglish" = Hindi and English mixed
    notes_language: str = "English"            # language the notes are written in
    diarize: bool = False                      # pyannote speaker labels (needs HF_TOKEN)

    slide_sample_seconds: float = 1.0
    slide_change_threshold: float = 0.2        # percent of pixels that must change to count as a new slide
    max_section_chars: int = 14000             # transcript size per AI request
    depth: str = "deep"                        # quick, standard, deep
    include_transcript: bool = True            # add full transcript as an appendix
    include_flashcards: bool = True
    plain_english_pass: bool = True
    # Second AI pass that checks maths, proofs and answers. auto = on for Claude, off for slow local AI.
    review: str = "auto"                       # auto, on, off
    custom_instructions: str = ""              # extra words added to the prompt

    ffmpeg: str = ""                           # path to ffmpeg; empty = search PATH
    claude_timeout: int = 900                  # seconds per AI request
    ollama_timeout: int = 1800

    @classmethod
    def load(cls, path: str | os.PathLike | None = None, **overrides) -> "Settings":
        data: dict = {}
        if path and Path(path).exists():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        data = {k: v for k, v in data.items() if k in known}
        data.update({k: v for k, v in overrides.items() if v is not None and k in known})
        s = cls(**data)
        s.source = str(path or "")
        if not s.anthropic_api_key:
            s.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if os.environ.get("OLLAMA_HOST") and s.ollama_host == "http://localhost:11434":
            host = os.environ["OLLAMA_HOST"]
            s.ollama_host = host if host.startswith("http") else f"http://{host}"
        return s

    def locked_now(self) -> bool:
        """Whether only this computer may be used, as set at this moment."""
        if not self.local_only and self.source:
            try:
                self.local_only = bool(json.loads(Path(self.source).read_text(encoding="utf-8")).get("local_only"))
            except (OSError, ValueError, AttributeError):
                pass
        return self.local_only
