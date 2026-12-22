"""Maths for the slides: LaTeX to a picture, or to plain text with raised and lowered letters."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class MathPic:
    png: bytes
    width: float      # inches, at the size asked for
    height: float


@dataclass
class Run:
    """A piece of text with one style."""
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    level: int = 0    # 1 = raised, -1 = lowered


def strip_dollars(tex: str) -> str:
    t = tex.strip()
    t = re.sub(r"^(\$\$|\\\[|\\\()\s*(.*?)\s*(\$\$|\\\]|\\\))$", r"\2", t, flags=re.S)
    if len(t) > 2 and t[0] == t[-1] == "$" and "$" not in t[1:-1]:
        t = t[1:-1]
    return t.strip()


_cache: dict[tuple, MathPic | None] = {}


def math_picture(tex: str, pt: float = 28, color: str = "16323A") -> MathPic | None:
    """Draws a formula. Returns None when it cannot be drawn, so the caller can write it as text."""
    tex = strip_dollars(tex)
    key = (tex, pt, color)
    if key not in _cache:
        _cache[key] = _draw(tex, pt, color)
    return _cache[key]


def _draw(tex: str, pt: float, color: str) -> MathPic | None:
    if not tex:
        return None
    try:
        import pymupdf
        import ziamath

        ziamath.config.svg2 = False    # plain paths, which every SVG reader understands
        # The thin space keeps the last letter clear of the edge of the picture.
        node = ziamath.Latex(tex + r"\,", size=pt, color=f"#{color}")
        svg = node.svg()
        if re.search(r"\\[A-Za-z]", "".join(re.findall(r"<mi[^>]*>(\\[^<]*)</mi>", _mathml(tex)))):
            return None                # an unknown command would be drawn as its own name
        page = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")[0]
        zoom = 4 if page.rect.width < 700 else 2.5
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
        w, h = node.getsize()
        if w <= 1 or h <= 1:
            return None
        return MathPic(pix.tobytes("png"), w / 72, h / 72)
    except Exception:
        return None


def _mathml(tex: str) -> str:
    from latex2mathml.converter import convert

    return convert(tex)


SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ",
    "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "times": " × ", "cdot": " · ", "div": " ÷ ",
    "pm": " ± ", "mp": " ∓ ", "le": " ≤ ", "leq": " ≤ ", "ge": " ≥ ", "geq": " ≥ ", "ne": " ≠ ", "neq": " ≠ ",
    "approx": " ≈ ", "equiv": " ≡ ", "sim": " ~ ", "propto": " ∝ ", "to": " → ", "rightarrow": " → ",
    "leftarrow": " ← ", "Rightarrow": " ⇒ ", "implies": " ⇒ ", "iff": " ⇔ ", "Leftrightarrow": " ⇔ ",
    "leftrightarrow": " ↔ ", "mapsto": " ↦ ", "infty": "∞", "partial": "∂", "nabla": "∇", "sum": "Σ", "prod": "Π",
    "int": "∫", "in": " ∈ ", "notin": " ∉ ", "subset": " ⊂ ", "subseteq": " ⊆ ", "cup": " ∪ ", "cap": " ∩ ",
    "emptyset": "∅", "forall": "∀", "exists": "∃", "neg": "¬", "land": " ∧ ", "wedge": " ∧ ", "lor": " ∨ ",
    "vee": " ∨ ", "oplus": " ⊕ ", "otimes": " ⊗ ", "circ": "°", "degree": "°", "angle": "∠", "perp": " ⊥ ",
    "parallel": " ∥ ", "ldots": "…", "cdots": "…", "dots": "…", "langle": "⟨", "rangle": "⟩", "lfloor": "⌊",
    "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "lVert": "‖", "rVert": "‖", "|": "‖", "mid": " | ", "ell": "ℓ",
    "hbar": "ħ", "Re": "Re", "Im": "Im", "therefore": "∴", "because": "∵", "star": "⋆", "ast": "*", "prime": "′",
    "quad": "  ", "qquad": "   ", ",": " ", ";": " ", ":": " ", "!": "", " ": " ", "{": "{", "}": "}", "%": "%",
    "$": "$", "#": "#", "&": "&", "_": "_", "\\": " ", "left": "", "right": "", "big": "", "Big": "", "bigl": "",
    "bigr": "", "displaystyle": "", "limits": "",
}
_UPRIGHT = {"text", "mathrm", "operatorname", "textbf", "mathbf", "textit", "mathit", "mathbb", "mathcal", "boldsymbol"}
_FUNCTIONS = {"log", "ln", "lg", "exp", "sin", "cos", "tan", "sec", "csc", "cot", "arcsin", "arccos", "arctan", "sinh", "cosh",
              "tanh", "lim", "max", "min", "sup", "inf", "det", "dim", "ker", "gcd", "arg", "Pr", "deg", "mod", "bmod"}
_ACCENTS = {"hat": "\u0302", "bar": "\u0304", "overline": "\u0304", "tilde": "\u0303", "vec": "\u20d7", "dot": "\u0307"}


def _group(tex: str, i: int) -> tuple[str, int]:
    """The next argument: a {group}, a \\command or one letter. Returns it and the place after it."""
    while i < len(tex) and tex[i] == " ":
        i += 1
    if i >= len(tex):
        return "", i
    if tex[i] == "{":
        depth, j = 0, i
        while j < len(tex):
            if tex[j] == "\\":
                j += 2
                continue
            depth += {"{": 1, "}": -1}.get(tex[j], 0)
            j += 1
            if depth == 0:
                return tex[i + 1:j - 1], j
        return tex[i + 1:], len(tex)
    if tex[i] == "\\":
        m = re.match(r"\\([A-Za-z]+|.)", tex[i:])
        if m:
            return m.group(0), i + m.end()
    return tex[i], i + 1


def _wrap(inner: list[Run]) -> list[Run]:
    text = "".join(r.text for r in inner)
    return inner if len(text.strip()) <= 1 or re.fullmatch(r"[\w.]+", text.strip()) else [Run("("), *inner, Run(")")]


def tex_runs(tex: str, level: int = 0) -> list[Run]:
    """Short maths inside a sentence, as text: x^2 becomes x with a raised 2."""
    out: list[Run] = []
    i = 0
    while i < len(tex):
        ch = tex[i]
        if ch == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", tex[i:], re.S)
            if not m:
                break
            name, i = m.group(1), i + m.end()
            if name in ("frac", "dfrac", "tfrac"):
                a, i = _group(tex, i)
                b, i = _group(tex, i)
                out += _wrap(tex_runs(a, level)) + [Run("/", level=level)] + _wrap(tex_runs(b, level))
            elif name == "sqrt":
                a, i = _group(tex, i)
                out += [Run("√", level=level)] + _wrap(tex_runs(a, level))
            elif name in _UPRIGHT:
                a, i = _group(tex, i)
                if "\\" in a or "^" in a or "_" in a:
                    out += tex_runs(a, level)
                else:
                    out.append(Run(a, bold=name in ("textbf", "mathbf", "boldsymbol"), level=level))
            elif name in _ACCENTS:
                a, i = _group(tex, i)
                inner = tex_runs(a, level)
                if inner:
                    inner[0].text = inner[0].text[:1] + _ACCENTS[name] + inner[0].text[1:]
                out += inner
            elif name in _FUNCTIONS:
                before = "".join(r.text for r in out)
                after = tex[i:].lstrip()[:1]
                out.append(Run((" " if before[-1:].isalnum() else "") + name + (" " if after.isalnum() or after == "\\" else ""),
                               level=level))
            elif name in ("begin", "end"):
                _, i = _group(tex, i)
            else:
                out.append(Run(SYMBOLS.get(name, name), level=level))
        elif ch in "^_":
            a, i = _group(tex, i + 1)
            if a.strip() in ("\\circ", "\\degree"):
                out.append(Run("°"))
            else:
                out += tex_runs(a, 1 if ch == "^" else -1)
        elif ch in "{}":
            i += 1
        elif ch == "&":
            i += 1
        elif ch == "'":
            out.append(Run("′", level=level))
            i += 1
        elif ch in "=<>+":
            out.append(Run(ch if level else f" {ch} ", level=level))
            i += 1
        elif ch == "-":
            before = "".join(r.text for r in out).rstrip()
            sign = level or not before or before[-1] in "(=<>+,[/×·"
            out.append(Run("−" if sign else " − ", level=level))
            i += 1
        elif ch.isspace():
            i += 1
        else:
            out.append(Run(ch, italic=ch.isalpha() and ch.isascii(), level=level))
            i += 1
    # Join neighbours of the same style, and squeeze double spaces.
    merged: list[Run] = []
    for r in out:
        last = merged[-1] if merged else None
        if last and (last.bold, last.italic, last.level) == (r.bold, r.italic, r.level):
            last.text += r.text
        elif r.text:
            merged.append(r)
    for a, b in zip(merged, merged[1:]):
        if a.text.endswith(" ") and b.text.startswith(" "):
            b.text = b.text[1:]
    for r in merged:
        r.text = re.sub(r" {2,}", " ", r.text)
    return merged


_INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\$\$.+?\$\$|(?<!\\)\$[^$\s](?:[^$]*[^$\s])?\$(?!\d)|\\\(.+?\\\))", re.S)


def rich(text: str) -> list[Run]:
    """Bold, `code` and $maths$ inside a sentence."""
    out: list[Run] = []
    for i, piece in enumerate(_INLINE.split(text or "")):
        if not piece:
            continue
        if i % 2 == 0:
            plain = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"\1", piece)
            out.append(Run(plain.replace("\\$", "$")))
        elif piece.startswith("**"):
            for r in rich(piece[2:-2]):
                r.bold = True
                out.append(r)
        elif piece.startswith("`"):
            out.append(Run(piece[1:-1], code=True))
        else:
            out += tex_runs(strip_dollars(piece))
    return out


def plain(text: str) -> str:
    """The same sentence with no styles, for speaker notes and picture descriptions."""
    return "".join(({1: "^", -1: "_"}.get(r.level, "") if r.level else "") + r.text for r in rich(text)).strip()
