"""Transaction policy. No mouse, desktop or network APIs here."""
from i18n import tr
from dataclasses import dataclass
from itertools import product
import json
import math
import re
import time
from ocr import ROOT, Stop


def key(s):
    return re.sub(r"[\W_]+", "", s.casefold().replace("ё", "е"))


def words(s):
    return re.findall(r"[a-zа-я]+", s.casefold().replace("ё", "е"))


def exact_labels(text, labels):
    # Never pool words across two cards. Require every whole label exactly once.
    rest = " " + " ".join(words(text)) + " "
    if not labels or any(not words(label) for label in labels):
        return False
    alternatives = [[a for a in part.split("|") if words(a)] for part in labels]
    for combination in product(*alternatives):
        buf = rest
        for label in sorted(combination, key=len, reverse=True):
            pattern = " " + " ".join(words(label)) + " "
            if pattern not in buf:
                break
            buf = buf.replace(pattern, " ", 1)
        else:
            if not buf.strip():
                return True
    return False


@dataclass(frozen=True)
class Card:
    name: str
    price: int | None
    available: bool = False
    ability: str = ""
    description: str = ""
    top: int = 0
    bottom: int = 0
    owned: bool = False


@dataclass(frozen=True)
class Offer:
    item: str
    cards: tuple[Card, ...]
    total: int = 0


@dataclass(frozen=True)
class State:
    hero: str
    gold: int
    slots: tuple[str, ...]
    offers: tuple[Offer, ...]
    # Candidate columns only. An active, verified zero is required separately.
    eligible: tuple[int, ...] = ()

    @property
    def names(self):
        return tuple(key(o.item) for o in self.offers)


@dataclass(frozen=True)
class Action:
    kind: str
    col: int
    item: str
    slot: int = -1
    price: int = 0
    button: str = "left"


def read_config():
    cfg = json.loads((ROOT / "settings.json").read_text(encoding="utf8"))
    choices = json.loads((ROOT / "choices.json").read_text(encoding="utf8"))
    cfg["choices"] = choices
    validate(cfg)
    return cfg


def validate(cfg):
    t, limits = cfg["target"], cfg["limits"]
    if not all(key(t[f]) for f in ("item", "hero", "ability", "effect")):
        raise Stop(tr("Target missing"))
    if not isinstance(t["labels"], list) or not 1 <= len(t["labels"]) <= 6 or any(
            len(g.split("|")) > 4 or any(not words(p) for p in g.split("|")) for g in t["labels"]):
        raise Stop(tr("Enter the exact effect labels shown in the shop"))
    for name in ("max_rolls", "max_gross", "reserve", "max_per_roll", "max_seconds",
                 "settle_ms", "sale_seconds", "wait_seconds"):
        val = limits[name]
        if (type(val) not in (int, float) or not math.isfinite(val)
                or val < (0 if name == "reserve" else .01)):
            raise Stop(tr("Invalid limit: ") + name)
    if any(type(limits[k]) is not int for k in ("max_rolls", "max_gross", "reserve", "max_per_roll")):
        raise Stop(tr("Roll count and gold must be whole numbers"))
    if limits["settle_ms"] < 90 or limits["wait_seconds"] > 10:
        raise Stop(tr("Check timing settings"))
    if type(cfg["controls"]["blank_if_total_matches"]) is not bool:
        raise Stop(tr("blank_if_total_matches must be true or false"))
    if any(cfg["controls"][b] not in ("left", "right") for b in ("buy_button","recipe_button")):
        raise Stop(tr("Set buttons to left or right"))


def find_target(s, cfg):
    t = cfg["target"]
    if not key(s.hero) or key(s.hero) != key(t["hero"]):
        raise Stop(tr("Hero differs or name unreadable: ") + s.hero)
    if len(s.offers) not in (3,4):
        raise Stop(tr("Three or four columns required"))
    errors = []
    for col, o in enumerate(s.offers):
        if len(key(o.item)) < 2 or not o.cards:
            errors.append(tr("Unconfirmed column {}: {}").format(col + 1, o.item))
            continue
        if cfg.get("any_effect") and key(o.item)==key(t["item"]):
            return col, Card(tr("any augment"),None)
        for c in o.cards:
            if not key(c.name) or bool(c.ability) != bool(c.description):
                errors.append(tr("Unreadable card {}").format(col + 1))
                continue
            if key(o.item) != key(t["item"]) or not c.ability:
                continue
            if key(c.ability) != key(t["ability"]):
                skills = cfg["choices"]["heroes"].get(t["hero"], {})
                if key(c.ability) not in {key(a) for a in skills}:
                    errors.append(tr("Unrecognized ability: ") + c.ability)
                continue
            if exact_labels(c.description, t["labels"]):
                return col, c
            prefix = t["hero"] + "/" + t["ability"] + "/"
            if not any(k.startswith(prefix) and k != prefix+t["effect"]
                       and exact_labels(c.description, labels)
                       for k, labels in cfg["effect_labels"].items()):
                errors.append(tr("Unclear variant ") + c.ability + ": " + c.description)
    if errors:
        raise Stop("; ".join(errors))
    return None


def plan(s, cfg, gross):
    if len(s.slots) != 6 or any(v == "?" for v in s.slots):
        raise Stop(tr("Could not identify all six inventory slots"))
    limits = cfg["limits"]
    problems, candidates = [], []
    for col, o in enumerate(s.offers):
        parts = [c for c in o.cards if not c.owned]
        if col not in s.eligible:
            problems.append(tr("free recipe unconfirmed"))
        elif len(parts)<2:
            problems.append(tr("cannot lock before final purchase"))
        elif s.slots.count("") < len(parts)+1:
            problems.append(tr("not enough space for parts and recipe"))
        elif any(not p.available or type(p.price) is not int or p.price <= 0 for p in parts):
            problems.append(tr("component unavailable or price unknown"))
        elif len({key(p.name) for p in o.cards}) != len(o.cards):
            problems.append(tr("duplicate components"))
        else:
            cost = sum(p.price for p in parts)
            if (cost > limits["max_per_roll"] or cost + gross > limits["max_gross"]
                    or s.gold - cost < limits["reserve"]):
                problems.append(tr("budget or reserve reached"))
            else:
                candidates.append((cost,len(parts),col,parts))
                problems.append(tr("available"))
    if not candidates:
        raise Stop(" | ".join(f"{i+1}: {p}" for i,p in enumerate(problems)))
    _, _, col, parts = min(candidates)
    return col, parts


def changed_slot(old, new, idx, expected, delta):
    if (key(new.hero) != key(old.hero) or new.gold != old.gold + delta
            or len(new.slots) != 6 or len(old.slots) != 6):
        raise Stop(tr("Hero, slots or gold mismatch. Expected {}, observed {}").format(old.gold + delta, new.gold))
    diff = [i for i, (a, b) in enumerate(zip(old.slots, new.slots)) if a != b]
    if len(diff) != 1 or (idx is not None and diff != [idx]):
        raise Stop(tr("Components merged, moved or changed multiple slots"))
    pos = diff[0]
    if new.slots[pos] != expected or (idx is None and old.slots[pos] != ""):
        raise Stop(tr("Unexpected item or missing lock in changed slot"))
    return pos


def run(port, cfg, *, live=False, log=print, now=time.monotonic):
    """Port.observe(full) reads a stable screen. Port.act never retries clicks."""
    validate(cfg)
    limits = cfg["limits"]
    gross = cycles = 0
    start = now()
    port.deadline = start + limits["max_seconds"]

    def guard():
        if now() >= port.deadline:
            raise Stop(tr("Time limit reached"))
        port.check()

    def step(action, full=False):
        guard()
        log(tr("  {} {} / column {}").format(action.kind, action.item, action.col + 1)
            + (tr(" / slot {}").format(action.slot + 1) if action.slot >= 0 else ""))
        port.act(action)
        guard()
        return port.observe(full)

    def match(state, pending=False):
        found = find_target(state, cfg)
        if found:
            i, card = found
            message = (tr("FOUND | {} | column {}: {} / {} / {} — {}").format(state.hero, i + 1, state.offers[i].item, card.name, card.ability, card.description))
            if cfg.get("any_effect"):
                message=tr("FOUND | {} | column {}: {} for {}").format(state.hero, i + 1, state.offers[i].item, state.offers[i].total)
            if pending:
                message += tr(" | Stopped before sale. Purchased components remain in inventory.")
            port.notify(message)
            return message
        return None

    guard()
    current = port.observe(True)
    while True:
        guard()
        log(tr("Balance {} | spent {} | completed {} | hero {}").format(current.gold, gross, cycles, current.hero))
        log(tr("Slots: ") + " / ".join(label or "—" for label in current.slots))
        for col, offer in enumerate(current.offers, 1):
            log(tr("{}. {} (total {})").format(col, offer.item, offer.total))
            for card in offer.cards:
                note = f" / {card.ability}: {card.description}" if card.ability else ""
                log("    {} {}{}{}".format(card.name, card.price if card.price is not None else '?', '' if card.available else tr(" [unavailable]"), note))
        result = match(current)
        if result:
            return result
        if cycles >= limits["max_rolls"]:
            return tr("Roll limit reached")
        try:
            col, parts = plan(current, cfg, gross)
        except Stop as e:
            if live:
                raise
            return tr("Dry run. No confirmed roll: ") + str(e)
        if not live:
            return (tr("Dry run. Column {}, plan: {} → lock → ").format(col + 1, parts[0].name)
                    + " → ".join(p.name for p in parts[1:]) + tr(" → free recipe → verify → refund"))
        source = current.offers[col].item
        port.preflight(col, parts)
        previous = current
        bought = []
        time_limit = now() + limits["sale_seconds"]
        port.sale_deadline = min(time_limit, port.deadline)
        for i, part in enumerate(parts):
            if now() >= time_limit:
                raise Stop(tr("Refund window expired"))
            item = key(part.name)
            nxt = step(Action("buy", col, part.name, price=part.price, button=cfg["controls"]["buy_button"]))
            gross += part.price
            if nxt.names != previous.names:
                raise Stop(tr("Offers changed unexpectedly on purchase"))
            slot = changed_slot(previous, nxt, None, item, -part.price)
            previous = nxt
            if i == 0:
                nxt = step(Action("lock", col, part.name, slot))
                if previous.names != nxt.names:
                    raise Stop(tr("Offer changed while locking"))
                changed_slot(previous, nxt, slot, "locked:"+item, 0)
                previous = nxt
            bought.append((slot, part, previous.slots[slot]))
        if now() >= time_limit:
            raise Stop(tr("Refund window expired before recipe"))
        nxt = step(Action("recipe", col, source, button=cfg["controls"]["recipe_button"]), True)
        recipe_pos = changed_slot(previous, nxt, None, "recipe:"+key(source), 0)
        if [i for i, (a,b) in enumerate(zip(previous.names, nxt.names)) if a != b] != [col]:
            raise Stop(tr("Could not confirm that only the selected column changed"))
        result = match(nxt, pending=True)
        if result:
            return result
        previous = nxt
        for slot, part, label in bought:
            if previous.slots[slot] != label or now() >= time_limit:
                raise Stop(tr("Slot or refund deadline changed"))
            nxt = step(Action("sell", col, part.name, slot, part.price), slot == bought[-1][0])
            if previous.names != nxt.names:
                raise Stop(tr("Shop changed during sale"))
            changed_slot(previous, nxt, slot, "", part.price)
            previous = nxt
        expected = list(current.slots)
        expected[recipe_pos] = "recipe:"+key(source)
        if previous.gold != current.gold or previous.slots != tuple(expected):
            raise Stop(tr("Refund or inventory check failed"))
        log(tr("  Refunded {}. Recipe left in slot {}.").format(sum((p.price for p in parts)), recipe_pos + 1))
        cycles += 1
        port.sale_deadline = float("inf")
        current = previous
