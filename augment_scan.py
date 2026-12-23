"""Check only the matched offer. An ability and all its stats must share a card."""
from i18n import STATS,tr,effect_name,effect_title
from functools import lru_cache
import json

import numpy as np

from augments import ROOT,LABELS,effects_for
from engine import exact_labels,key,words
from ocr import Stop,print_image
from penalties import penalty_rows
from vision import card_bounds,card_pixels

# The Russian HUD also uses English stat names. Never accept a substring,
# a single term from a pair or two incomplete lines on different components.
@lru_cache(maxsize=1)
def custom_labels():
    path=ROOT/"local"/"effect_labels.json"
    if not path.exists():
        return {}
    try:
        raw=json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw,dict):
            raise ValueError()
        for hero,changes in raw.items():
            if not isinstance(changes,dict):
                raise ValueError()
            for code,labels in changes.items():
                if (code not in effects_for(hero) or not isinstance(labels,list) or not 1<=len(labels)<=6
                        or not all(isinstance(t,str) and words(t) and len(t)<100 and "|" not in t for t in labels)):
                    raise ValueError()
        return raw
    except (OSError,TypeError,ValueError) as exc:
        raise Stop(tr("Check local/effect_labels.json. Each entry needs a hero, a code and all stat labels.")) from exc


# Some in-game labels differ from the shorter names in the picker. Scope
# each alternate set to one exact effect, never to a generic word like Damage.
EN_CARD_LABELS = {
    "bodyguard-4ba6854d": ("Bonus base attack damage",),
    "dispose-a0847f33": ("Impact damage",),
    "dispose-bc182649": ("Slow duration", "Movement slow", "Landing radius"),
    "calldown-41519894": ("Radius", "Missile slow"),
    "calldown-4e3d35ba": ("Missile damage", "Strikes"),
    "homingmissile-392ab348": ("Damage amplification duration", "Damage amplification"),
}


def variants(effect, *, english=False):
    if english:
        yield tuple(STATS[label] for label in effect.labels)
        if effect.id in EN_CARD_LABELS:
            yield EN_CARD_LABELS[effect.id]
        if effect.labels == ("Уровень способности",):
            yield ("Levels",)
    yield tuple(label+"|"+LABELS[label] if label in LABELS else label for label in effect.labels)
    # In a shop card Dead Shot can show just one common radius line.
    if effect.ability=="Dead Shot" and "Конечный радиус рикошета" in effect.labels:
        yield ("Радиус|Radius",)
    if effect.ability=="Fury Swipes" and len(effect.labels)>1:
        yield ("Время сброса","Время сброса боссы")


def resolve(hero,ability,description,*,english=False):
    """Unique canonical ID, independent of line order, numeric roll and rarity."""
    name=key(ability)
    if not name or not words(description):
        raise Stop(tr("Empty augment label"))
    aliases=custom_labels().get(hero,{})
    matches=[]
    for effect in effects_for(hero).values():
        if effect.ability=="Предмет":
            if name not in ("предмет","item","itemaugment","примочкапредмета"):
                continue
        elif key(effect.ability)!=name:
            continue
        versions=list(variants(effect,english=english))
        if effect.id in aliases:
            versions.append(aliases[effect.id])
        if any(exact_labels(description,labels) for labels in versions):
            matches.append(effect.id)
    if len(matches)!=1:
        raise Stop(tr("Unclear augment {} / {}").format(ability, description))
    return matches[0]


def regions(strip):
    bad=penalty_rows(strip,require_all=True)
    for number,(y,end) in enumerate(card_bounds(strip),1):
        if end-y<=87:
            continue
        block=card_pixels(strip,y,end)
        if number in bad:
            # Distinguish a red standalone curse from a penalty below a normal card.
            b,g,r=np.median(block[83:145,25:235],axis=(0,1))
            if r-g>20 and r-b>14 and g<.68*r:
                yield number,None
                continue
            block=block[:-39]
        if len(block)<175 or end>952:
            raise Stop(tr("Some augment labels are hidden"))
        yield number,block


def english_readings(active,hero,ocr):
    """Use independent contrasts for bright, disabled and compressed cards."""
    results={}
    votes={i:[] for i in active}
    for scale,low,high in ((3,70,145),(2.5,66,128),(2.6,96,181),(2.5,105,177),
                           (3,52,130),(2,120,185),(3.3,112,192)):
        tiles={}
        for i,block in active.items():
            if i not in results:
                tiles[i,0]=print_image(block[81:109,14:251],scale,low,high)
                tiles[i,1]=print_image(block[109:-40,14:259],scale,low,high)
        if not tiles:
            break
        raw=ocr.batch("en-US",tiles)
        for i in active:
            if i in results:
                continue
            try:
                code=resolve(hero,raw[i,0],raw[i,1],english=True)
            except Stop:
                continue
            if votes[i] and votes[i][0]!=code:
                raise Stop(tr("The two readings disagree"))
            votes[i].append(code)
            if len(votes[i])==2:
                results[i]=code
    for i in active:
        if i not in results:
            raise Stop(tr("English augment not confirmed on component {}.").format(i))
    return results


def read_offer(strip,hero,ocr):
    english_client = getattr(ocr,"client","ru") == "en"
    regions_by_slot=dict(regions(strip))
    if not regions_by_slot:
        return ()
    active={number:block for number,block in regions_by_slot.items() if block is not None}
    found={number:"curse" for number,block in regions_by_slot.items() if block is None}
    if active and english_client:
        found.update(english_readings(active,hero,ocr))
    elif active:
        skills={}
        stats={}
        for i,block in active.items():
            skills[i,0]=print_image(block[81:109,14:251])
            skills[i,1]=print_image(block[81:109,14:251],2.5,105,177)
            stats[i,0]=print_image(block[109:-40,14:259],2.6,96,181)
            stats[i,1]=print_image(block[109:-40,14:259],2.3,110,186)
        titles=ocr.batch("en-US",skills)
        details=ocr.batch("ru",stats)
        # A generic modifier may have a Russian heading above the stat lines.
        # Only retry unrecognised headings. The same two-pass rule still applies.
        known={key(e.ability) for e in effects_for(hero).values()}|{"item","itemaugment","примочкапредмета"}
        retry={k:tile for k,tile in skills.items() if key(titles[k]) not in known}
        if retry:
            for k,title in ocr.batch("ru",retry).items():
                if key(title) in known:
                    titles[k]=title
        for i in active:
            try:
                pair=[]
                for p in (0,1):
                    try:
                        pair.append(resolve(hero,titles[i,p],details[i,p]))
                    except Stop as exc:
                        # English lines such as MANA COST are sometimes transcribed
                        # as Cyrillic. Retry that same patch in English, never fuzzy-match.
                        english=ocr.batch("en-US",{(i,p):stats[i,p]})[i,p]
                        try:
                            pair.append(resolve(hero,titles[i,p],english))
                        except Stop:
                            raise exc
                if pair[0]!=pair[1]:
                    raise Stop(tr("The two readings disagree"))
                found[i]=pair[0]
            except Stop as exc:
                raise Stop(tr("Component {}. {}").format(i, exc)) from exc
    return tuple(sorted(found.items()))


def accepted(rows,approval):
    if not approval.ids:
        return True
    flags=[code in approval.ids for _,code in rows]
    return bool(flags) and (all(flags) if approval.only else any(flags))


def applicable(view,index):
    pool=view.cfg.get("approval")
    if not pool or not pool.ids:
        return None
    if pool.hero!=view.cfg["target"]["hero"]:
        raise Stop(tr("Augment pool belongs to a different hero"))
    if view.names[index]==key(view.cfg["target"]["item"]):
        return pool
    if pool.via and view.names[index]==key(view.cfg.get("approved_via") or ""):
        return pool
    return None


def review(view,index,*,announce=False):
    """Returns an offer-bound signature, () for no filter, None on known mismatch."""
    pool=applicable(view,index)
    if pool is None:
        return ()
    cache=getattr(view,"_augments",None)
    if cache is None:
        cache=view._augments={}
    if index not in cache:
        try:
            cache[index]=read_offer(view.cols[index],pool.hero,view.ocr)
        except Stop as exc:
            raise Stop(tr("Column {}, {}. {}").format(index + 1, view.titles[index], exc)) from exc
    rows=cache[index]
    ok=accepted(rows,pool)
    if announce and view.cfg.get("on_switch"):
        table=effects_for(pool.hero)
        captions=[f"{num}. {effect_name(table[code])} / {effect_title(table[code])}" if code in table
                  else tr("{}. Cursed").format(num) for num,code in rows]
        message=" | ".join(captions) or tr("No augments")
        view.cfg["on_switch"](tr("{} | {} | column {} | {}").format(tr("Augments") if ok else tr("Skip"), view.titles[index], index + 1, message))
    return rows if ok else None
