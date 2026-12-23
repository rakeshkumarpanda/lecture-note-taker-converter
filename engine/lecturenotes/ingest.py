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
import time
from pathlib import Path

from . import coverage, doubts, media, ocr, slides as slides_mod, transcribe as tr, voice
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
        self._heard = 0.0            # length of the sound read last, in seconds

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
        self._heard = media.probe(wav, self.ffmpeg).duration
        if speaker == "Me" and media.is_silent(wav, self.ffmpeg):
            self.p.info("Your mic track is silent, so it is skipped.")
            return []
        if not tr.whisper_available():
            self.m.warnings.append("Speech to text skipped because faster-whisper is not installed.")
            self.p.warn("Speech to text is not installed. Run: pip install faster-whisper")
            return []
        segs = tr.transcribe(wav, speaker, self.s.whisper_model, self.s.language, self.p, self._heard)
        if self.s.diarize and speaker != "Me":
            segs = tr.diarize(wav, segs, self.p)
        for s in segs:
            s.start += offset
            s.end += offset
        return segs

    # ------------------------------------------------------------ entry
    def add(self, item: str) -> None:
        """Reads one input. A problem with one input is reported and the rest go on."""
        try:
            self._add(item)
        except Exception as exc:  # never let one input stop the whole run
            msg = f"Skipped {item}: {str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__}"
            self.m.warnings.append(msg)
            self.p.warn(msg)

    def _add(self, item: str) -> None:
        item = item.strip()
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
                self._add_sound(path)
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
                    self._add_sound(path)
                else:
                    raise ValueError("unknown file type")
        except Exception as exc:  # keep going with the other files
            msg = f"Could not read {path.name}: {exc}"
            self.m.warnings.append(msg)
            self.p.warn(msg)

    # ------------------------------------------------------------ kinds
    def _add_recording(self, folder: Path) -> None:
        """A folder saved by the desktop recorder."""
        try:
            info = json.loads((folder / "session.json").read_text(encoding="utf-8"))
        except Exception:
            # The app may have closed while saving. The recorded files are still used.
            info = {}
            self.p.warn("The recording's details file was damaged. Using the recorded files as they are.")
        self.m.title_hint = self.m.title_hint or info.get("title", "")
        self.p.step(f"Reading recording '{info.get('title') or folder.name}'")
        for b in info.get("bookmarks", []):
            self.m.bookmarks.append(Bookmark(float(b.get("time", 0)), b.get("label") or "Marked as important"))
        self.m.doubts.extend(doubts.parse(info.get("doubts")))
        files = info.get("files", {})
        meeting = folder / files.get("meeting", "meeting.webm")
        mic = folder / files.get("mic", "mic.webm")
        screen = folder / files.get("screen", "screen.webm")
        segs: list[Segment] = []
        meeting_segs: list[Segment] = []
        length = float(info.get("duration") or 0)
        if meeting.exists():
            self.p.step("Turning meeting speech into text", 15)
            meeting_segs = self._safe_speech(meeting, "Meeting")
            length = max(length, self._heard)
            segs.extend(meeting_segs)
        if mic.exists():
            self.p.step("Turning your own questions and answers into text", 30)
            mine = self._safe_speech(mic, "Me")
            length = max(length, self._heard)
            spans = [(float(sp.get("start", 0)), float(sp.get("end") or 1e9)) for sp in info.get("voiceSpans", [])]
            if info.get("micMode") == "auto":
                # Keep what you said to the meeting, drop side talk (see voice.py).
                try:
                    mine, log = voice.filter_my_speech(mine, meeting_segs, spans)
                except Exception as exc:
                    self.p.warn(f"Could not sort out your own voice ({exc}). Your mic was left out of the notes.")
                    mine, log = [], []
                for line in log:
                    self.p.info("Your voice: " + line)
            elif spans:
                # Keep only what you said while the voice switch was on (2 s grace on each side).
                mine = [s for s in mine if any(s.end >= a - 2 and s.start <= b + 2 for a, b in spans)]
            segs.extend(mine)
        segs.sort(key=lambda s: s.start)
        self.m.segments.extend(segs)
        self.m.tracks.append(coverage.track(info.get("title") or folder.name, segs, length))
        sound = meeting if meeting.exists() else mic
        if sound.exists():
            self.m.media.append({"path": str(sound.resolve())})
        if screen.exists():
            self.p.step("Finding slides in the screen recording", 40)
            self._video_slides(screen)
        for extra in info.get("attachments", []) or []:
            self.add(str(folder / extra))

    def _video_slides(self, path: Path) -> None:
        src = path
        if path.suffix.lower() == ".webm":
            try:
                src = media.remux_for_seeking(path, self.work / f"{path.stem}_fixed.mkv", self.ffmpeg)
            except Exception:
                src = path
        try:
            found = self._find_slides(src)
        except Exception as exc:
            msg = f"Could not find slides in {path.name} ({str(exc)[:150]}). The speech is still used."
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return
        for sl in found:
            sl.source = path.name
        self._add_slides(found)

    def _find_slides(self, src: Path):
        return slides_mod.extract_slides(src, self.assets, sample_seconds=self.s.slide_sample_seconds,
                                          threshold=self.s.slide_change_threshold,
                                          start_index=self._slide_index, progress=self.p,
                                          board=self.s.board_capture)

    def _safe_speech(self, path: Path, speaker: str) -> list[Segment]:
        """Speech to text that reports a problem instead of stopping the run."""
        self._heard = 0.0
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
            self._add_sound(path)
        if pr.has_video:
            self._video_slides(path)

    def _add_sound(self, path: Path, link: str = "", name: str = "") -> None:
        """Speech from one audio or video file. `link` is the page of a downloaded web video."""
        segs = self._safe_speech(path, "Speaker")
        self.m.segments.extend(segs)
        self._remember(name or path.name, segs, self._heard, {"url": link} if link else {"path": str(path.resolve())})

    def _remember(self, name: str, segs: list[Segment], length: float, where: dict) -> None:
        """Keeps what the receipt and the "hear this" links need."""
        self.m.tracks.append(coverage.track(name, segs, length))
        self.m.media.append(where)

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

    # Words in download errors that mean "try again in a moment".
    _TRANSIENT = ("429", "too many requests", "timed out", "timeout", "temporarily", "connection reset",
                  "connection aborted", "remote end closed", "502", "503", "504", "incomplete read",
                  "unable to download api page", "got error")
    _RETRY_WAITS = (5, 20, 45)

    @staticmethod
    def _plain_reason(exc: Exception) -> str:
        """A download error in plain words, with what to do about it."""
        text = str(exc)
        low = text.lower()
        if "429" in low or "too many requests" in low:
            return ("the site is limiting downloads from your network right now (too many requests). "
                    "Wait a few minutes and try again, or play the video and use Record, "
                    "'A video playing on my computer'")
        if "not a bot" in low or "sign in to confirm" in low:
            return ("the site asked to confirm you are not a robot. Play the video and use Record, "
                    "'A video playing on my computer'")
        if "private video" in low:
            return "the video is private"
        if "members-only" in low or "join this channel" in low or "premium" in low:
            return "the video is only for paying members. Play it and use Record, 'A video playing on my computer'"
        if "video unavailable" in low or "has been removed" in low or "not available" in low:
            return "the video is not available (removed, blocked in your country, or the link is wrong)"
        if "drm" in low:
            return "the video is protected against copying. Play it and use Record, 'A video playing on my computer'"
        if "unsupported url" in low:
            return "this site is not supported. Play the video and use Record, 'A video playing on my computer'"
        if "getaddrinfo" in low or "name or service not known" in low or "network is unreachable" in low:
            return "there is no internet connection"
        line = text.replace("ERROR: ", "").splitlines()[0] if text else type(exc).__name__
        return line[:200]

    def _retrying(self, what: str, fn):
        """Runs fn(), waiting and trying again when the site is busy or the network drops."""
        for attempt, wait in enumerate((*self._RETRY_WAITS, None)):
            try:
                return fn()
            except Exception as exc:
                low = str(exc).lower()
                if wait is None or not any(w in low for w in self._TRANSIENT):
                    raise
                self.p.info(f"{what}: the site is busy, trying again in {wait} seconds "
                            f"(attempt {attempt + 2} of {len(self._RETRY_WAITS) + 1})")
                time.sleep(wait)

    def _add_url(self, url: str) -> None:
        """A video link (YouTube, Vimeo, a course site and about 1,800 others).

        Each part is fetched on its own, with retries, so one failing part does not
        lose the rest:
          1. the video's details (title, chapters, description, caption list)
          2. the captions, used instead of speech to text when present
          3. the picture (up to 720p) for slides and boards, or the sound only if
             the picture cannot be had
        """
        try:
            import yt_dlp
        except ImportError:
            msg = f"Skipped {url}: web video support is not installed (pip install yt-dlp)."
            self.m.warnings.append(msg)
            self.p.warn(msg)
            return
        self.p.step(f"Reading the video link {url}")
        last = {"pct": -10}

        def hook(d: dict) -> None:
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if d.get("status") == "downloading" and total:
                pct = int(100 * (d.get("downloaded_bytes") or 0) / total)
                if pct >= last["pct"] + 10:
                    last["pct"] = pct
                    self.p.step(f"Downloading video {pct}%")

        base = {
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": 5,
            "fragment_retries": 5,
            "extractor_retries": 3,
            "socket_timeout": 30,
        }
        if self.ffmpeg:
            base["ffmpeg_location"] = str(self.ffmpeg)
        # YouTube needs a JavaScript engine. The desktop app passes its own built-in
        # Node.js here, so nothing extra has to be installed.
        node = os.environ.get("LNC_NODE")
        base["js_runtimes"] = {"node": {"path": node}, "deno": {}} if node else {"deno": {}, "node": {}, "bun": {}}

        # 1. Details
        try:
            def details():
                with yt_dlp.YoutubeDL({**base, "skip_download": True}) as ydl:
                    return ydl.extract_info(url, download=False) or {}
            info = self._retrying("Reading the video details", details)
        except Exception as exc:
            msg = f"Could not open {url}: {self._plain_reason(exc)}."
            self.m.warnings.append(msg)
            self.p.warn(msg)
            self.p.need("This video can be played in the background instead.", what="playback", url=url)
            return
        if info.get("_type") == "playlist" and info.get("entries"):
            first = next((e for e in info["entries"] if e), None)
            if first:
                self.p.warn("This link is a playlist. Only its first video is used. Add the other videos one by one.")
                info = first
        self.m.title_hint = self.m.title_hint or info.get("title", "")
        self._video_about(info)

        # 2. Captions
        segs: list[Segment] = []
        try:
            segs = self._fetch_captions(yt_dlp, base, info)
        except Exception as exc:
            self.p.warn(f"The video's captions could not be read ({self._plain_reason(exc)}). "
                        "Speech to text is used instead.")
        if len(segs) >= 3:
            self.p.step("Using the video's own captions (no speech to text needed)")
            self.m.segments.extend(segs)
            self._remember(info.get("title") or url, segs, float(info.get("duration") or 0),
                           {"url": info.get("webpage_url") or url})

        # 3. Picture (and sound)
        page = info.get("webpage_url") or url
        video = None
        for fmt, label in (("bv*[height<=720]+ba/b[height<=720]/b", "video"), ("ba/b", "sound")):
            for old in self.work.glob("web.*"):
                old.unlink(missing_ok=True)
            try:
                def download(fmt=fmt):
                    opts = {**base, "format": fmt, "merge_output_format": "mp4",
                            "outtmpl": str(self.work / "web.%(ext)s"), "progress_hooks": [hook]}
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        ydl.download([page])
                self._retrying(f"Downloading the {label}", download)
                files = [f for f in self.work.glob("web.*") if f.suffix.lower() not in (".part", ".ytdl", ".vtt")]
                if files:
                    video = files[0]
                    break
            except Exception as exc:
                reason = self._plain_reason(exc)
                if label == "video":
                    self.p.warn(f"The video picture could not be downloaded ({reason}). Trying the sound only.")
                else:
                    self.p.warn(f"The sound could not be downloaded either ({reason}).")
            if segs:
                break  # captions are enough for the words; do not fetch the sound alone
        if video is None:
            if not segs:
                msg = f"Could not read {url}: neither captions nor sound could be downloaded."
                self.m.warnings.append(msg)
                self.p.warn(msg)
                self.p.need("This video can be played in the background instead.", what="playback",
                            url=info.get("webpage_url") or url)
            else:
                self.m.warnings.append("Slides and boards from the video are missing, because its picture "
                                       "could not be downloaded. The notes use its captions.")
            return
        pr = media.probe(video, self.ffmpeg)
        if len(segs) < 3 and pr.has_audio:
            self._add_sound(video, link=page, name=info.get("title") or url)
        if pr.has_video:
            self._video_slides(video)

    def _video_about(self, info: dict) -> None:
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

    def _fetch_captions(self, yt_dlp, base: dict, info: dict) -> list[Segment]:
        """Downloads one caption track: one written by a person if there is one, else the
        automatic one, in the spoken language (or English)."""
        track = self._pick_caption_track(info)
        if not track:
            return []
        lang, entry = track
        self.p.info(f"Reading captions ({lang})")

        def get():
            with yt_dlp.YoutubeDL(base) as ydl:
                return ydl.urlopen(entry["url"]).read().decode("utf-8", errors="replace")
        text = self._retrying("Reading the captions", get)
        (self.work / f"web.{lang}.vtt").write_text(text, encoding="utf-8")
        return tr.parse_captions(text)

    def _pick_caption_track(self, info: dict):
        want = (self.s.language or "").lower()
        want = "hi" if want == tr.HINGLISH else want
        spoken = (info.get("language") or "").lower()
        prefs = [p for p in (want, spoken, "en") if p]
        manual = info.get("subtitles") or {}
        auto = info.get("automatic_captions") or {}

        def vtt(entries):
            for e in entries or []:
                if e.get("ext") == "vtt" and e.get("url"):
                    return e
            return None

        for pool, names in ((manual, None), (auto, None)):
            for p in prefs:
                for code in ([f"{p}-orig", p] if pool is auto else [p]) + sorted(k for k in pool if k.startswith(p + "-")):
                    e = vtt(pool.get(code))
                    if e:
                        return code, e
        # Captions written by a person in another language still beat nothing.
        for code, entries in manual.items():
            e = vtt(entries)
            if e:
                return code, e
        return None


def ingest(inputs: list[str], out_dir: Path, settings: Settings, progress: Progress) -> Material:
    ing = Ingestor(out_dir, settings, progress)
    for item in inputs:
        ing.add(item)
    ing.m.segments.sort(key=lambda s: s.start)
    return ing.m
