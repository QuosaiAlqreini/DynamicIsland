"""Translations. The English text is the key, and locales/<code>.json holds the other languages.

A text without a translation shows in English. The language is read once, at the start of the app.
"""
import json
from pathlib import Path

from PyQt6.QtCore import QLocale, Qt

LANGUAGES = {"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português (Brasil)",
             "ar": "العربية"}
FOLDER = Path(__file__).resolve().parent / "locales"

code = "en"
missing = set()  # for the tests
_texts = {}
_locale = QLocale("en")


class Text(str):
    """Marks a text that was translated already, so that translating it again changes nothing."""


def load(wanted=""):
    """wanted: a code from LANGUAGES, or "" for the language of Windows."""
    global code, _texts, _locale
    if wanted not in LANGUAGES:
        wanted = next((c for c in (x[:2] for x in QLocale.system().uiLanguages()) if c in LANGUAGES), "en")
    code, _texts = "en", {}
    if wanted != "en":
        try:
            _texts = json.loads((FOLDER / f"{wanted}.json").read_text(encoding="utf-8"))
            code = wanted
        except (OSError, ValueError) as e:
            print(f"Language {wanted}: {e}")
    _locale = QLocale(code)
    return code


def direction():
    return Qt.LayoutDirection.RightToLeft if rtl() else Qt.LayoutDirection.LeftToRight


def rtl():
    return code == "ar"


def tr(text, /, **values):
    if isinstance(text, Text):
        return text
    out = _texts.get(text)
    if out is None:
        if code != "en" and text:
            missing.add(text)
        out = text
    return Text(out.format(**values) if values else out)


def day_name(d, short=False):
    return _locale.standaloneDayName(d.isoweekday(), QLocale.FormatType.ShortFormat if short else
                                     QLocale.FormatType.LongFormat)


def day_letter(weekday):
    """weekday: Monday is 0"""
    return _locale.standaloneDayName(weekday + 1, QLocale.FormatType.NarrowFormat)


def month_name(d):
    return _locale.standaloneMonthName(d.month)
