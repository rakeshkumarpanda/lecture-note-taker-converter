"""Read every kind of input into one Material object.

Supported inputs:
  * recordings from the desktop app (a folder with meeting audio, mic audio,
    screen video and bookmarks)
  * audio and video files
  * PDF, PowerPoint, Word, text and Markdown files
  * SRT / VTT subtitles and plain transcripts
  * images (slides, whiteboard photos)
  * web links (YouTube and similar) when yt-dlp is installed
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import media, ocr, slides as slides_mod, transcribe as tr, voice
from .config import Settings
from .model import Bookmark, Material, Segment, Slide, fmt_time
from .progress import Progress

AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wma", ".amr"}
VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".m4v", ".flv", ".mpeg", ".mpg", ".3gp", ".webm"}
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
TEXT = {".txt", ".md", ".markdown", ".rst"}
SUBS = {".srt", ".vtt"}
SLIDE_DECKS = {".pptx", ".ppt", ".odp", ".key"}
DOCS = {".docx", ".doc", ".odt", ".rtf"}


class Ingestor:
    def __init__(self, out_dir: Path, settings: Settings, progress: Progress):
        self.out = Path(out_dir)
        self.assets = self.out / "assets"
        self.work = self.out / ".work"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.s = settings
        self.p = progress
        self.m = Material()
        self._ffmpeg: str | None = None
        self._slide_index = 1

    # ------------------------------------------------------------ helpers
    @property
    def ffmpeg(self) -> str:
        if self._ffmpeg is None:
            self._ffmpeg = media.find_ffmpeg(self.s.ffmpeg)
        return self._ffmpeg

    def _next_index(self) -> int:
        i = self._slide_index
        self._slide_index += 1
        return i

    def _add_slides(self, new: list[Slide]) -> None:
        for sl in new:
            if not sl.text and sl.image:
                sl.text = ocr.read_text(self.out / sl.image)
        self.m.slides.extend(new)
        if new:
            self._slide_index = max(s.index for s in self.m.slides) + 1

    def _speech(self, src: Path, speaker: str, offset: float = 0.0) -> list[Segment]:
        wav = self.work / f"{src.stem}_{speaker.lower().replace(' ', '_')}.wav"
        media.extract_audio(src, wav, self.ffmpeg)
        if speaker == "Me" and media.is_silent(wav, self.ffmpeg):
            self.p.info("Your mic track is silent, so it is skipped.")
            return []
        if not tr.whisper_available():
            self.m.warnings.append("Speech to text skipped because faster-whisper is not installed.")
            self.p.warn("Speech to text is not installed. Run: pip install faster-whisper")
            return []
        probe = media.probe(wav, self.ffmpeg)
        segs = tr.transcribe(wav, speaker, self.s.whisper_model, self.s.language, self.p, probe.duration)
        if self.s.diarize and speaker != "Me":
            segs = tr.diarize(wav, segs, self.p)
        for s in segs:
            s.start += offset
            s.end += offset
        return segs

    # ------------------------------------------------------------ entry
    def add(self, item: str) -> None:
        if re.match(r"^https?://", item):
            self._add_url(item)
            return
        path = Path(item)
        if not path.exists():
            self.m.warnings.append(f"Skipped {item}: file not found.")
            self.p.warn(f"Skipped {item}: file not found.")
            return
        if path.is_dir():
            if (path / "session.json").exists():
                self._add_recording(path)
            else:
                for child in sorted(path.iterdir()):
                    if child.is_file() and not child.name.startswith("."):
                        self.add(str(child))
            return
        ext = path.suffix.lower()
        self.p.step(f"Reading {path.name}")
        try:
            if ext in AUDIO:
                self.m.segments.extend(self._safe_speech(path, "Speaker"))
            elif ext in VIDEO:
                self._add_video(path)
            elif ext == ".pdf":
                self._add_pdf(path)
            elif ext in SLIDE_DECKS:
                self._add_deck(path)
            elif ext in DOCS:
                self._add_doc(path)
            elif ext in SUBS:
                self.m.segments.extend(tr.parse_subtitles(path.read_text(encoding="utf-8", errors="replace")))
            elif ext in TEXT:
                self._add_text(path)
            elif ext == ".json":
                self._add_json(path)
            elif ext in IMAGES:
                sl = slides_mod.copy_image_as_slide(path, self.assets, self._next_index())
                self._add_slides([sl])
            else:
                pr = media.probe(path, self.ffmpeg)
                if pr.has_video:
                    self._add_video(path)
                elif pr.has_audio:
                    self.m.segments.extend(self._speech(path, "Speaker"))
                else:
                    raise ValueError("unknown file type")
        except Exception as exc:  # keep going with the other files
            msg = f"Could not read {path.name}: {exc}"
            self.m.warnings.append(msg)
            self.p.warn(msg)

    # ------------------------------------------------------------ kinds
    def _add_recording(self, folder: Path) -> None:
        """A folder saved by the desktop recorder."""
        info = json.loads((folder / "session.json").read_text(encoding="utf-8"))
        self.m.title_hint = self.m.title_hint or info.get("title", "")
        self.p.step(f"Reading recording '{info.get('title') or folder.name}'")
        for b in info.get("bookmarks", []):
            self.m.bookmarks.append(Bookmark(float(b.get("time", 0)), b.get("label") or "Marked as important"))
        files = info.get("files", {})
        meeting = folder / files.get("meeting", "meeting.webm")
        mic = folder / files.get("mic", "mic.webm")
        screen = folder / files.get("screen", "screen.webm")
        segs: list[Segment] = []
        meeting_segs: list[Segment] = []
        if meeting.exists():
            self.p.step("Turning meeting speech into text", 15)
            meeting_segs = self._safe_speech(meeting, "Meeting")
            segs.extend(meeting_segs)
        if mic.exists():
            self.p.step("Turning your own questions and answers into text", 30)
            mine = self._safe_speech(mic, "Me")
            spans = [(float(sp.get("start", 0)), float(sp.get("end") or 1e9)) for sp in info.get("voiceSpans", [])]
            if info.get("micMode") == "auto":
                # Keep what you said to the meeting, drop side talk (see voice.py).
                mine, log = voice.filter_my_speech(mine, meeting_segs, spans)
                for line in log:
                    self.p.info("Your voice: " + line)
            elif spans:
                # Keep only what you said while the voice switch was on (2 s grace on each side).
                mine = [s for s in mine if any(s.end >= a - 2 and s.start <= b + 2 for a, b in spans)]
            segs.extend(mine)
        segs.sort(key=lambda s: s.start)
        self.m.segments.extend(segs)
        if screen.exists():
            self.p.step("Finding slides in the screen recording", 40)
            self._video_slides(screen)
        for extra in info.get("attachments", []):
            self.add(str(folder / extra))

    def _video_slides(self, path: Path) -> None:
        src = path
        if path.suffix.lower() == ".webm":
            try:
                src = media.remux_for_seeking(path, self.work / f"{path.stem}_fixed.mkv", self.ffmpeg)
            except Exception:
                src = path
        found = slides_mod.extract_slides(src, self.assets, sample_seconds=self.s.slide_sample_seconds,
                                          threshold=self.s.slide_change_threshold,
                                          start_index=self._slide_index, progress=self.p,
                                          board=self.s.board_capture)
        for sl in found:
            sl.source = path.name
        self._add_slides(found)

    def _safe_speech(self, path: Path, speaker: str) -> list[Segment]:
        """Speech to text that reports a problem instead of stopping the run."""
        try:
            return self._speech(path, speaker)
        except Exception as exc:
            msg = (f"Speech in {path.name} could not be turned into text: {exc}. "
                   "If this is the first run, the speech model needs internet once to download.")
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return []

    def _add_video(self, path: Path) -> None:
        pr = media.probe(path, self.ffmpeg)
        if pr.has_audio:
            self.m.segments.extend(self._safe_speech(path, "Speaker"))
        if pr.has_video:
            self._video_slides(path)

    def _add_pdf(self, path: Path) -> None:
        import pymupdf as fitz

        doc = fitz.open(path)
        texts = [page.get_text("text").strip() for page in doc]
        total_chars = sum(len(t) for t in texts)
        avg = total_chars / max(1, len(texts))
        has_pictures = any(page.get_images() or page.get_drawings() for page in doc)
        looks_like_transcript = avg > 1800 and not has_pictures
        if looks_like_transcript or re.search(r"transcript", path.stem, re.I) and avg > 600:
            segs = tr.parse_plain_transcript("\n".join(texts))
            timed = sum(1 for s in segs if s.start > 0)
            if timed >= 3:
                self.m.segments.extend(segs)
            else:
                self.m.documents.append((path.name, "\n\n".join(texts)))
            return
        new = []
        for i, page in enumerate(doc):
            idx = self._next_index()
            name = f"slide_{idx:03d}.png"
            zoom = 1.6 if page.rect.width < 1000 else 1.0
            page.get_pixmap(matrix=fitz.Matrix(zoom, zoom)).save(self.assets / name)
            new.append(Slide(index=idx, image=f"assets/{name}", text=texts[i], source=f"{path.name} p{i + 1}"))
        self._add_slides(new)

    def _soffice_to_pdf(self, path: Path) -> Path | None:
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            return None
        proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(self.work), str(path)],
                              capture_output=True, text=True, timeout=300)
        pdf = self.work / (path.stem + ".pdf")
        return pdf if proc.returncode == 0 and pdf.exists() else None

    def _add_deck(self, path: Path) -> None:
        notes: dict[int, str] = {}
        texts: dict[int, str] = {}
        if path.suffix.lower() == ".pptx":
            from pptx import Presentation

            prs = Presentation(str(path))
            for i, slide in enumerate(prs.slides):
                parts = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        parts.append(shape.text_frame.text)
                    if getattr(shape, "has_table", False) and shape.has_table:
                        for row in shape.table.rows:
                            parts.append(" | ".join(c.text for c in row.cells))
                texts[i] = "\n".join(p for p in parts if p.strip())
                if slide.has_notes_slide:
                    notes[i] = slide.notes_slide.notes_text_frame.text
        pdf = self._soffice_to_pdf(path)
        if pdf:
            before = len(self.m.slides)
            self._add_pdf(pdf)
            for j, sl in enumerate(self.m.slides[before:]):
                sl.source = f"{path.name} slide {j + 1}"
                sl.notes = notes.get(j, "")
                if texts.get(j):
                    sl.text = texts[j]
            return
        if not texts:
            raise ValueError("this slide format needs LibreOffice installed to read it")
        self.m.warnings.append(f"{path.name}: install LibreOffice to include slide pictures. Text was used.")
        new = []
        for i in sorted(texts):
            idx = self._next_index()
            new.append(Slide(index=idx, text=texts[i], notes=notes.get(i, ""), source=f"{path.name} slide {i + 1}"))
        self._add_slides(new)
        for i, sl in zip(sorted(texts), new):
            self._save_pptx_pictures(path, i, sl.index)

    def _save_pptx_pictures(self, path: Path, slide_no: int, idx: int) -> None:
        try:
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE_TYPE

            prs = Presentation(str(path))
            slide = list(prs.slides)[slide_no]
            for k, shape in enumerate(slide.shapes):
                if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    img = shape.image
                    name = f"slide_{idx:03d}_pic{k}.{img.ext}"
                    (self.assets / name).write_bytes(img.blob)
                    sl = next((s for s in self.m.slides if s.index == idx), None)
                    if sl and not sl.image:
                        sl.image = f"assets/{name}"
        except Exception:
            pass

    def _add_doc(self, path: Path) -> None:
        if path.suffix.lower() == ".docx":
            import docx

            d = docx.Document(str(path))
            parts = [p.text for p in d.paragraphs if p.text.strip()]
            for t in d.tables:
                for row in t.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            text = "\n".join(parts)
        else:
            pdf = self._soffice_to_pdf(path)
            if not pdf:
                raise ValueError("this document format needs LibreOffice installed to read it")
            import pymupdf as fitz
            text = "\n".join(p.get_text("text") for p in fitz.open(pdf))
        self._add_text_content(path.name, text)

    def _add_text(self, path: Path) -> None:
        self._add_text_content(path.name, path.read_text(encoding="utf-8", errors="replace"))

    def _add_text_content(self, name: str, text: str) -> None:
        if re.search(r"transcript", name, re.I):
            segs = tr.parse_plain_transcript(text)
            if segs:
                self.m.segments.extend(segs)
                return
        self.m.documents.append((name, text))

    def _add_json(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get("segments", data) if isinstance(data, dict) else data
        if isinstance(items, list) and items and isinstance(items[0], dict) and "text" in items[0]:
            for it in items:
                self.m.segments.append(Segment(float(it.get("start", 0)), float(it.get("end", 0)),
                                               str(it["text"]), str(it.get("speaker", "Speaker"))))
        else:
            self.m.documents.append((path.name, json.dumps(data, indent=1)[:200000]))

    def _add_url(self, url: str) -> None:
        """A video link (YouTube, Vimeo, a course site and about 1,800 others).

        The video's own captions are used when it has them, since they are fast and
        usually accurate. Speech to text runs only when there are none. The picture is
        downloaded at up to 720p, which is enough to read slides.
        """
        try:
            import yt_dlp
        except ImportError:
            msg = f"Skipped {url}: web video support is not installed (pip install yt-dlp)."
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return
        self.p.step(f"Downloading {url}")
        want = self.s.language or "en"
        last = {"pct": -10}

        def hook(d: dict) -> None:
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if d.get("status") == "downloading" and total:
                pct = int(100 * (d.get("downloaded_bytes") or 0) / total)
                if pct >= last["pct"] + 10:
                    last["pct"] = pct
                    self.p.step(f"Downloading video {pct}%")

        opts = {
            "format": "bv*[height<=720]+ba/b[height<=720]/b",
            "merge_output_format": "mp4",
            "outtmpl": str(self.work / "web.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "progress_hooks": [hook],
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": [want, f"{want}-orig", f"{want}.*"],
            "subtitlesformat": "vtt/best",
            "ignoreerrors": False,
        }
        if self.ffmpeg:
            opts["ffmpeg_location"] = str(self.ffmpeg)
        # YouTube needs a JavaScript engine. The desktop app passes its own built-in
        # Node.js here, so nothing extra has to be installed.
        node = os.environ.get("LNC_NODE")
        if node:
            opts["js_runtimes"] = {"node": {"path": node}, "deno": {}}
        else:
            opts["js_runtimes"] = {"deno": {}, "node": {}, "bun": {}}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True) or {}
        except Exception as exc:  # network, private video, removed video, sign-in needed
            msg = f"Could not download {url}: {str(exc).splitlines()[0][:200]}"
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return
        self.m.title_hint = self.m.title_hint or info.get("title", "")
        about = []
        if info.get("uploader"):
            about.append(f"Channel: {info['uploader']}")
        if info.get("webpage_url"):
            about.append(f"Link: {info['webpage_url']}")
        if info.get("chapters"):
            about.append("Chapters:\n" + "\n".join(
                f"{fmt_time(c.get('start_time') or 0)} {c.get('title', '')}" for c in info["chapters"]))
        if info.get("description"):
            about.append("Description:\n" + info["description"][:6000])
        if about:
            self.m.documents.append(("About this video", "\n\n".join(about)))
        for ch in info.get("chapters") or []:
            self.m.bookmarks.append(Bookmark(time=float(ch.get("start_time") or 0), label=ch.get("title", "")))

        videos = [f for f in self.work.glob("web.*") if f.suffix.lower() not in (".vtt", ".srt", ".json")]
        if not videos:
            msg = f"Could not download {url}"
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return
        video = videos[0]
        subs = self._pick_captions(info)
        segs = tr.parse_captions(subs.read_text(encoding="utf-8", errors="replace")) if subs else []
        if len(segs) >= 3:
            self.p.step("Using the video's own captions (no speech to text needed)")
            self.m.segments.extend(segs)
        else:
            pr = media.probe(video, self.ffmpeg)
            if pr.has_audio:
                self.m.segments.extend(self._safe_speech(video, "Speaker"))
        self._video_slides(video)

    def _pick_captions(self, info: dict) -> Path | None:
        """Captions written by a person beat automatic ones."""
        files = sorted(self.work.glob("web.*.vtt"))
        if not files:
            return None
        manual = set((info.get("subtitles") or {}).keys())
        for f in files:
            lang = f.name[len("web."):-len(".vtt")]
            if lang in manual:
                return f
        return files[0]

def ingest(inputs: list[str], out_dir: Path, settings: Settings, progress: Progress) -> Material:
    ing = Ingestor(out_dir, settings, progress)
    for item in inputs:
        ing.add(item)
    ing.m.segments.sort(key=lambda s: s.start)
    return ing.m
