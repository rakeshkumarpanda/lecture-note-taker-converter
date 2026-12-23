"""The short language tag (such as "hi") for a language written in the user's own words."""
from __future__ import annotations

import re

NAMES = {
    "english": "en", "hindi": "hi", "hinglish": "hi-Latn", "bengali": "bn", "bangla": "bn", "odia": "or", "oriya": "or",
    "tamil": "ta", "telugu": "te", "kannada": "kn", "malayalam": "ml", "marathi": "mr", "gujarati": "gu",
    "punjabi": "pa", "assamese": "as", "urdu": "ur", "nepali": "ne", "sinhala": "si", "sanskrit": "sa",
    "spanish": "es", "french": "fr", "german": "de", "italian": "it", "portuguese": "pt", "dutch": "nl",
    "polish": "pl", "russian": "ru", "ukrainian": "uk", "czech": "cs", "slovak": "sk", "hungarian": "hu",
    "romanian": "ro", "bulgarian": "bg", "serbian": "sr", "croatian": "hr", "greek": "el", "turkish": "tr",
    "swedish": "sv", "norwegian": "no", "danish": "da", "finnish": "fi", "arabic": "ar", "hebrew": "he",
    "persian": "fa", "farsi": "fa", "chinese": "zh", "mandarin": "zh", "cantonese": "yue", "japanese": "ja",
    "korean": "ko", "vietnamese": "vi", "thai": "th", "indonesian": "id", "malay": "ms", "filipino": "fil",
    "tagalog": "tl", "swahili": "sw", "amharic": "am",
    "हिन्दी": "hi", "हिंदी": "hi", "বাংলা": "bn", "ଓଡ଼ିଆ": "or", "தமிழ்": "ta", "తెలుగు": "te", "español": "es",
    "français": "fr", "deutsch": "de", "português": "pt", "italiano": "it", "русский": "ru", "العربية": "ar",
    "中文": "zh", "日本語": "ja", "한국어": "ko",
}


def language_tag(name: str) -> str:
    """"Hindi" gives "hi" and "pt-BR" stays as it is. An unknown language gives an empty string."""
    text = (name or "").strip()
    low = text.lower()
    if low in NAMES:
        return NAMES[low]
    if re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", text):
        return text
    # "Simple Hindi", or "Hindi with English terms": the language named first.
    found = [(low.find(n), tag) for n, tag in NAMES.items() if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", low)]
    return min(found)[1] if found else ""
