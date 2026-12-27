import ast
import json
import re

import pytest

import i18n

CODES = [c for c in i18n.LANGUAGES if c != "en"]


@pytest.fixture
def language():
    yield i18n.load
    i18n.load("en")
    i18n.missing.clear()


def texts_in_code():
    """Every text given directly to tr()."""
    for path in [*i18n.FOLDER.parent.glob("*.py"), *i18n.FOLDER.parent.glob("[msu]*/*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args:
                if isinstance(node.args[0], ast.Constant):
                    yield node.args[0].value


@pytest.mark.parametrize("code", CODES)
def test_every_text_is_translated_with_its_placeholders(code):
    table = json.loads((i18n.FOLDER / f"{code}.json").read_text(encoding="utf-8"))
    used = set(texts_in_code())
    assert len(used) > 250 and not used - set(table)
    for english, text in table.items():
        assert text.strip() and sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", english)), english


@pytest.mark.parametrize("code", CODES)
def test_the_whole_window_speaks_the_language(code, language, request):
    """Also covers the texts that are not given to tr() directly, such as titles and settings."""
    assert language(code) == code
    i18n.missing.clear()
    island = request.getfixturevalue("island")
    from ui.settings_window import SettingsWindow
    for key in [*island.modules, None]:
        island.expand(key) if not island.is_expanded else island.switch(key)
        island.finish()
        island.grab()
    w = SettingsWindow(island.hub)
    w.grab()
    w.close()
    assert not i18n.missing


def test_the_language_of_windows_is_the_default(language, monkeypatch):
    class System:
        def uiLanguages(self):
            return ["it-IT", "pt-BR", "en-US"]
    monkeypatch.setattr(i18n.QLocale, "system", staticmethod(System))
    assert language("") == "pt"


def test_translating_twice_changes_nothing(language):
    language("es")
    assert i18n.tr(i18n.tr("Close (Esc)")) == "Cerrar (Esc)" and not isinstance(i18n.tr("x").upper(), i18n.Text)
