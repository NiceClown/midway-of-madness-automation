"""Single-frame checks for a supervised run. No desktop access or mouse driver."""
from i18n import tr
from dataclasses import dataclass, asdict
import json
import cv2
import numpy as np

from engine import key
from driver import Preview, Live
from ocr import Stop, print_image
from samples import icon_matches, shop_icon
from vision import (confirm_title, center, column, crop, inventory_boxes, names_only, read_gold,
                    point, norm, amount, parse_amount, card_bounds)


def require(condition, message):
    if not condition:
        raise Stop(message)


@dataclass(frozen=True)
class Click:
    action: str
    x: int
    y: int
    button: str = "left"
    price: int = 0
    menu_rect: tuple | None = None
    source_rect: tuple | None = None


def same_title(a,b):
    """Retain verified title text through faint movement in the dark wood."""
    if a.shape!=b.shape or not a.size:
        return False
    if np.array_equal(a,b):
        return True
    def pale(im):
        blue,green,red=cv2.split(im)
        return cv2.min(cv2.min(blue,green),red)
    # Both OCR profiles use the palest common channel, with thresholds
    # starting at 110. Require exact lettering, including a 1 px border.
    x,y=pale(a),pale(b)
    delta=cv2.absdiff(x,y)
    if delta.max()>6:
        return False
    light=cv2.max(x,y)
    if np.count_nonzero(light>=180)<60:
        return False
    affected=(delta!=0)
    if (light[affected]>=75).any():
        return False
    return not (cv2.dilate(light,np.ones((3,3),np.uint8))[affected]>=110).any()


class Guide:
    """Read one checked frame. Return at most one suggestion per step."""
    def __init__(self,cfg,samples,ocr,frame,*,menu_open=False,previous=None):
        self.cfg,self.samples,self.ocr,self.frame=cfg,samples,ocr,frame
        self.layout=l=cfg["layout"]
        samples.guard(frame)
        self.boxes=inventory_boxes(l)
        self.icons=[crop(frame,r) for r in self.boxes]
        self.cols=[column(frame,l,i) for i in range(len(l['columns']))]
        quick=cfg.get("fast") and previous is not None and previous.layout==l
        def same(a,b):
            return np.array_equal(a,b)
        x,y,w,h=l["money"]
        balances=[l["wallet"],(x,y,w+round(w*53/177),h)]
        unchanged=quick and same(crop(frame,balances[0]),crop(previous.frame,balances[0]))
        if unchanged and not same(crop(frame,balances[1]),crop(previous.frame,balances[1])):
            unchanged=False
            if menu_open:
                # While a non-financial menu opens only, a fading tooltip can
                # slightly change antialiasing. The full HUD must be identical.
                def money(image):
                    return amount(norm(crop(image,balances[1]),(230,42)),25,"before")
                old,new=money(previous.frame),money(frame)
                unchanged=(old.digits==new.digits and old.tile.shape==new.tile.shape
                           and cv2.absdiff(old.tile,new.tile).mean()<.6)
        self.gold=previous.gold if unchanged else read_gold(frame,l,ocr)
        if quick and menu_open:
            # The pop-up can occlude inventory. Never use this view for choosing a slot.
            self.slots=("?",)*6
        elif quick:
            labels=[]
            for i,icon in enumerate(self.icons):
                if previous.slots[i]!="?" and same(icon,previous.icons[i]):
                    labels.append(previous.slots[i])
                else:
                    label=samples.identify(icon)
                    labels.append(f"kept:{i}" if label=="kept" else label)
            self.slots=tuple(labels)
        else:
            self.slots=samples.slots(frame)
        if not menu_open:
            require("?" not in self.slots,tr("Some slots are unconfirmed"))
        manual=cfg.get("manual_hero")
        if self.cfg.get("fast") and manual:
            # Manual mode never reads the moving portrait. Retain a name only
            # while this same column still has exactly the same lettering.
            self.hero=manual
            titles=list(previous.titles) if quick else [""]*len(self.cols)
            changed={i:strip for i,strip in enumerate(self.cols)
                     if not quick or not same_title(strip[:44],previous.cols[i][:44])}
            if changed:
                first=ocr.batch("en-US",{i:print_image(s[1:43]) for i,s in changed.items()})
                second=ocr.batch("en-US",{i:print_image(s[2:44],2.3,110,186) for i,s in changed.items()})
                for i,strip in changed.items():
                    if len(key(first[i]))>=2 and key(first[i])==key(second[i]):
                        titles[i]=first[i]
                    else:
                        titles[i]=confirm_title(strip,ocr,first[i],second[i])
            self.titles=tuple(titles)
            self.names=tuple(map(key,self.titles))
            self.summary=(key(self.hero),self.gold,self.slots,self.names)
            return
        if (quick and same(crop(frame,l["hero"]),crop(previous.frame,l["hero"]))
                and all(same(a[:44],b[:44]) for a,b in zip(self.cols,previous.cols))):
            self.hero,self.titles,self.names=previous.hero,previous.titles,previous.names
            self.summary=(key(self.hero),self.gold,self.slots,self.names)
            return
        self.hero,titles=names_only(frame,l,ocr,manual_hero=manual)
        self.titles=titles
        self.names=tuple(map(key,titles))
        if not manual and key(self.hero)!=key(cfg["target"]["hero"]):
            region=norm(crop(frame,l["hero"]),(163,28))
            retry=ocr.batch("en-US",{k:print_image(region,k,60,131) for k in (3.3,3.6)})
            require(all(key(t)==key(cfg["target"]["hero"]) for t in retry.values()),tr("Hero unconfirmed"))
            self.hero=retry[3.3]
        verify={i:print_image(strip[2:44],2.3,110,186) for i,strip in enumerate(self.cols)}
        if not manual:
            verify["hero"]=print_image(norm(crop(frame,l["hero"]),(163,28)),3,60,129)
        alt=ocr.batch("en-US",verify)
        if not manual and key(alt['hero'])!=key(self.hero):
            region=norm(crop(frame,l["hero"]),(163,28))
            confirm=ocr.batch("en-US",{k:print_image(region,k,60,129) for k in (3.3,3.6)})
            require(all(key(t)==key(self.hero) for t in confirm.values()),tr("Hero readings disagree"))
        for i,n in enumerate(self.names):
            require(len(n)>=2 and n==key(alt[i]), tr("Check the header {} / {}").format(titles[i], alt[i]))
        self.summary=(key(self.hero),self.gold,self.slots,self.names)

    def state(self, focus=None):
        if not (self.cfg.get("fast") and self.cfg.get("any_effect")):
            focus=None
        return Preview(self.cfg,self.samples,self.ocr,frame=self.frame).observe(focus=focus)

    def slot(self,ref,locked=False,expected=None):
        if self.cfg.get("fast") and expected is not None:
            # Only a previously empty, predicted destination or a tracked purchase.
            require(0<=expected<len(self.icons) and self.slots[expected] not in ("","?")
                    and icon_matches(self.icons[expected],ref),tr("Item in unexpected slot"))
            require(self.samples.is_locked(self.icons[expected])==locked,tr("Check the lock"))
            return expected
        matches=[i for i,icon in enumerate(self.icons) if self.slots[i] and icon_matches(icon,ref)]
        require(len(matches)==1,tr("Expected exactly one component slot"))
        slot=matches[0]
        require(self.samples.is_locked(self.icons[slot])==locked,tr("Check the lock"))
        return slot

    def context(self,ref,initial_empty,kind,locked=False,opened=False):
        slot=self.slot(ref,locked)
        require(kind in ('sell','lock') and (not locked or kind=='sell') and slot in initial_empty,
                tr("Item origin or action unconfirmed"))
        if opened:
            x,y,_=self.samples.menu(self.frame,slot,kind)
            return Click(tr("{} / slot {}").format(kind, slot + 1),x,y)
        return Click(tr("menu for {} / slot {}").format(kind, slot + 1),*center(self.boxes[slot]),"right")

    def buy(self,col,part,reserve,original=None):
        require(not part.owned and part.available and part.price and part.price>0
                and self.gold>=reserve+part.price and "" in self.slots, tr("Purchase unavailable"))
        strip=self.cols[col]
        # Use the same checks as the live driver without creating an input device.
        source=strip if original is None else original
        reference=source[part.top+9:part.top+68,9:305].copy()
        detector=Preview(self.cfg,self.samples,self.ocr,frame=self.frame)
        detector.col=col
        detector.patch={key(part.name):{"button":reference,"price":part.price,
                                       "top":part.top if self.cfg.get("fast") else None}}
        xy=Live.component(detector,strip,part.name,part.price)
        return Click(f"{self.titles[col]} / {part.name}",*xy,
                     self.cfg["controls"]["buy_button"],part.price)

    def zero(self,col):
        rect=self.samples.recipe(self.cols[col],True,298)
        require("" in self.slots, tr("No room for the scroll"))
        return Click(tr("recipe ")+self.titles[col],*point(self.layout,col,*center(rect)),
                     self.cfg["controls"]["recipe_button"])

    def emit(self,click):
        print("NEXT "+json.dumps(asdict(click),ensure_ascii=False))
