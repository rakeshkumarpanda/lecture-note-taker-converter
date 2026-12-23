"""The Hinglish trial model, downloaded and run. A robot voice speaks, so this shows that the model loads
and writes English letters. It does not show how well it hears a real class. Run with: pytest -m trial
"""
import shutil
import subprocess

import pytest

from lecturenotes import transcribe as tr

pytestmark = pytest.mark.trial


@pytest.mark.skipif(not (shutil.which("espeak-ng") and tr.whisper_available()), reason="needs espeak-ng and faster-whisper")
def test_hindi_speech_comes_out_in_english_letters(tmp_path):
    wav = tmp_path / "speech.wav"
    text = "आज हम गणित पढ़ेंगे। यह सूत्र बहुत ज़रूरी है। इसको ध्यान से देखो।"
    subprocess.run(["espeak-ng", "-v", "hi", "-s", "130", "-w", str(wav), text], check=True)
    said = []

    class Log:
        info = staticmethod(lambda m: None)
        warn = staticmethod(said.append)
    heard = " ".join(s.text for s in tr.transcribe(wav, "Class", language=tr.HINGLISH, progress=Log))
    print("HEARD:", heard)
    assert not said, said            # no switch to the usual model
    assert len(heard.split()) >= 4 and not any("\u0900" <= c <= "\u097f" for c in heard)
