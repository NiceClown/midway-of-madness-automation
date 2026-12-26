"""Visible pixels only. All offer coordinates stay local to a single column."""
from i18n import tr
from dataclasses import dataclass
from functools import lru_cache
import json
import re
import cv2
import numpy as np
from engine import Card, Offer, State, key
from ocr import ROOT, Stop, print_image


def load_image(path):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise Stop(tr("Cannot decode ") + str(path))
    return img


def crop(im, rect):
    x, y, w, h = rect
    if min(x, y) < 0 or min(w, h) < 1 or x+w > im.shape[1] or y+h > im.shape[0]:
        raise Stop(tr("Region outside frame"))
    return im[y:y+h, x:x+w]


def center(r):
    x, y, w, h = r
    return x + w//2, y + h//2


def norm(im, wh):
    """Read-only view at native size. Make an explicit copy before drawing."""
    if im.shape[1]==wh[0] and im.shape[0]==wh[1]:
        return im
    return cv2.resize(im, wh, interpolation=cv2.INTER_LINEAR)


def inventory_boxes(layout):
    x, y, w, h = layout["inventory"]
    return [(x+round(w*(i%3)/3), y+round(h*(i//3)/2), round(w/3), round(h/2))
            for i in range(6)]


def column(frame, layout, idx):
    return norm(crop(frame, layout["columns"][idx]), (347, 974))


def point(layout, idx, x, y):
    a, b, w, h = layout["columns"][idx]
    return a + round(w*x/347), b + round(h*y/974)


def spans(mask):
    edges = np.diff(np.r_[False, mask, False].astype(int))
    return list(zip(np.flatnonzero(edges == 1).tolist(), np.flatnonzero(edges == -1).tolist()))


def dimmed(strip,y):
    # "Есть у вас" replaces the gold cost on a dark owned card.
    label=strip[y+39:y+61,100:204].astype(np.float32)
    return (label.shape[0]==22 and (label[:,:,1]-label[:,:,2]>12).sum()>230
            and label[:,:,1].max()<105 and strip[y+7:y+36,100:235].max()>60)


def card_pixels(strip,y,end):
    block=strip[y:end]
    return cv2.convertScaleAbs(block,alpha=2.45) if dimmed(strip,y) else block


def card_bounds(strip):
    # Consistent metal or slate rim along the right edge. Buff cards have variable heights.
    b, g, r = strip[:, -9:-3].mean(1).T
    rim = (((r-b > 8) | (g-r >= 1.5)) & ((r+g+b) > 67)).astype("uint8")
    rim[:227] = 0
    rim = cv2.morphologyEx(rim, cv2.MORPH_CLOSE, np.ones((5, 1), "uint8")).ravel()
    blocks = []
    ranges=spans(rim)
    dark=(b+g+r)<43.5
    dark[:227]=False
    dark=cv2.morphologyEx(dark.astype('uint8'),cv2.MORPH_CLOSE,np.ones((5,1),'uint8')).ravel()
    for y,end in spans(dark):
        if end-y>=74 and dimmed(strip,y):
            ranges.append((y,end))
    # On brighter captures an owned card can be dark grey instead of black.
    # Require both the green ownership text and the check mark at the right.
    # Do not expand or duplicate a rim the normal pass already recognised.
    grey=(b+g+r)<67
    grey[:227]=False
    for y,end in spans(grey):
        if end-y<74 or any(y<z and a<end for a,z in ranges) or not dimmed(strip,y):
            continue
        blue,green,red=cv2.split(strip[y+19:y+61,295:341].astype("int16"))
        if (green-np.maximum(blue,red)>9).sum()>=60:
            ranges.append((y,end))
    for y, end in sorted(ranges):
        if end-y < 45:
            continue
        # A recipe row has a centred scroll/coin, no component name on the left.
        if end-y < 75 and not (strip[y+10:y+36,100:146].min(2)>150).sum() > 32:
            continue
        if not (74 <= end-y <= 87 or 155 <= end-y <= 365):
            raise Stop(tr("Unknown card height {}–{}").format(y, end))
        if (not blocks and abs(y-229)>6) or (blocks and not 9 <= y-blocks[-1][1] <= 23):
            raise Stop(tr("Missing or overlapping components"))
        blocks.append((y, end))
    if not blocks:
        raise Stop(tr("No visible components"))
    # The next contiguous component would start within 23 px of this rim.
    # Do not confuse a cursor at the bottom of an empty column with its icon.
    tail = strip[blocks[-1][1]+6:blocks[-1][1]+103, 12:90]
    bright=tail.max(2)>127 if tail.size else None
    # A centred active scroll has two horizontal gold borders, each two
    # pixels high. Ignore only these full-width lines, never an icon.
    if tail.size and bright.all(1).sum()<=4:
        bright[bright.all(1)]=False
    if tail.size and bright.sum()>140:
        raise Stop(tr("Unrecognized card below last component"))
    return blocks


@dataclass(frozen=True)
class Amount:
    tile: np.ndarray
    digits: int
    affordable: bool
    exact: str | None = None


@lru_cache(maxsize=1)
def digit_table():
    """Only unambiguous, bit-exact masks are eligible for the shortcut."""
    table={}
    path=ROOT/"calibration/digits.json"
    if not path.is_file():
        return table
    for size,alphabet in json.loads(path.read_text(encoding="utf8")).items():
        if set(alphabet)!=set("0123456789"):
            continue
        for digit,patterns in alphabet.items():
            for pattern in patterns:
                dims,bits=pattern.split("-")
                h,w=map(int,dims.split("x"))
                index=(int(size),h,w,bytes.fromhex(bits))
                if table.setdefault(index,digit)!=digit:
                    table[index]=None
    return table


def exact_digits(mask,height,count):
    """Do not guess near matches. One unknown glyph sends the whole value to OCR."""
    ranges=spans(mask.any(0))
    if len(ranges)!=count:
        return None
    digits=[]
    table=digit_table()
    for left,right in ranges:
        m=mask[:,left:right]
        ys=np.flatnonzero(m.any(1))
        if ys[0]==0 or ys[-1]>=len(mask)-1:
            return None
        glyph=m[ys[0]:ys[-1]+1]
        digit=table.get((height,*glyph.shape,np.packbits(glyph).tobytes()))
        if digit is None:
            return None
        digits.append(digit)
    return "".join(digits)


def read_numbers(ocr,pieces):
    """The original coin, clipping and affordability checks precede both readers."""
    raw={k:v.exact for k,v in pieces.items() if v.exact is not None}
    unknown={k:v.tile for k,v in pieces.items() if v.exact is None}
    if unknown:
        raw.update(ocr.batch("en-US",unknown))
    return raw


def amount(area, height, coins):
    """Mask out grey strike-through prices, the discount arrow and the coin sprite."""
    if area.dtype!=np.uint8 or area.ndim!=3 or area.shape[2]!=3 or area.nbytes>32768:
        return _amount(area,height,coins)
    return _amount_cached(area.shape,np.ascontiguousarray(area).tobytes(),height,coins)


@lru_cache(maxsize=192)
def _amount_cached(shape,data,height,coins):
    # Failed segmentation is never cached. Keep both the value and its OCR
    # fallback bitmap immutable for later independent comparisons.
    result=_amount(np.frombuffer(data,dtype=np.uint8).reshape(shape),height,coins)
    tile=result.tile
    readonly=np.frombuffer(tile.tobytes(),dtype=tile.dtype).reshape(tile.shape)
    return Amount(readonly,result.digits,result.affordable,result.exact)


def _amount(area,height,coins):
    b, g, r = cv2.split(area.astype(np.float32))
    gold = r-g>9
    if height==15:
        # The top of a thin "4" can lose its red tint in a JPEG.
        gold |= (g>145) & (r>174) & (r-g>=-13)
    color = ((r>135) & (r-b>55) & gold).astype("uint8")
    # A thin horizontal stroke can split a glyph (notably 5) after JPEG.
    # Only bridge vertical gaps. Neighbouring digits must stay disjoint.
    joined = cv2.morphologyEx(color, cv2.MORPH_CLOSE, np.ones((3,1),"uint8"))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    ids = []
    icons = []
    for i, (x, y, w, h, n) in enumerate(stats[1:], 1):
        if w > height*1.32 and n > 50:
            icons.append(x)
        elif height*.78 <= h <= height*1.24 and .22*height <= w < height*.95:
            ids.append(i)
        elif n >= height*1.8 and h > height*.74:
            raise Stop(tr("Unexpected or merged digits"))
    if not 1 <= len(ids) <= 6:
        raise Stop(tr("Amount unreadable"))
    selected=np.zeros(len(stats),dtype=bool)
    selected[ids]=True
    mask = selected[labels] & color.astype(bool)
    xs = np.where(mask)[1]
    if len(icons)!=1 or (coins=="after" and icons[0] <= xs.max()) or (coins=="before" and icons[0]>=xs.min()):
        raise Stop(tr("Unclear coin location"))
    # Avoid accepting a truncated price next to a lost digit.
    if xs.min() < 2 or xs.max() >= area.shape[1]-2 or np.ptp(xs) > height*(len(ids)*1.08+.45):
        raise Stop(tr("Price clipped or ambiguous"))
    tile = (255-mask.astype("uint8")*255)[:, xs.min()-2:xs.max()+3]
    return Amount(norm(tile, (tile.shape[1]*3, tile.shape[0]*3)), len(ids),
                  np.median(g[mask])>122,exact_digits(mask,height,len(ids)))


def parse_amount(raw, n):
    raw = raw.replace(" ", "")
    if not re.fullmatch(r"[0-9]+", raw) or len(raw) != n or str(int(raw)) != raw:
        raise Stop(tr("OCR price and digit count disagree: ") + raw)
    return int(raw)


def price_value(ocr,value,raw=None):
    if value.exact is not None:
        result=parse_amount(value.exact,value.digits)
        if raw is not None and parse_amount(raw,value.digits)!=result:
            raise Stop(tr("Column price unconfirmed"))
        return result
    if raw is None:
        raw=ocr.batch("en-US",{"price":value.tile})["price"]
    try:
        return parse_amount(raw,value.digits)
    except Stop:
        # Atlas neighbours sometimes turn zeroes into letters. Require two
        # matching, strictly numeric reads on differently scaled copies.
        # A large thousands gap can turn 9 000 into separate words or
        # reverse their order. Keep every detected digit, remove extra space.
        ranges=spans((value.tile<128).any(0))
        if value.digits>=4 and len(ranges)==value.digits:
            packed=np.hstack([value.tile[:,a:z+5] for a,z in ranges])
            tiles={k:cv2.copyMakeBorder(cv2.resize(packed,None,fx=k,fy=k),20,20,20,20,
                     cv2.BORDER_CONSTANT,value=255) for k in (.8,1.2)}
            try:
                results=[parse_amount(t,value.digits) for t in ocr.batch("en-US",tiles).values()]
                if len(results)==2 and results[0]==results[1]:
                    return results[0]
            except Stop:
                pass
        counts={}
        for k in (.8,1.15,1.4,1.65,1.9):
            tile=cv2.resize(value.tile,None,fx=k,fy=k)
            try:
                text=ocr.batch("en-US",{"isolated":tile})["isolated"]
                result=parse_amount(text,value.digits)
                counts[result]=counts.get(result,0)+1
                if counts[result]>=2 and len(counts)==1:
                    return result
            except Stop:
                pass
        raise


def read_gold(frame, layout, ocr):
    # The shop centres the balance and refresh label as one unit. With a shorter
    # label the balance shifts to the right. The independent HUD reading must agree.
    data={"wallet":amount(norm(crop(frame,layout["wallet"]),(181,42)),25,"before")}
    x,y,w,h=layout["money"]
    money=norm(crop(frame,(x,y,w+round(w*53/177),h)),(230,42))
    data["money"]=amount(money,25,"before")
    raw = read_numbers(ocr,data)
    inside, hud = (price_value(ocr,p,raw[k]) for k,p in data.items())
    if inside != hud:
        if any(v.exact is not None for v in data.values()):
            raise Stop(tr("Shop gold and HUD gold disagree"))
        # Retry only OCR, never a click. Both independent labels must agree
        # on every additional scale and confirm one of the original reads.
        confirmed=set()
        for p in data.values():
            variants={k:cv2.resize(p.tile,None,fx=k,fy=k) for k in (.8,1.15,1.4)}
            confirmed.update(parse_amount(v,p.digits) for v in ocr.batch("en-US",variants).values())
        if len(confirmed)!=1 or not confirmed.issubset({inside,hud}):
            raise Stop(tr("Shop gold and HUD gold disagree"))
        inside=confirmed.pop()
    return inside


def confirm_title(strip,ocr,first,second):
    """Retry a disputed title only within its own plate and exact catalog."""
    from launch_options import catalog
    known={key(name) for name in catalog()[0]}
    variants=((2.6,97,175),(3,75,148),(2.3,76,131))
    more=ocr.batch("en-US",{i:print_image(strip[1:43],*v) for i,v in enumerate(variants)})
    votes=[s for s in (first,second,*more.values()) if key(s) in known]
    if len(votes)<2 or len(set(map(key,votes)))!=1:
        raise Stop(tr("Check the header {} / {}").format(first,second))
    return votes[0]


def names_only(frame, layout, ocr, *, manual_hero=None):
    en = {} if manual_hero else {"hero": print_image(norm(crop(frame,layout["hero"]), (163,28)),2.6,61,120)}
    for i in range(len(layout['columns'])):
        en[i] = print_image(column(frame,layout,i)[1:43])
    raw = ocr.batch("en-US",en)
    return manual_hero or raw["hero"], tuple(raw[i] for i in range(len(layout['columns'])))


def scan(frame, layout, ocr, slots, eligible=(), *, effects=True, manual_hero=None, focus=None):
    if [frame.shape[1],frame.shape[0]] != layout["size"]:
        raise Stop(tr("Window size changed. Recalibrate the shop"))
    en = {} if manual_hero else {"hero":print_image(norm(crop(frame,layout["hero"]), (163,28)),2.6,61,120)}
    if focus is not None and (effects or focus not in range(len(layout["columns"]))):
        raise Stop(tr("Choose a visible column."))
    ru, numbers, rows = {}, {}, []
    for i in range(len(layout['columns'])):
        strip = column(frame,layout,i)
        en[i] = print_image(strip[1:43])
        if focus is not None and focus!=i:
            # Keep every heading for change detection. Only the active offer
            # may supply a price, ownership flag or component coordinate.
            rows.append(None)
            continue
        header=strip[177:211,80:331].copy()
        # The third upgrade thumbnail can overlap the top right corner,
        # beyond the centred price and coin. Never read its pixels as digits.
        header[:14,185:]=0
        try:
            numbers[i] = amount(header,17,"after")
        except Stop:
            # In "1 442" the antialiased tips of the fours can touch.
            # Both masks must independently resolve the same price.
            values=[]
            for threshold in (150,172):
                clean=header.copy()
                clean[clean[:,:,2]<threshold]=0
                number=amount(clean,17,"after")
                values.append(price_value(ocr,number))
            if values[0]!=values[1]:
                raise Stop(tr("Column price unconfirmed"))
            numbers[i]=number
        bounds = card_bounds(strip)
        rows.append(bounds)
        for j,(y,end) in enumerate(bounds):
            block=card_pixels(strip,y,end)
            en[i,j] = print_image(block[11:37,99:340])
            try:
                numbers[i,j] = amount(strip[y+37:y+65,98:320],15,"after")
            except Stop:
                # A missing/unreadable price is never spendable.
                numbers[i,j] = None
            if effects and end-y > 100:
                en[i,j,"ability"] = print_image(block[81:109,14:251])
                ru[i,j] = print_image(block[109:-40,14:259],2.6,96,181)
    raw = ocr.batch("en-US",en)
    effects = ocr.batch("ru",ru)
    prices = read_numbers(ocr,{k:v for k,v in numbers.items() if v is not None})
    offers = []
    for i, bounds in enumerate(rows):
        if bounds is None:
            offers.append(Offer(raw[i],()))
            continue
        cards = []
        for j, (y,end) in enumerate(bounds):
            value = numbers[i,j]
            price = None
            if value is not None:
                try:
                    price = price_value(ocr,value,prices[i,j])
                except Stop:
                    pass
            label = raw[i,j]
            ability = raw.get((i,j,"ability"),"")
            effect = effects.get((i,j),"")
            if not key(label) or (effects and end-y>100 and (not key(ability) or len(key(effect))<4)):
                raise Stop(tr("Unreadable card {}.{}").format(i + 1, j + 1))
            cards.append(Card(label,price,price is not None and value.affordable,ability,effect,y,end))
        offers.append(Offer(raw[i],tuple(cards),price_value(ocr,numbers[i],prices[i])))
    return State(manual_hero or raw["hero"],read_gold(frame,layout,ocr),slots,tuple(offers),eligible)


def pixel_error(a,b):
    return float(np.mean(cv2.absdiff(a,b)))


def unique_hit(area, patch, threshold=.945, max_error=12.0):
    """Only one high-quality hit is permitted. Reject repeated and near-tied locations."""
    h,w = patch.shape[:2]
    if h>area.shape[0] or w>area.shape[1] or np.std(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY))<9:
        raise Stop(tr("Invalid sample"))
    heat = cv2.matchTemplate(area,patch,cv2.TM_CCOEFF_NORMED)
    _, value, _, (x,y) = cv2.minMaxLoc(heat)
    if value < threshold or pixel_error(area[y:y+h,x:x+w],patch)>max_error:
        raise Stop(tr("Unconfirmed sample ({:.2f})").format(value))
    heat[max(0,y-h//2):y+h//2+1,max(0,x-w//2):x+w//2+1] = -1
    if heat.max() >= threshold-.035:
        raise Stop(tr("Two similar matches"))
    return x,y,w,h


def verify_zero(row, price_box, active):
    """Independent digit topology check in a taught price area, excluding the coin."""
    region = crop(row,price_box)
    b,g,r = cv2.split(region.astype(np.float32))
    if active:
        mask = (r>145) & (g>115) & (r-b>40)
    else:
        gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray,0,1,cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    mask = mask.astype("uint8")*255
    _,labels,stats,_ = cv2.connectedComponentsWithStats(mask)
    parts = [i for i,p in enumerate(stats[1:],1) if p[4]>=5]
    if len(parts)!=1:
        raise Stop(tr("Expected single-digit recipe price"))
    x,y,w,h,_ = stats[parts[0]]
    glyph=(labels[y:y+h,x:x+w]==parts[0]).astype("uint8")
    if h<8 or x<1 or x+w>=mask.shape[1] or not .4 < w/h < 1:
        raise Stop(tr("Recipe price clipped"))
    contours, hierarchy=cv2.findContours(glyph,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    holes = [c for c,k in zip(contours, hierarchy[0]) if k[3]>=0]
    if len(holes)!=1:
        raise Stop(tr("Zero recipe price unconfirmed"))
    hx,hy,hw,hh=cv2.boundingRect(holes[0])
    if hh<h*.48 or abs(hy+hh/2-h/2)>h*.14 or abs(hx+hw/2-w/2)>w*.18:
        raise Stop(tr("Recipe may cost gold"))
