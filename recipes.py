"""Price checks for a paid, single-column roll. No clicks or screen capture."""
from i18n import tr
import cv2
import numpy as np

from ocr import Stop, print_image
from vision import amount, price_value, spans, pixel_error, crop


def pending_cost(strip,offer,ocr,maximum):
    parts=[c for c in offer.cards if not c.owned]
    if not parts or any(not c.available or not c.price for c in parts):
        raise Stop(tr("Some components unavailable"))
    fee=offer.total-sum(p.price for p in parts)
    if not 0<=fee<=maximum:
        raise Stop(tr("Recipe exceeds the limit"))
    if fee==0:
        return 0
    # Check inactive recipe in addition to the item total and component prices.
    y=offer.cards[-1].bottom
    x0,x1={2:(179,217),3:(174,220),4:(165,226)}.get(len(str(fee)),(163,228))
    tile=crop(strip,(x0,y+33,x1-x0,30))
    values=ocr.batch("en-US",{i:print_image(tile,*v) for i,v in
                              enumerate(((3,24,56),(2.7,28,66)))})
    if any(v.replace(" ","")!=str(fee) for v in values.values()):
        raise Stop(tr("Recipe price differs from estimate {}: {}").format(fee, values))
    return fee


def active_quote(strip,ocr):
    b,g,r=strip[:,-9:-3].mean(1).T
    rim=(((r-b>8)|(g-r>=1.5))&((r+g+b)>67)).astype("uint8")
    rim[:227]=0
    rim=cv2.morphologyEx(rim,cv2.MORPH_CLOSE,np.ones((5,1),"uint8")).ravel()
    rows=[(a,z) for a,z in spans(rim) if z-a>=45]
    if len(rows)!=1 or not 66<=rows[0][1]-rows[0][0]<=74 or rows[0][0]<300:
        raise Stop(tr("Expected one active row below purchased components"))
    y,end=rows[0]
    if (strip[y:y+3,15:330,2].max(0)>150).mean()<.90:
        raise Stop(tr("Active gold border missing"))
    values=[amount(strip[177:211,80:331],17,"after"),
            amount(strip[y+20:y+51,170:277],15,"after")]
    text=ocr.batch('en-US',{i:p.tile for i,p in enumerate(values)})
    costs=[price_value(ocr,v,text[i]) for i,v in enumerate(values)]
    if not all(v.affordable for v in values) or costs[0]!=costs[1] or costs[0]<=0:
        raise Stop(tr("Total and active scroll price disagree"))
    return (78,y,188,end-y),costs[0]


def active_row(strip,fee,ocr):
    rect,actual=active_quote(strip,ocr)
    if actual!=fee:
        raise Stop(tr("Active recipe price changed"))
    return rect


def bag_slots(f,layout):
    return tuple(np.array_split(crop(f,layout["backpack"]),3,axis=1))


def bag_box(layout,idx):
    x,y,w,h=layout["backpack"]
    return x+round(idx*w/3),y,round(w/3),h


def bag_empty(im,reference):
    return pixel_error(im[4:-4,5:-5],reference[4:-4,5:-5])<6
