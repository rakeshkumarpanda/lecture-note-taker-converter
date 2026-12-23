"""The quiz files are read back the way Moodle, Canvas and a spreadsheet read them."""
import csv
import io
import json
import re
import zipfile
from xml.etree import ElementTree as ET

from lecturenotes import quizfile
from lecturenotes.cli import main

QUIZ = [
    {"topic": "Sets: a/b", "q": "Is $\\{x : x \\neq 2\\}$ = $A$ when $a < b$?\n\n$$\\frac{1}{2} = 0.5$$", "answer": 1,
     "options": ["$x \\to 1$", "=SUM(A1) #1 ~{no}", "-5"], "why": "Because $x_1 \\ne x_2$."},
    {"topic": "", "q": "What does it print?\n\n```python\nif x:\n\n    print('a: b')\n```", "answer": 0, "options": ["a", "b"], "why": ""},
]


def read_gift(text):
    """The steps of Moodle's own reader (question/format/gift): split at empty lines, hide escaped characters, cut."""
    marks = {":": "&&058;", "#": "&&035;", "=": "&&061;", "{": "&&123;", "}": "&&125;", "~": "&&126;", "n": "&&010"}

    def show(t):
        for c, m in marks.items():
            t = t.replace(m, "\n" if c == "n" else c)
        return t.strip()
    out = []
    for block in re.split(r"\n\s*\n", text.strip())[1:]:
        block = block.replace("\\\\", "&&092;")
        for c, m in marks.items():
            block = block.replace("\\" + c, m)
        block = block.replace("&&092;", "\\")
        name, rest = re.fullmatch(r"::(.*?)::(.*)", block, re.S).groups()
        question, answers = re.fullmatch(r"(.*?)\{(.*)\}", rest, re.S).groups()
        answers, _, general = answers.partition("####")
        choices = [c for c in re.findall(r"([=~])([^=~]*)", answers)]
        assert question.startswith("[html]") and "#" not in answers
        def plain(t):
            return re.sub(r"</?(span|div)[^>]*>", "", show(t))
        out.append({"name": show(name), "q": plain(question[6:]), "options": [plain(c) for _, c in choices],
                    "answer": [k for k, _ in choices].index("="), "why": plain(general)})
    return out


def test_gift_reads_back():
    first, second = read_gift(quizfile.gift("Sets / week 1", QUIZ).decode("utf-8"))
    assert first["name"] == "001 Sets: a/b" and first["answer"] == 1
    assert "\\(\\{x : x \\neq 2\\}\\) = \\(A\\)" in first["q"] and "\\(a &lt; b\\)" in first["q"] and "\\[\\frac{1}{2} = 0.5\\]" in first["q"]
    assert first["options"] == ["\\(x \\to 1\\)", "=SUM(A1) #1 ~{no}", "-5"] and first["why"] == "Because \\(x_1 \\ne x_2\\)."
    assert "if x:<br><br>    print('a: b')</code></pre>" in second["q"].replace("&#x27;", "'") and second["answer"] == 0


def test_csv_is_safe_to_open():
    data = quizfile.as_csv("t", QUIZ)
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert data.startswith(b"\xef\xbb\xbf") and rows[1][2] == "'=SUM(A1) #1 ~{no}" and rows[1][3] == "-5" and rows[1][5] == "B"
    assert "\\{x : x \\neq 2\\}" in rows[1][0]


def test_qti_for_canvas(tmp_path):
    with zipfile.ZipFile(io.BytesIO(quizfile.qti("Sets & more\x0b", QUIZ))) as z:
        ns = {"q": "http://www.imsglobal.org/xsd/ims_qtiasiv1p2"}
        root = ET.fromstring(z.read("quiz.xml"))
        assert b'href="quiz.xml"' in z.read("imsmanifest.xml")
    items = root.findall(".//q:item", ns)
    texts = [t.text for t in items[0].findall(".//q:mattext", ns)]
    assert len(items) == 2 and "\\(a &lt; b\\)" in texts[0] and texts[2] == "=SUM(A1) #1 ~{no}"
    assert items[0].find(".//q:varequal", ns).text == "q1c1"
    assert items[0].find(".//q:itemfeedback", ns) is not None and items[1].find(".//q:itemfeedback", ns) is None


def test_command(tmp_path, capsys):
    assert main(["quiz", str(tmp_path), "--json"]) == 2 and "Remake" in capsys.readouterr().out
    (tmp_path / "study.json").write_text(json.dumps({"title": "Sets", "quiz": QUIZ}), encoding="utf-8")
    for kind in ("gift", "csv", "qti"):
        assert main(["quiz", str(tmp_path), "--format", kind, "--json"]) == 0
        assert (tmp_path / json.loads(capsys.readouterr().out)["file"]).stat().st_size > 100
