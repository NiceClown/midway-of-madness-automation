"""Small, serialisable launcher model. No window creation, input or game access."""
from i18n import tr
import json
from functools import lru_cache
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parent
LOCAL=ROOT/"local"
PREFS=LOCAL/"launcher.json"
ASSETS=ROOT/"assets"
SPECIAL=("relic","relic_part","event")
GROUPS={"all":"All","special":"Midway","item":"Standard","component":"Components"}
KINDS={"relic":"Antique","relic_part":"Antique part","event":"Event item",
       "item":"Standard item","component":"Component"}
LIMITS={"reserve":"Gold reserve","max_recipe":"Max recipe price",
        "max_per_roll":"Max per roll","max_gross":"Total budget","max_rolls":"Roll limit"}
EXTRA_ITEMS=("Aether Lens","Force Staff","Kaya","Necronomicon","Oblivion Staff","Veil of Discord")
ALIASES={"дейдалус":"Daedalus","даедалус":"Daedalus","кристалис":"Crystalys","кристаллис":"Crystalys",
         "фейзы":"Phase Boots","молнии":"Maelstrom","мом":"Mask of Madness",
         "дедалус":"Daedalus","дейд":"Daedalus","даед":"Daedalus","криты":"Crystalys",
         "бкб":"Black King Bar","мкб":"Monkey King Bar","аганим":"Aghanim's Scepter",
         "форс":"Force Staff","форс стафф":"Force Staff","вангард":"Vanguard","авангард":"Vanguard",
         "драгон ленс":"Dragon Lance","яша":"Yasha","кая":"Kaya","санж":"Sange",
         "маелстром":"Maelstrom","дезоль":"Desolator","бабочка":"Butterfly",
         "некра":"Necronomicon","юл":"Eul's Scepter of Divinity","шива":"Shiva's Guard",
         "вампир фэнгс":"Vampire Fangs","клыки":"Vampire Fangs","метла":"Broom Handle",
         "апекс":"Apex","баллиста":"Ballista","балиста":"Ballista","доспехи арканиста":"Arcanist's Armor",
         "книга мёртвых":"Book of the Dead","воля дьявола":"Devil's Will","туника эльфа":"Elven Tunic",
         "сапоги силы":"Force Boots","кольцо гиганта":"Giant's Ring","молот":"Havoc Hammer",
         "кханда":"Khanda","рог минотавра":"Minotaur Horn","меч паладина":"Paladin Sword",
         "пятигранный меч":"Penta-Edged Sword","нож принца":"Prince's Knife",
         "тапочки бездны":"Slippers of the Abyss","призма":"Spell Prism","телескоп":"Telescope",
         "вечная реликвия":"Timeless Relic","сапоги эрмакора":"Treads of Ermacor",
         "плащ трикстера":"Trickster Cloak","трезубец":"Trident","трайдент":"Trident",
         "мантия":"Vermillion Robe","топор мстителя":"Vindicator's Axe",
         "жезл":"Wand of the Brine","взгляд наблюдателя":"Watcher's Gaze",
         "вамбрейс":"Vambrace","наручи":"Vambrace","зачарованный колчан":"Enchanted Quiver",
         "талисман феи":"Fairy's Trinket","оптика":"Keen Optic","шкура старого волка":"Pelt of the Old Wolf",
         "квикенинг":"Quickening Charm","ускоряющий амулет":"Quickening Charm"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=1)
def artwork():
    """Illustrations and reference data only. Never used to validate a purchase."""
    try:
        data=load(ASSETS/"catalog.json")
        if isinstance(data,dict) and all(isinstance(data.get(k),dict) for k in ("items","heroes")):
            return data
    except (OSError,ValueError):
        pass
    return {"items":{},"heroes":{}}


def catalog():
    data=load(ROOT/"choices.json")
    names=set(data["items"]).union(EXTRA_ITEMS,artwork()["items"])
    return sorted(names,key=str.casefold),sorted(data["heroes"])


@lru_cache(maxsize=1)
def pools():
    """Verified normal shop columns. No fallback to the global list."""
    try:
        data=load(ASSETS/"pools.json")
        if isinstance(data,dict) and isinstance(data.get("heroes"),dict):
            return data["heroes"]
    except (ValueError,OSError):
        pass
    return {}


def hero_items(hero):
    row=pools().get(hero)
    if not isinstance(row,dict):
        return []
    known=artwork()["items"]
    for field in ("items","relics"):
        if not isinstance(row.get(field),list) or not row[field]:
            return []
        if any(not isinstance(name,str) or name not in known for name in row[field]):
            return []
    names=set(row["items"])
    for relic in row["relics"]:
        info=known[relic]
        if info.get("kind")!="relic" or hero not in info.get("heroes",()):
            return []
        names.add(relic)
        # Only the six intermediate relics can be inherited this way.
        # The recipe must belong to this hero. Base ingredients are not targets.
        names.update(part for part in info.get("recipe",())
                     if known.get(part,{}).get("kind")=="relic_part")
    return sorted(names,key=str.casefold)


def check_pool(hero,item,via=""):
    allowed=hero_items(hero)
    if not allowed:
        raise ValueError(tr("No verified item list for this hero. Check the catalog files."))
    for name in (item,via):
        if name and name not in allowed:
            raise ValueError(tr("Hero {} cannot receive {}. Choose an item from this hero’s pool.").format(hero, name))


def image_path(name,folder="items"):
    if folder=="abilities" and re.fullmatch(r"[a-z0-9_-]+\.webp",name):
        return ASSETS/folder/name
    if folder not in ("items","heroes") or name not in artwork()[folder]:
        return None
    return ASSETS/folder/(normal(name)+".webp")


def in_group(name,group):
    kind=artwork()["items"].get(name,{}).get("kind","item")
    return group=="all" or (kind in SPECIAL if group=="special" else kind==group)


def filtered(items,group="all",query=""):
    text=query.strip().casefold()
    needle=normal(text)
    needle={"antiques":"реликвии","relics":"реликвии","midway":"балаган"}.get(needle,needle)
    if needle in ("реликвии","балаган"):
        return [n for n in items if in_group(n,group) and in_group(n,"special")
                and (needle=="балаган" or artwork()["items"][n]["kind"]=="relic")]
    aliases={target for alias,target in ALIASES.items() if needle and needle in normal(alias)}
    hits=[name for name in items if in_group(name,group) and (name in aliases or needle in normal(name))]
    direct=ALIASES.get(text,text)
    if needle:
        hits.sort(key=lambda name:(normal(name)!=normal(direct),not normal(name).startswith(needle)))
    return hits


def describe_item(name,hero):
    data=artwork()["items"].get(name,{})
    label=tr(KINDS.get(data.get("kind"),"Custom item"))
    if data.get("heroes"):
        hint=tr("in hero pool") if hero in data["heroes"] else tr("outside hero pool")
        return f"{label}   •   {hero} {hint} Unlucky", " + ".join(data["recipe"])
    if data.get("kind")=="event":
        return label,tr("This item has not been confirmed in the main shop columns.")
    uses=[n for n,info in artwork()["items"].items()
          if name in info.get("recipe",()) and hero in info.get("heroes",())]
    if uses:
        return label,tr("Builds into ") + "  /  ".join(uses)
    return label,tr("Availability depends on the hero and the current shop.")


def defaults():
    roll=load(ROOT/"roll.json")
    return dict(item=roll["item"],hero=roll["hero"],client="ru",column=3,skip_negative=True,rapid=True,gpu=True,
                collect=False,via=roll.get("via",""),continuous=True,
                **{name:roll[name] for name in LIMITS})


def normal(text):
    return re.sub(r"[\W_]+","",text.casefold().replace("ё","е"))


def item_name(text,items):
    text=text.strip()
    value=ALIASES.get(text.casefold(),text)
    return next((name for name in items if normal(name)==normal(value)),value)


def suggested_via(item):
    chain=load(ROOT/"roll.json")
    return chain.get("via","") if normal(item)==normal(chain["item"]) else ""


def validated(values,*,allow_empty=False):
    v={k:values[k] for k in defaults() if k not in ("client","rapid","gpu")}
    v["rapid"]=values.get("rapid",True)
    v["gpu"]=values.get("gpu",True)
    v["client"]=values.get("client","ru")
    if v["client"] not in ("ru","en"):
        raise ValueError(tr("Unknown Dota 2 language."))
    items,heroes=catalog()
    if v["hero"] not in heroes:
        raise ValueError(tr("Select a hero."))
    for field in ("skip_negative","collect","continuous","rapid","gpu"):
        if type(v[field]) is not bool:
            raise ValueError(tr("Invalid launch settings."))
    for name in ("item","via"):
        text=v[name]
        if not isinstance(text,str) or len(text)>64 or (text and (text.strip().startswith("-") or not text.isprintable())):
            raise ValueError(tr("Use the item name shown in the shop header."))
        v[name]=item_name(text,items)
    if not v["item"] and not allow_empty:
        raise ValueError(tr("Select an item."))
    check_pool(v["hero"],v["item"],v["via"])
    if v["collect"] and v["item"] and v["via"]==v["item"]:
        raise ValueError(tr("Target and prerequisite must be different."))
    if type(v["column"]) is not int or v["column"] not in (1,2,3,4):
        raise ValueError(tr("Choose a column."))
    for name,caption in LIMITS.items():
        caption=tr(caption)
        if not str(v[name]).strip().isascii() or not str(v[name]).strip().isdigit():
            raise ValueError(caption+tr(" requires a whole number."))
        v[name]=int(v[name])
        if v[name]<1 and name not in ("reserve","max_recipe"):
            raise ValueError(caption+tr(" requires a positive number."))
    return v


def compatible(values):
    """Clear obsolete targets without silently switching the hero or the spending limits."""
    v=dict(values)
    allowed=hero_items(v["hero"])
    for field in ("item","via"):
        name=item_name(v[field],allowed) if isinstance(v[field],str) else ""
        v[field]=name if name in allowed else ""
    if not v["item"]:
        v["via"]=""
    return v


def preferences(path=PREFS):
    v=defaults()
    if path.is_file():
        try:
            v=compatible({**v,**load(path)})
            return validated(v,allow_empty=True)
        except (OSError,ValueError,KeyError,TypeError):
            pass
    return compatible(defaults())


def save(values,path=PREFS,*,allow_empty=False):
    data=validated(values,allow_empty=allow_empty)
    path.parent.mkdir(exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(path)
    return data


def calibration_for(hero):
    # Calibration describes the HUD and inventory. It never selects a hero.
    own=normal(hero)
    if (LOCAL/(own+".json")).is_file():
        return own
    try:
        base=load(LOCAL/"samples.json") if (LOCAL/"samples.json").is_file() else {}
        if base.get("native"):
            return "samples"
        name=load(ROOT/"roll.json").get("profile","")
        if name and name.isalnum() and (LOCAL/(name+".json")).is_file():
            sample=load(LOCAL/(name+".json"))
            if sample.get("native") and (not base or sample["layout"]["size"]==base["layout"]["size"]):
                return name
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        pass
    return ""


def command(values,*,live=False,approval=None):
    v=validated(values)
    python=Path(sys.executable)
    if python.name.lower()=="pythonw.exe":
        python=python.with_name("python.exe")
    args=[str(python),"-B","-u","-X","utf8",str(ROOT/"shop.py")]
    args+=(["live","--confirm","SOLO"] if live else ["scan","--dry-run"])
    if v["client"]=="en":
        args+=["--client","en"]
    args+=["--collect" if v["collect"] else "--find-only","--fast","--any-effect",
           "--hero",v["hero"],"--manual-hero","--item",v["item"],"--column",str(v["column"]),"--switch-after","2"]
    if v["rapid"]:
        args.append("--rapid")
    profile=calibration_for(v["hero"])
    if profile:
        args+=["--profile",profile]
    if v["collect"] and v["via"]:
        args+=["--via",v["via"]]
    if v["skip_negative"]:
        args.append("--skip-negative")
    if approval is not None:
        if approval.hero!=v["hero"]:
            raise ValueError(tr("The selected augment pool belongs to another hero."))
        args.extend(approval.args())
    if live and v["continuous"]:
        args.append("--continuous")
    for name in LIMITS:
        args+=["--"+name.replace("_","-"),str(v[name])]
    return args
