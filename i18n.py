"""Display language is independent of Russian shop recognition and saved effect IDs."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCALE_DIR = ROOT / "locales"
LANGUAGE_FILE = ROOT / "local" / "language.json"
LANGUAGES = {"en": "English", "ru": "Русский"}
RU = json.loads((LOCALE_DIR / "ru.json").read_text(encoding="utf-8"))
STATS = json.loads((LOCALE_DIR / "stats.json").read_text(encoding="utf-8"))


def read_language(path=LANGUAGE_FILE):
    try:
        code = json.loads(path.read_text(encoding="utf-8"))
        if code in LANGUAGES:
            return code
    except (ValueError, OSError, TypeError):
        pass
    return "en"


def save_language(code, path=LANGUAGE_FILE):
    if code not in LANGUAGES:
        raise ValueError("Unsupported display language")
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(code) + "\n", encoding="utf-8")
    temp.replace(path)


language = os.environ.get("MIDWAY_LANGUAGE") or read_language()


def tr(message):
    return RU.get(message, message) if language == "ru" else message


def effect_name(effect):
    return tr("Item") if effect.ability == "Предмет" else effect.ability


def effect_title(effect):
    if language == "ru":
        return effect.title
    return " · ".join(STATS[label] for label in effect.labels)


def journal_text(message, code):
    """New journals are English. Existing journals without a language field are Russian."""
    if code not in LANGUAGES:
        raise ValueError("Invalid journal language")
    return RU[message] if code == "ru" else message


def journal_action(label, code):
    # Only convert exact labels produced by the roller. Never translate an item,
    # an amount, a coordinate or arbitrary text read from a saved journal.
    for base in ("Check that the menu closed", "Close open menu", "Dismiss tooltip", "Reveal bottom recipe"):
        if label == tr(base):
            return journal_text(base, code)
    for base in ("Sell", "Lock combining", "Component", "Scroll"):
        pattern = " / {}" if base in ("Sell", "Lock combining") else " / menu {}"
        for pos in range(1, 7):
            if label == tr(base) + tr(pattern).format(pos):
                suffix = pattern if pattern == " / {}" else journal_text(pattern, code)
                return journal_text(base, code) + suffix.format(pos)
    for base in ("Assemble ", "Recipe ", "recipe "):
        if label.startswith(tr(base)) and " / " not in label:
            return journal_text(base, code) + label[len(tr(base)):]
    return label


def journal_line(action, code):
    amount = journal_text(" for {}", code).format(action.price) if action.price else ""
    return "  " + journal_action(action.action, code) + amount
