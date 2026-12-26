"""Manual calibration and strict, local template matching."""
from __future__ import annotations
from i18n import tr
import base64
import json
from pathlib import Path
from functools import lru_cache
import cv2
import numpy as np
from engine import key
from ocr import ROOT, Stop
from vision import center, column, crop, inventory_boxes, pixel_error, unique_hit, verify_zero

LOCAL = ROOT / "local"
PROFILE = LOCAL / "samples.json"


def encode(img):
    ok, data = cv2.imencode(".png", img)
    if not ok:
        raise Stop(tr("Could not save sample"))
    return base64.b64encode(data).decode("ascii")


@lru_cache(maxsize=48)
def decode(text):
    im = cv2.imdecode(np.frombuffer(base64.b64decode(text), dtype=np.uint8),cv2.IMREAD_COLOR)
    if im is None:
        raise Stop(tr("Corrupt sample"))
    im.flags.writeable=False
    return im


def settings_save(cfg):
    write_json(ROOT/"settings.json",{k:v for k,v in cfg.items() if k!="choices"})


def write_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)


def check_layout(layout):
    w,h = layout["size"]
    if len(layout["columns"]) not in (3,4) or min(w,h)<680:
        raise Stop(tr("Three or four columns required"))
    rects = layout["columns"] + [layout[k] for k in ("shop","close","hero","money","wallet","inventory","backpack")]
    for x,y,a,b in rects:
        if x<0 or y<0 or x+a>w or y+b>h or min(a,b)<10:
            raise Stop(tr("Check the layout rectangles"))
    for x,y,a,b in layout["columns"]:
        if not .31<a/b<.41 or a<176:
            raise Stop(tr("Select each column from the top edge of its header to its base"))
    if any(left[0]+left[2]>=right[0] for left,right in zip(layout["columns"],layout["columns"][1:])):
        raise Stop(tr("Columns must run left to right without overlap"))
    x,y = layout["park"]
    if not 0<=x<w or not 0<=y<h:
        raise Stop(tr("Cursor parking point outside screen"))


def matches_anchor(frame, rect, template):
    patch=crop(frame,rect)
    return (patch.shape==template.shape and pixel_error(patch,template)<=11 and
            cv2.matchTemplate(patch,template,cv2.TM_CCOEFF_NORMED)[0,0]>=.92)


def icon_matches(a,b):
    """Ignore the HUD border and status badges, compare the actual illustrated centres."""
    if any(im.dtype!=np.uint8 or im.ndim!=3 or im.shape[2]!=3 or im.nbytes>24576 for im in (a,b)):
        return _icon_matches(a,b)
    return _icon_pair(a.shape,np.ascontiguousarray(a).tobytes(),b.shape,np.ascontiguousarray(b).tobytes())


@lru_cache(maxsize=256)
def _icon_pair(a_shape,a_pixels,b_shape,b_pixels):
    return _icon_matches(np.frombuffer(a_pixels,np.uint8).reshape(a_shape),
                         np.frombuffer(b_pixels,np.uint8).reshape(b_shape))


def _icon_matches(a,b):
    a,b=(cv2.resize(img,(84,62)) for img in (a,b))
    # Keep the white lock in the upper right out of the identity check.
    regions=(np.s_[9:54,10:51],np.s_[32:53,12:72])
    scores=[]
    for r in regions:
        x,y=a[r],b[r]
        if min(x.std(),y.std())<10:
            return False
        scores.append(cv2.minMaxLoc(cv2.matchTemplate(cv2.copyMakeBorder(
            x,3,3,3,3,cv2.BORDER_REPLICATE),y,cv2.TM_CCOEFF_NORMED))[1])
    return min(scores)>=.65 and sum(scores)>=1.55


def shop_icon(strip,card):
    tile=strip[card.top+9:card.top+70,10:94]
    # Long item labels can shrink the icon. Locate its black right border.
    edges=tile[3:-4].mean((0,2))
    for col in range(69,83):
        if edges[col]<14 and edges[col+1]>26:
            return tile[:,:col+1]
    return tile


def blank_footer(strip,after):
    area=strip[after+14:after+94,38:309].astype(np.float32)
    # Three tall effect cards may leave only 49 px of wood. The price
    # row's emblem and coin would both intersect the first 44 px.
    if area.shape[0]<44:
        return False
    b,g,r=area.mean(axis=(0,1))
    return bool(13<g<31 and b-g>4 and 17<r<40 and area.std()<10 and np.max(area)<95)


def narrow_footer(strip,cards):
    # With two curses and three long cards, only a few pixels of wood
    # remain. This check never substitutes for the active row's two zeroes.
    if len(cards)!=3 or not 930<=cards[-1].bottom<=951 or len(strip)!=974:
        return False
    y=cards[-1].bottom+14
    area=strip[y:,38:309]
    b,g,r=area.mean(axis=(0,1))
    return bool(len(area)>=9 and 13<g<31 and b-g>4 and 17<r<40 and area.std()<10 and np.max(area)<80)


class Samples:
    def __init__(self, layout, path=PROFILE, reset=False):
        check_layout(layout)
        self.path = Path(path)
        self.layout = layout
        self.data = {"layout":layout,"anchors":{},"slots":{},"menus":{},"recipes":{}}
        if not reset and self.path == PROFILE and not self.path.exists():
            defaults=ROOT/"tests"/"base.json"
            if defaults.exists():
                original=json.loads(defaults.read_text(encoding="utf8"))
                if original["layout"]==layout:
                    self.data=original
        if not reset and self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if self.data["layout"] != layout:
                raise Stop(tr("Geometry changed. Recalibrate the shop"))
        self._cache()

    def _cache(self):
        self._verified={}
        self.icons={k:decode(v) for k,v in self.data["slots"].items()}
        self.anchors={k:decode(v) for k,v in self.data["anchors"].items()}

    def save(self):
        self.path.parent.mkdir(exist_ok=True)
        write_json(self.path,self.data)
        self._cache()

    def base(self, frame, empty_slot):
        self.data["anchors"]={k:encode(crop(frame,self.layout[k])) for k in ("shop","close")}
        self.teach_slot(frame, empty_slot, "")
        self._cache()

    def teach_slot(self, frame, pos, label):
        icon=crop(frame,inventory_boxes(self.layout)[pos])
        self.data["slots"][label]=encode(icon)
        self._cache()

    def guard(self, frame):
        if [frame.shape[1],frame.shape[0]]!=self.layout["size"] or set(self.anchors)!={"shop","close"}:
            raise Stop(tr("No shop calibration for this resolution"))
        if hasattr(self,"hud_edge") and not matches_anchor(frame,*self.hud_edge):
            raise Stop(tr("Inventory position unconfirmed."))
        for role,image in self.anchors.items():
            patch=crop(frame,self.layout[role])
            last=self._verified.get(role)
            if last is not None and last[0] is image and np.array_equal(patch,last[1]):
                continue
            if not matches_anchor(frame,self.layout[role],image):
                raise Stop(tr("Shop closed or obscured: ")+role)
            self._verified[role]=(image,patch.copy())

    def identify(self, icon):
        if "" not in self.icons:
            return "?"
        inner = np.s_[5:-5,5:-5]
        diff = cv2.absdiff(icon[inner], self.icons[""][inner])
        mean=diff.mean()
        if mean<10 and (diff.max()<32 or np.percentile(diff,98)<32):
            return ""
        # Never target an unknown occupied slot. Record it for conservation checks.
        if mean<13:
            return "?"
        for label,sample in self.icons.items():
            if label and icon_matches(icon,sample):
                return label
        return "kept"

    def slots(self,frame):
        labels=[]
        for i,r in enumerate(inventory_boxes(self.layout)):
            label=self.identify(crop(frame,r))
            labels.append(f"kept:{i}" if label=="kept" else label)
        return tuple(labels)

    def teach_lock(self,frame,pos,rect):
        patch=crop(crop(frame,inventory_boxes(self.layout)[pos]),rect)
        if min(patch.shape[:2])<7:
            raise Stop(tr("Select the complete lock icon"))
        unique_hit(patch,patch)
        self.data["lock"]={"image":encode(patch),"rect":rect}

    def is_locked(self,icon):
        sample=self.data["lock"]
        template=decode(sample["image"])
        x,y,w,h=sample["rect"]
        area=icon[max(0,y-4):y+h+4,max(0,x-4):x+w+4]
        try:
            unique_hit(area,template,.93,14)
            return True
        except Stop:
            # Match only the white padlock, independent of the item artwork behind it.
            if area.shape[0]<h or area.shape[1]<w:
                return False
            for luminosity in (182,216,231):
                mask=lambda im: (im.min(axis=2)>luminosity).astype("uint8")
                ref=mask(template)
                if .18<ref.mean()<.72:
                    score=cv2.matchTemplate(mask(area),ref,cv2.TM_CCOEFF_NORMED)
                    if score.max()>=.945:
                        return True
            return False

    def teach_menu(self, frame, pos, action, rect):
        x,y,w,h=rect
        sx,sy=center(inventory_boxes(self.layout)[pos])
        image=crop(frame,rect)
        if min(w,h)<11 or w<42 or abs(sx-x)>450 or abs(sy-y)>550:
            raise Stop(tr("Select one menu label next to the slot"))
        unique_hit(image,image)
        self.data["menus"][action]={"offset":[x-sx,y-sy],"image":encode(image)}

    def menu(self, frame, pos, action):
        m=self.data["menus"][action]
        patch=decode(m["image"])
        h,w=patch.shape[:2]
        x,y=center(inventory_boxes(self.layout)[pos])
        dx,dy=m["offset"]
        # Low slots can move the whole popup upwards to keep it on screen.
        x0,y0=max(0,x+dx-32),max(0,y+dy-(96 if pos>=3 else 32))
        area=frame[y0:y+dy+h+32,x0:x+dx+w+32]
        hit=unique_hit(area,patch,.958,10)
        a,b=center(hit)
        return x0+a,y0+b, (x0+hit[0],y0+hit[1],w,h)

    def teach_recipe(self, strip, active, rect, price_box):
        patch=crop(strip,rect)
        if rect[1]<294 or rect[2]<105 or not 32 <= rect[3] <= 90:
            raise Stop(tr("Select the recipe row under the components, including scroll, price and coins"))
        verify_zero(patch,price_box,active)
        unique_hit(strip,patch)
        values=self.data["recipes"]
        values["active" if active else "pending"]={
            "image":encode(patch),"price":price_box,"x":rect[0]}

    def faded_zero(self,strip,after):
        """Tall cards can leave a visible zero and coin with a faded lower edge."""
        record=self.data["recipes"]["active"]
        patch=decode(record["image"])
        if patch.shape[:2]!=(64,188) or record["x"]!=78 or list(record["price"])!=[104,15,25,34]:
            raise Stop(tr("Unknown active scroll layout"))
        verify_zero(strip,(184,179,22,30),True)
        rim=(strip[:,15:330,2]>150).mean(axis=1)>.94
        rows=[y for y in range(max(after,len(strip)-63),len(strip)-50)
              if not rim[y-1] and rim[y] and rim[y+1]]
        if len(rows)!=1:
            raise Stop(tr("Bottom scroll border unconfirmed"))
        top=rows[0]+3
        tile=strip[top:top+48,78:266]
        verify_zero(cv2.convertScaleAbs(tile,alpha=1.8),(104,15,25,32),True)
        for a,b in ((106,127),(130,177)):
            ref=patch[19:42,a:b]
            observed=tile[19:42,a:b]
            if not cv2.matchTemplate(observed,ref,cv2.TM_CCOEFF_NORMED)[0,0]>.90:
                raise Stop(tr("Bottom scroll price or coin mismatch"))
        # Centre of the visible zero is the centre of the regular button.
        return 78,top,188,64

    def recipe(self, strip, active, after):
        role="active" if active else "pending"
        record=self.data["recipes"].get(role)
        if not record:
            raise Stop(tr("Missing recipe sample {}").format(role))
        patch=decode(record["image"])
        # Never search in another column or in the general refresh button.
        try:
            x,y,w,h=unique_hit(strip[after:],patch,.957,10)
        except Stop:
            # The scroll has a different emblem for each item. Match the entire
            # price and coin area and independently require zero in the header.
            start=record["price"][0]-4
            if not active or start<50 or patch.shape[1]-start<55:
                raise
            verify_zero(strip,(184,179,22,30),True)
            x,y,_,h=unique_hit(strip[after:],patch[:,start:],.96,8)
            x-=start
            w=patch.shape[1]
            row=crop(strip,(x,after+y,w,h))
            if pixel_error(row[:,:start],patch[:,:start])>27:
                raise Stop(tr("Scroll area unconfirmed"))
        y+=after
        if abs(x-record["x"])>7 or (not active and y-after>64):
            raise Stop(tr("Recipe outside expected area"))
        actual=crop(strip,(x,y,w,h))
        verify_zero(actual,record["price"],active)
        digit,reference=crop(actual,record["price"]),crop(patch,record["price"])
        error=pixel_error(digit,reference)
        if error>6 and active:
            verify_zero(strip,(184,179,22,30),True)
            if error<=8 and cv2.matchTemplate(digit,reference,cv2.TM_CCOEFF_NORMED)[0,0]>.965:
                return x,y,w,h
        if error>6:
            raise Stop(tr("Recipe price changed"))
        return x,y,w,h

    def missing(self):
        result=[tr("slot ")+(n or "empty") for n in ("","recipe") if n not in self.icons]
        result+=[tr("menu ")+n for n in ("lock","sell") if n not in self.data["menus"]]
        if "active" not in self.data["recipes"]:
            result.append(tr("active recipe"))
        if "lock" not in self.data:
            result.append(tr("lock icon"))
        if not self.anchors:
            result.append(tr("base shop frame"))
        return result

    def stash_match(self,frame,strip,card):
        from engine import key
        from vision import dimmed
        known=self.icons.get(key(card.name))
        if known is None or card.available or card.price is not None or not dimmed(strip,card.top):
            return None
        ref=shop_icon(strip,card)
        matches=[]
        for rect in self.data.get("native",{}).get("stash_slots",()):
            icon=crop(frame,rect)
            if icon_matches(icon,known) and icon_matches(icon,ref):
                matches.append(rect)
        return matches[0] if len(matches)==1 else None

    def prepare(self, frame, state, allow_blank):
        from dataclasses import replace
        valid, offers = [], []
        inv = [crop(frame,r) for r in inventory_boxes(self.layout)]
        for i,o in enumerate(state.offers):
            strip=column(frame,self.layout,i)
            cards=[]
            skip=False
            for c in o.cards:
                # Only an icon actually present in the HUD can prove prior ownership.
                matches=[j for j,s in enumerate(state.slots) if s and
                         icon_matches(shop_icon(strip,c),inv[j])]
                if matches and (len(matches)!=1 or c.available):
                    skip=True
                cards.append(replace(c,owned=bool(matches) or self.stash_match(frame,strip,c) is not None))
            offers.append(replace(o,cards=tuple(cards)))
            if skip or not cards:
                continue
            after=cards[-1].bottom
            costs=[c.price for c in cards if not c.owned]
            if not costs or any(not p for p in costs):
                continue
            clipped=False
            if len(cards)==3 and after>951 and all(c.available and c.price for c in cards):
                x,y,w,h=self.layout["columns"][i]
                bar=frame[y+round(h*.28):y+round(h*.75),x+round(w*360/347):x+round(w*360/347)+3].astype(np.float32)
                clipped=bool(bar.size and ((np.abs(bar[:,:,0]-bar[:,:,1])<3) &
                             (bar[:,:,1]>76) & (bar[:,:,1]-bar[:,:,2]>9)).mean()>.9)
            if allow_blank and (blank_footer(strip,after) or narrow_footer(strip,cards) or clipped) and sum(costs)==o.total:
                valid.append(i)
                continue
            try:
                self.recipe(strip,False,after)
                valid.append(i)
            except Stop:
                pass
        return replace(state,offers=tuple(offers),eligible=tuple(valid))
