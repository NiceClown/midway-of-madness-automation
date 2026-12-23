"""Read-only English shop inspection. No inventory actions or click coordinates."""
from dataclasses import dataclass

import cv2
import numpy as np

from augment_scan import accepted, read_offer
from augments import effects_for
from engine import key
from i18n import tr, effect_name, effect_title
from launch_options import catalog
from ocr import Stop, print_image
from penalties import penalty_rows
from vision import crop, norm


@dataclass(frozen=True)
class Reading:
    title: str
    penalties: tuple | None
    matches: bool = False
    reason: str = ""


def _banners(frame):
    """Find the four evenly spaced gold glyphs of the vertical SHOP sign."""
    b,g,r=cv2.split(frame[:,:int(frame.shape[1]*.43)].astype("int16"))
    mask=((r>128)&(r-b>29)&(g>95)&(b>52)).astype("uint8")
    stats=cv2.connectedComponentsWithStats(mask)[2]
    boxes=[(x+w/2,y+h/2,w,h) for x,y,w,h,area in stats[1:]
           if 26<h<125 and .48<w/h<1.21 and .32<area/(w*h)<.86]
    for x,y,w,h in boxes:
        if w>.74*h:
            continue
        line=sorted((box for box in boxes if abs(x-box[0])<.14*h and
                     y-2<=box[1]<=y+4.2*h and abs(box[3]-h)<.15*h),key=lambda p:p[1])
        if len(line)==4 and all(1.1*h<b[1]-a[1]<1.5*h for a,b in zip(line,line[1:])):
            yield line


def _pitch(frame,x,y,scale):
    """Measure the repeated pushpin in this frame, including a possible fourth offer."""
    dx,dy=round(11*scale),round(12*scale)
    cx,cy=round(x),round(y)
    patch=crop(frame,(cx-dx,cy-dy,2*dx,2*dy))
    offsets=[]
    for i in range(1,4):
        left=round(x+403*i*scale)-dx-24
        area=frame[cy-dy-6:cy+dy+6,left:left+2*dx+48]
        if area.shape[1]<2*dx:
            break
        heat=cv2.matchTemplate(area,patch,cv2.TM_CCOEFF_NORMED)
        _,score,_,(u,v)=cv2.minMaxLoc(heat)
        if score<.6:
            break
        if score<.80 or abs(v-6)>2:
            raise Stop(tr("Unclear English column spacing."))
        offsets.append(left+u+dx-cx)
    if len(offsets)<2:
        raise Stop(tr("Unclear English column spacing."))
    pitch=offsets[-1]/len(offsets)
    if abs(pitch-403*scale)>10 or any(abs(pitch*i-d)>2 for i,d in enumerate(offsets,1)):
        raise Stop(tr("Unclear English column spacing."))
    # Rounding the two pin centres to pixels introduces up to a pixel of
    # error in their distance. Prefer a standard render height within that bound.
    for height in (720,864,900,1080,1200,1440,1600,2160):
        if abs(offsets[-1]-len(offsets)*403*height/1440)<=1:
            return len(offsets)+1,height/1440
    return len(offsets)+1,pitch/403


def _layout(frame,ocr):
    height,width=frame.shape[:2]
    signs=list(_banners(frame))
    if len(signs)==1:
        line=signs[0]
        x,y=line[2][:2]  # Centre of O. Other letters have different widths.
        s=(line[-1][1]-line[0][1])/234
        n,s=_pitch(frame,x+293*s,y-243*s,s)
        y0=np.mean([p[1]-(297+78*j)*s for j,p in enumerate(line)])
        sign=norm(crop(frame,(round(x-39*s),round(y0+258*s),round(78*s),round(308*s))),(78,308))
        letters=np.hstack([sign[78*k:78*k+74] for k in range(4)])
        proof={j:print_image(letters,*v) for j,v in enumerate(((.7,33,83),(.9,29,78)))}
        expected="shop"
        x0=x+120*s
    elif not signs and abs(width/height-4/3)<.006:
        # The left half of SHOP is clipped at 4:3. Require the English
        # reroll label as well as four pins. Never infer a missing column.
        s=height/1440
        n,s=_pitch(frame,width*.151,height*.145,s)
        if n!=4:
            raise Stop(tr("Unclear English column spacing."))
        label=crop(frame,(round(width*.4913),round(height*.809),round(width*.081),round(height*.030)))
        proof={j:print_image(label,*v) for j,v in enumerate(((3,40,87),(4,66,122)))}
        expected="rerollshop"
        x0,y0=width*.061,-1
    else:
        raise Stop(tr("English shop sign not confirmed."))
    result=ocr.batch("en-US",proof)
    if expected=="shop" and any(key(t)!=expected for t in result.values()):
        # Bright desktop captures can turn the edges of the wooden sign
        # into extra letters. Require two exact reads at stronger contrast.
        proof={j:print_image(letters,*v) for j,v in enumerate(((.75,55,109),(.85,60,110)))}
        result=ocr.batch("en-US",proof)
    if set(result)!=set(proof) or any(key(t)!=expected for t in result.values()):
        raise Stop(tr("English shop sign not confirmed."))
    return [(int(x0+403*j*s+.5),round(y0+153*s),round(347*s),round(974*s)) for j in range(n)]


def _titles(strips,ocr):
    known={key(title):title for title in catalog()[0]}
    variants=((2.4,115,188),(2.6,97,175),(3,75,148),(2.3,76,131),(3,102,169))
    tiles={(i,j):print_image(strip[1:43],*v) for i,strip in enumerate(strips)
           for j,v in enumerate(variants)}
    names=ocr.batch("en-US",tiles)
    result=[]
    for i in range(len(strips)):
        candidates=[key(names[i,j]) for j in range(len(variants)) if key(names[i,j]) in known]
        if len(candidates)<2 or len(set(candidates))!=1:
            raise Stop(tr("English item not confirmed in column {}.").format(i+1))
        result.append(known[candidates[0]])
    return result


def inspect(frame,ocr,hero,item,*,skip_negative=True,approval=None):
    if approval and approval.hero!=hero:
        raise Stop(tr("Augment pool belongs to a different hero"))
    rects=_layout(frame,ocr)
    strips=[norm(crop(frame,r),(347,974)) for r in rects]
    readings=[]
    for title,strip in zip(_titles(strips,ocr),strips):
        try:
            penalties=penalty_rows(strip,require_all=True)
        except Stop as exc:
            readings.append(Reading(title,None,reason=str(exc)))
            continue
        match=key(title)==key(item) and not (skip_negative and penalties)
        reason=""
        if match and approval and approval.ids:
            try:
                rows=read_offer(strip,hero,ocr)
                match=accepted(rows,approval)
                table=effects_for(hero)
                reason=" | ".join(f"{j}. {effect_name(table[code])} / {effect_title(table[code])}"
                                  if code in table else tr("{}. Cursed").format(j) for j,code in rows)
                reason=reason or tr("No augments")
            except Stop as exc:
                match=False
                reason=str(exc)
        readings.append(Reading(title,penalties,match,reason))
    return readings


def report(rows):
    for number,row in enumerate(rows,1):
        parts=[tr("Column {}").format(number),row.title]
        if row.penalties:
            parts.append(tr("Penalty on component {}").format(", ".join(map(str,row.penalties))))
        if row.reason:
            parts.append(row.reason)
        print(" | ".join(parts))
    matches=[str(i) for i,row in enumerate(rows,1) if row.matches]
    if matches:
        print(tr("FOUND")+tr(" • English screenshot • column {}").format(", ".join(matches)))
    else:
        print(tr("Dry run • no confirmed match."))


def menu_labels(panel,ocr):
    """Diagnose a tightly cropped three-row menu. No mouse input or slot inference."""
    if not 1.5<panel.shape[1]/panel.shape[0]<2.5:
        raise Stop(tr("Expected three full English menu rows."))
    rows=np.array_split(panel,3,axis=0)
    tiles={(i,j):print_image(row,height/len(row),low,high)
           for i,row in enumerate(rows)
           for j,(height,low,high) in enumerate(((95,87,154),(114,96,171)))}
    raw=ocr.batch("en-US",tiles)
    found=[]
    for i,choices in enumerate((("Show in Shop",),("Lock Combining","Unlock Combining"),("Sell",))):
        # A longer label such as Mark for Sell must never count as Sell.
        pair=[" ".join(raw[i,j].casefold().split()) for j in range(2)]
        found.append(next((v for v in choices if pair==[v.casefold()]*2),None))
    if not found[0]:
        raise Stop(tr("Expected three full English menu rows."))
    return tuple(found)
