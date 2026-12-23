"""Hero-scoped effect catalogue and launcher preferences. No screen or network access."""
from i18n import tr
from dataclasses import asdict,dataclass
from functools import lru_cache
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent
ASSETS=ROOT/"assets"
PREFERENCES=ROOT/"local"/"approved.json"


LABELS={
    "Перезарядка":"Cooldown|Время перезарядки|Снижение перезарядки",
    "Расход маны":"Mana Cost|Затраты маны|Снижение расхода маны",
    "Уровень способности":"Доп уровни способности|Доп уровень способности|Дополнительные уровни способности|Уровни способности|Extra ability levels|Ability level|Ability levels",
    "Дополнительный урон":"Bonus damage|Доп урон",
    "Доп. базовый урон":"Base damage bonus|Базовый урон бонус|Bonus base damage",
    "Урон":"Damage","Длительность":"Duration","Длительность эффекта":"Duration|Длительность",
    "Ударов в комбинации ярости":"Strikes per fury|Strikes за fury",
    "Урон от пульсации":"Урон от импульса|Pulse damage",
    "Радиус пульсации":"Радиус импульса|Радиус от пульсации|Pulse radius",
    "Число призраков":"Количество призраков|Revenant count|Revenants count",
    "Макс. скорость":"Max speed|Максимальная скорость",
    "Макс. дальность отталкивания":"Max knockback distance|Макс отталкивание дистанция",
    "Урон по области":"Урон при попадании|Impact damage",
    "Шанс":"Chance","Вампиризм":"Lifesteal","Радиус":"Radius",
    "Урон в секунду":"Damage per second","Базовый урон":"Base damage",
    "Дальность применения":"Cast range","Длительность оглушения":"Stun duration",
    "Здоровье общего барьера":"Shared barrier amount","Скорость атаки":"Attack speed",
    "Второй заряд":"Extra charge|Дополнительный заряд","Активная способность":"Active ability",
    "Базовые характеристики":"Base stats","Общий усилитель":"Augment amplifier",
    "Соседний усилитель":"Adjacent amplifier","Усилитель Acorn Shot":"Acorn Shot amplifier",
}


@dataclass(frozen=True)
class Effect:
    id: str
    ability: str
    labels: tuple
    icon: str

    @property
    def title(self):
        return " · ".join(self.labels)

    @property
    def search_terms(self):
        # Allow the mixed Russian/English text used in the shop as well as the catalogue wording.
        terms=[self.ability+" "+self.title]
        for label in self.labels:
            terms.extend(LABELS.get(label,"").split("|") if label in LABELS else ())
            if label=="Перезарядка":
                terms.extend(("кд","кулдаун"))
        return terms

    @property
    def badge(self):
        return "badge-"+badge(self.title)+".webp"


def badge(title):
    text=title.casefold()
    # Keep two bonuses on the same spell visually distinct even when both mention damage.
    for part,code in (("уменьшение урона","shield"),("урон от скорости","speed"),
                      ("доп. урон по капитанам","group"),("лечение и мана","group"),
                      ("урон ядер","radius"),("число залпов","group"),("пронзённых","group"),("доп. целей","range"),
                      ("уменьшение перезарядок","duration"),
                      ("перезаряд","time"),("уров","level"),("шанс","chance"),
                      ("оглуш","stun"),("длитель","duration"),("дальност","range"),
                      ("радиус","radius"),("урон","damage"),("вампир","health"),
                      ("лечени","health"),("здоров","health"),("барьер","shield"),
                      ("брон","shield"),("сопротив","shield"),("скорост","speed"),
                      ("число","group"),("заряд","group"),("время","time"),
                      ("интервал","time"),("атак","damage"),("духов","group"),
                      ("целей","group"),("отскоков","group"),("ширина","radius"),
                      ("расширение","range"),("расстояние","range"),("ракет","group"),
                      ("маны","health"),("эффектов","group")):
        if part in text:
            return code
    return "other"


@lru_cache(maxsize=1)
def catalogue():
    data=json.loads((ASSETS/"augments.json").read_text(encoding="utf8"))
    result={}
    for hero,rows in data["heroes"].items():
        group={}
        for row in rows+data["items"]:
            if row["id"]=="item-acorn" and hero!="Hoodwink":
                continue
            effect=Effect(row["id"],row["ability"],tuple(row["labels"]),row["icon"])
            if (not effect.labels or not all(effect.labels) or effect.id in group or
                    not re.fullmatch(r"[a-z0-9_-]+\.webp",effect.icon)):
                raise ValueError(tr("Invalid augment catalog for ")+hero)
            group[effect.id]=effect
        result[hero]=group
    return result


def effects_for(hero):
    if hero not in catalogue():
        raise ValueError(tr("No augments listed for ")+hero)
    return catalogue()[hero]


@dataclass(frozen=True)
class Approval:
    hero: str
    ids: tuple=()
    only: bool=False
    via: bool=False

    def __post_init__(self):
        if type(self.only) is not bool or type(self.via) is not bool or not isinstance(self.ids,tuple):
            raise ValueError(tr("Invalid augment filter mode."))
        known=effects_for(self.hero)
        if (not all(isinstance(k,str) and k in known for k in self.ids)
                or len(self.ids)!=len(set(self.ids))):
            raise ValueError(tr("Check the augment list for ")+self.hero)
        if not self.ids and (self.only or self.via):
            raise ValueError(tr("Choose at least one augment."))

    def args(self):
        flags=[token for code in self.ids for token in ("--approve",code)]
        if self.only:
            flags.append("--approved-only")
        if self.via:
            flags.append("--filter-via")
        return flags

    @property
    def selected(self):
        table=effects_for(self.hero)
        return [table[k] for k in self.ids]


def read_pools(path=PREFERENCES):
    if not path.is_file():
        return {}
    raw=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw,dict):
        raise ValueError(tr("Invalid approved.json format."))
    result={}
    for hero,v in raw.items():
        if not isinstance(v,dict) or not isinstance(v.get("ids"),list):
            raise ValueError(tr("Invalid saved augments for ")+str(hero))
        result[hero]=Approval(hero,tuple(v["ids"]),v.get("only",False),v.get("via",False))
    return result


def save_pool(selection,path=PREFERENCES):
    """Commit one hero's choices without losing other heroes or partial launcher edits."""
    all_heroes=read_pools(path)
    if selection.ids:
        all_heroes[selection.hero]=selection
    else:
        all_heroes.pop(selection.hero,None)
    data={}
    for hero,v in all_heroes.items():
        row=asdict(v)
        del row["hero"]
        data[hero]=row
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(path)
