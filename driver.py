"""Translate one authorized action into checked UI interactions."""
from i18n import tr
from difflib import SequenceMatcher
import time
import cv2
import numpy as np

from engine import Offer, State, key, words
from ocr import Stop, print_image
from samples import icon_matches, shop_icon
from vision import (amount, confirm_title, card_bounds, card_pixels, center, column, crop, inventory_boxes, names_only, parse_amount,
                    pixel_error, point, read_gold, scan, unique_hit)


def steady(a,b):
    if a.shape!=b.shape or not a.size:
        return False
    diff=cv2.absdiff(a,b)
    if not diff.max():
        return True
    if diff.mean()>3.5:
        return False
    # Avoid diluting a changed price or a small padlock across a large frame.
    return cv2.boxFilter(cv2.max(cv2.max(diff[:,:,0],diff[:,:,1]),diff[:,:,2]),cv2.CV_32F,(12,12)).max()<29


def component_hit(strip,patch,top=None):
    """Search the framed rows first. Owned components can shrink by 2 px."""
    if top is not None and top+9>=225 and cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY).std()>=9:
        h,w=patch.shape[:2]
        try:
            rows=card_bounds(strip)
        except Stop:
            # A dimming Owned rim can be half-drawn. Fall back to the
            # full unique button search and the independent price check.
            rows=()
        candidates=[a for a,_ in rows if abs(a-top)<=8]
        if len(candidates)==1:
            selected=candidates[0]
            y=selected+9
            tile=strip[y:y+h,9:9+w]
            # Exact artwork or the original registration and error thresholds.
            aligned=(tile.shape==patch.shape and (np.array_equal(tile,patch) or
                     (pixel_error(tile,patch)<=14 and
                      cv2.matchTemplate(tile,patch,cv2.TM_CCOEFF_NORMED)[0,0]>=.93)))
            if aligned:
                for other,_ in rows:
                    if other==selected:
                        continue
                    area=strip[other+6:other+h+12,4:14+w]
                    if area.shape[0]<h or cv2.matchTemplate(area,patch,cv2.TM_CCOEFF_NORMED).max()>=.895:
                        raise Stop(tr("Two similar matches"))
                return 9,y
    x,y,_,_=unique_hit(strip[225:],patch,.93,14)
    return x,y+225


def validate_images(a,b,layout,active=None):
    for i,rect in enumerate(layout["columns"]):
        if active is not None and i!=active:
            if not steady(column(a,layout,i)[:44],column(b,layout,i)[:44]):
                raise Stop(tr("Header changed: {}").format(i + 1))
            continue
        if steady(crop(a,rect),crop(b,rect)):
            continue
        # The gear on each augment rotates. Ignore just that decoration.
        x,y=column(a,layout,i).copy(),column(b,layout,i)
        # Animated relic glows and drifting sparks surround the large icon.
        # Keep the title, icon, upgrade pictures, total and every row checked.
        x[48:176,:120]=y[48:176,:120]
        x[48:176,227:246]=y[48:176,227:246]
        x[48:176,301:]=y[48:176,301:]
        x[176:225,:80]=y[176:225,:80]
        x[176:225,301:]=y[176:225,301:]
        bounds=card_bounds(x)
        # Only wood below all component and recipe rows. Cursor glow can
        # reach it from the parking point just outside the shop.
        tail=bounds[-1][1]+112
        if tail<len(x) and bounds==card_bounds(y):
            x[tail:]=y[tail:]
        x[48:91,:150]=y[48:91,:150]
        x[48:91,198:246]=y[48:91,198:246]
        x[170:176,120:227]=y[170:176,120:227]
        for top,bottom in bounds:
            if bottom-top>100:
                x[top+77:top+152,252:336]=y[top+77:top+152,252:336]
        if not steady(x,y):
            raise Stop(tr("Changed column {}").format(i + 1))
    for rect in [layout[n] for n in ("money","wallet","hero","inventory","backpack")]:
        if not steady(crop(a,rect),crop(b,rect)):
            raise Stop(tr("Interface, price or inventory changed during verification"))


def second_read(frame,layout,ocr,state, target, any_effect=False,labels=None,*,manual_hero=None):
    """Read names and card-local stat labels with a second crop/contrast profile."""
    alt={}
    ru={}
    expected={}
    for i, offer in enumerate(state.offers):
        col=column(frame,layout,i)
        alt[i]=print_image(col[2:44],2.3,110,186)
        expected[i]=offer.item
        item=key(offer.item)
        if (not 2<=len(item)<=50 or
                (item!=key(target) and SequenceMatcher(None,item,key(target)).ratio()>=.84)):
            raise Stop(tr("Ambiguous name: ")+offer.item)
        for j,card in enumerate(offer.cards):
            block=card_pixels(col,card.top,card.bottom)
            alt[i,j]=print_image(block[11:37,99:340],2.5,105,177)
            expected[i,j]=card.name
            if card.ability and not any_effect:
                alt[i,j,"skill"]=print_image(block[81:109,14:251],2.3,110,186)
                expected[i,j,"skill"]=card.ability
                ru[i,j]=print_image(block[109:-40,14:259],2.3,110,186)
    if not manual_hero:
        alt["hero"]=print_image(cv2.resize(crop(frame,layout["hero"]),(163,28)),3,60,129)
        expected["hero"]=state.hero
    raw=ocr.batch("en-US",alt)
    corrected={}
    titles={}
    for label, name in expected.items():
        if key(raw[label])!=key(name):
            if manual_hero and type(label) is int:
                titles[label]=confirm_title(column(frame,layout,label),ocr,name,raw[label])
                continue
            if not isinstance(label,tuple) or len(label)!=2:
                raise Stop(tr("Readings disagree: {} / {}").format(name, raw[label]))
            i,j=label
            card=state.offers[i].cards[j]
            block=card_pixels(column(frame,layout,i),card.top,card.bottom)
            if labels:
                from samples import decode
                label_img=block[11:37,99:340]
                matches=[]
                for name,encoded in labels.items():
                    sample=decode(encoded)
                    if (label_img.shape==sample.shape and pixel_error(label_img,sample)<5
                            and cv2.matchTemplate(label_img,sample,cv2.TM_CCOEFF_NORMED)[0,0]>.98):
                        matches.append(name)
                if len(matches)==1:
                    corrected[i,j]=matches[0]
                    continue
                name=card.name
            third=print_image(block[11:37,98:341],3,120,190)
            third=cv2.copyMakeBorder(third,22,22,5,5,cv2.BORDER_CONSTANT,value=255)
            confirm=ocr.batch("en-US",{"verify":third})["verify"]
            if key(confirm)==key(raw[label]) and len(key(confirm))>1:
                corrected[i,j]=confirm
            elif key(confirm)!=key(name):
                raise Stop(tr("Component unconfirmed: {} / {} / {}").format(name, raw[label], confirm))
    for (i,j), desc in ocr.batch("ru",ru).items():
        if words(desc)!=words(state.offers[i].cards[j].description):
            raise Stop(tr("Augment labels differ: {}.{}, check the frame").format(i + 1, j + 1))

    if corrected or titles:
        from dataclasses import replace
        offers=tuple(replace(offer,item=titles.get(i,offer.item),cards=tuple(replace(c,name=corrected.get((i,j),c.name))
               for j,c in enumerate(offer.cards))) for i,offer in enumerate(state.offers))
        state=replace(state,offers=offers)
    return state


class Preview:
    deadline = sale_deadline = float("inf")

    def __init__(self,cfg,samples,ocr,frame=None,screen=None):
        self.cfg=cfg
        self.layout=cfg["layout"]
        self.samples=samples
        self.ocr=ocr
        self.frame=frame
        self.screen=screen

    def check(self):
        if self.screen:
            self.screen.check()

    def observe(self, full=True, *, focus=None):
        if self.screen:
            self.frame=self.screen.capture()
        self.samples.guard(self.frame)
        manual=self.cfg.get("manual_hero")
        s=scan(self.frame,self.layout,self.ocr,self.samples.slots(self.frame),
               effects=not self.cfg.get('any_effect'),manual_hero=manual,focus=focus)
        s=second_read(self.frame,self.layout,self.ocr,s,self.cfg["target"]["item"],
                      self.cfg.get("any_effect",False),self.samples.data.get("names"),manual_hero=manual)
        if self.screen:
            validate_images(self.frame,self.screen.capture(),self.layout)
        return self.samples.prepare(self.frame,s,self.cfg["controls"]["blank_if_total_matches"])

    def notify(self, message):
        print("\a"+message,flush=True)

    def act(self, action):
        raise Stop(tr("Input disabled in dry run"))


class Live(Preview):
    def __init__(self,cfg,samples,ocr,screen,mouse):
        super().__init__(cfg,samples,ocr,screen=screen)
        self.mouse=mouse
        self.rapid=bool(cfg.get("fast") and cfg.get("rapid") and getattr(mouse,"auto_park",False) is True)
        if self.rapid:
            self.mouse.hold_seconds=.008
        self.current=None
        self.last=None
        self.patch={}
        self.ocr.check=self.check

    def check(self):
        self.screen.until=min(self.deadline,self.sale_deadline)
        self.mouse.check()

    def notify(self,message):
        super().notify(message)
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)

    def wait(self,seconds):
        # Python 3.12 on Windows can have a 15.625 ms monotonic tick.
        # QPC keeps 2 ms polls short without changing the OS timer period.
        until=time.perf_counter()+seconds
        while True:
            self.check()
            remaining=until-time.perf_counter()
            if remaining<=0:
                return
            time.sleep(min(.012,remaining))

    def get_frame(self):
        self.check()
        f=self.screen.capture()
        self.latest=f
        # A prefetched frame can already be several milliseconds old.
        observed=getattr(self.screen,"observed_at",None)
        self.seen_at=observed if isinstance(observed,float) else time.perf_counter()
        self.samples.guard(f)
        return f

    def settled(self):
        self.mouse.move(self.layout["park"])
        self.wait(.018 if self.rapid else self.cfg["limits"]["settle_ms"]/1000)
        until=time.monotonic()+self.cfg["limits"]["wait_seconds"]
        a=self.get_frame()
        epoch=getattr(self.screen,"capture_epoch",0)
        while time.monotonic()<until:
            if self.rapid and hasattr(self.screen,"prefetch_present"):
                self.screen.prefetch_present()
            self.wait(.016 if self.rapid else .085)
            b=self.get_frame()
            if epoch!=getattr(self.screen,"capture_epoch",0):
                epoch=self.screen.capture_epoch
                a=b
                continue
            try:
                validate_images(a,b,self.layout)
                return b
            except Stop:
                a=b
        raise Stop(tr("Screen did not stabilize. Click will not be repeated"))

    def _check_inventory(self, f):
        if not self.last:
            return self.samples.slots(f)
        if not steady(crop(f,self.layout["backpack"]),crop(self.frame,self.layout["backpack"])):
            raise Stop(tr("Backpack changed"))
        boxes=inventory_boxes(self.layout)
        changes=[i for i,r in enumerate(boxes) if not steady(crop(f,r),crop(self.frame,r))]
        if len(changes)!=1:
            raise Stop(tr("Expected one slot change, observed: ")+str([i+1 for i in changes]))
        i=changes[0]
        a=self.last
        slots=list(self.current.slots)
        icon=crop(f,boxes[i])
        if a.kind in ("buy","recipe"):
            if slots[i] or self.samples.identify(icon) in ("","?"):
                raise Stop(tr("Item missed the empty slot"))
            ref=self.patch[key(a.item)]["icon"] if a.kind=="buy" else self.samples.icons["recipe"]
            if not icon_matches(icon,ref):
                raise Stop(tr("New slot does not match component or recipe"))
            if a.kind=="buy" and self.samples.is_locked(icon):
                raise Stop(tr("Unexpected lock after purchase"))
            slots[i]=("recipe:" if a.kind=="recipe" else "")+key(a.item)
        elif a.kind=="lock":
            if i!=a.slot or not self.samples.is_locked(icon) or not icon_matches(icon,self.patch[key(a.item)]["icon"]):
                raise Stop(tr("First item lock unconfirmed"))
            slots[i]="locked:"+key(a.item)
        elif a.kind=="sell":
            if i!=a.slot or self.samples.identify(icon)!="":
                raise Stop(tr("Slot release unconfirmed"))
            slots[i]=""
        else:
            raise Stop(tr("Unknown action"))
        return tuple(slots)

    def observe(self,full=True):
        f=self.settled()
        slots=self._check_inventory(f)
        manual=self.cfg.get("manual_hero")
        if full:
            state=scan(f,self.layout,self.ocr,slots,effects=not self.cfg.get('any_effect'),manual_hero=manual)
            state=second_read(f,self.layout,self.ocr,state,self.cfg["target"]["item"],
                              self.cfg.get("any_effect",False),manual_hero=manual)
            state=self.samples.prepare(f,state,self.cfg["controls"]["blank_if_total_matches"])
        else:
            hero,names=names_only(f,self.layout,self.ocr,manual_hero=manual)
            state=State(hero,read_gold(f,self.layout,self.ocr),slots,tuple(Offer(n,()) for n in names))
        validate_images(f,self.get_frame(),self.layout)
        self.frame,self.current=f,state
        self.last=None
        return state

    def preflight(self,col,parts):
        missing=self.samples.missing()
        if missing:
            raise Stop(tr("Missing samples: ")+", ".join(missing))
        self.patch={}
        self.col=col
        self.origin=self.current.offers[col]
        strip=column(self.frame,self.layout,col)
        for p in parts:
            self.patch[key(p.name)]={
                "icon":shop_icon(strip,p).copy(),
                "button":strip[p.top+9:p.top+68,9:305].copy(),
                "name":p.name,"price":p.price}
        # Check all destinations for uniqueness before buying anything.
        for p in parts:
            self.component(strip,p.name,p.price)
        self.original_slots=self.current.slots

    def component(self,strip,item,price):
        ref=self.patch[key(item)]
        x,y=component_hit(strip,ref["button"],ref.get("top"))
        if abs(x-9)>5 or price!=ref["price"]:
            raise Stop(tr("Card moved or price changed"))
        n=amount(strip[y+28:y+56,98:320],15,"after")
        from vision import price_value
        actual=price_value(self.ocr,n)
        if actual!=price or not n.affordable:
            raise Stop(tr("Price changed or item unavailable"))
        return point(self.layout,self.col,x+37,y+29)

    def check_shop_row(self,before,after,index,xy):
        # No card re-segmentation here: a bought card can still be dimming.
        # The exact button, total, icon and titles were verified by Guide.
        col=self.layout["columns"][index]
        cy=round((xy[1]-col[1])*974/col[3])
        a,b=column(before,self.layout,index),column(after,self.layout,index)
        cx=round((xy[0]-col[0])*347/col[2])
        row=np.s_[cy-26:cy+26,78:266] if 165<=cx<=182 else np.s_[cy-26:cy+26,9:305]
        for roi in (np.s_[92:169,121:226],np.s_[178:211,80:310]):
            if not steady(a[roi],b[roi]):
                raise Stop(tr("Icon or total price changed"))
        if not steady(a[row],b[row]):
            if 165<=cx<=182:
                from recipes import active_quote
                from vision import verify_zero
                try:
                    verify_zero(a,(184,179,22,30),True)
                except Stop:
                    rect,total=active_quote(a,self.ocr)
                    if active_quote(b,self.ocr)!=(rect,total) or abs(center(rect)[1]-cy)>1:
                        raise Stop(tr("Active recipe price changed on screen"))
                else:
                    if self.samples.recipe(a,True,298)!=self.samples.recipe(b,True,298):
                        raise Stop(tr("Free recipe moved"))
            else:
                raise Stop(tr("Selected row changed"))
        for key in ("inventory","backpack","wallet","hero"):
            if not steady(crop(before,self.layout[key]),crop(after,self.layout[key])):
                raise Stop(tr("Inventory or balance changed before purchase"))

    def click(self,xy,button,expected,menu=None):
        quick=self.cfg.get("fast") and getattr(self.mouse,"auto_park",False) is True
        # Reuse the just-verified postcondition until hover, which takes a
        # new picture before input. Discard the cached view after 65 ms.
        fresh=(expected if quick and expected is getattr(self,"latest",None)
               and time.perf_counter()-self.seen_at<.065 else self.get_frame())
        if menu is None and button=="right":
            # A purchase tooltip may still be fading over another column.
            # A context action only targets the verified inventory/backpack.
            for k in ("wallet","inventory","backpack","hero","money"):
                if not steady(crop(expected,self.layout[k]),crop(fresh,self.layout[k])):
                    raise Stop(tr("Inventory or balance changed before menu"))
            for i in range(len(self.layout['columns'])):
                if not steady(column(expected,self.layout,i)[:44],column(fresh,self.layout,i)[:44]):
                    raise Stop(tr("Header changed before menu"))
        elif menu is None:
            active=next((i for i,(x,y,w,h) in enumerate(self.layout["columns"])
                         if x<=xy[0]<x+w and y<=xy[1]<y+h),None) if self.cfg.get("fast") else None
            if active is None or not quick:
                validate_images(expected,fresh,self.layout,active)
            else:
                self.check_shop_row(expected,fresh,active,xy)
        else:
            rect=menu
            if not steady(crop(expected,rect),crop(fresh,rect)):
                raise Stop(tr("Menu changed"))
            source=getattr(self,"menu_source",None) if self.cfg.get("fast") else None
            if source is not None:
                from column_roll import verify_menu_source
                verify_menu_source(expected,fresh,source)
            for k in (("wallet","hero") if source is not None else ("wallet","inventory","hero")):
                if not steady(crop(expected,self.layout[k]),crop(fresh,self.layout[k])):
                    raise Stop(tr("HUD changed while selecting the menu row"))
        self.check()
        self.mouse.move(xy)
        hovered=self.get_frame()
        if quick and menu is not None and source is not None:
            from column_roll import verify_menu_source
            for attempt in range(4):
                try:
                    verify_menu_source(expected,hovered,source)
                    break
                except Stop:
                    if attempt==3:
                        raise
                    self.wait(.025)
                    hovered=self.get_frame()
        for k in ("wallet","hero"):
            if not steady(crop(hovered,self.layout[k]),crop(expected,self.layout[k])):
                raise Stop(tr("HUD changed before click"))
        # In-game hover can light the icon and put a cursor sprite over it.
        # Check the stable labels away from the cursor instead of the light effect.
        if menu is None:
            if quick and button=="right":
                rect=getattr(self,"menu_source",None)
                if rect:
                    from column_roll import verify_menu_source
                    verify_menu_source(expected,hovered,rect)
            elif quick and active is not None:
                a,b=(column(img,self.layout,active) for img in (expected,hovered))
                cy=round((xy[1]-self.layout["columns"][active][1])*974/self.layout["columns"][active][3])
                def hover_stable(left,right):
                    if steady(left,right):
                        return True
                    delta=right.astype(np.float32)-left
                    # Hover brightens the entire button. An edge displacement
                    # or a different label is not a uniform brightness shift.
                    if (min(left.std(),right.std())>20 and np.abs(delta).max()<=64 and
                            cv2.matchTemplate(left,right,cv2.TM_CCOEFF_NORMED)[0,0]>.995):
                        return True
                    return (np.abs(delta).max()<=39 and np.abs(delta.mean((0,1))).max()<20
                            and delta.std((0,1)).max()<6)
                cx=round((xy[0]-self.layout["columns"][active][0])*347/self.layout["columns"][active][2])
                edge_roi=np.s_[cy-16:cy+16,235:266] if 165<=cx<=182 else np.s_[cy-26:cy+27,99:320]
                if not steady(a[178:211,80:310],b[178:211,80:310]):
                    raise Stop(tr("Total changed on hover"))
                if not hover_stable(a[edge_roi],b[edge_roi]):
                    if 165<=cx<=182:
                        self.check_shop_row(expected,hovered,active,xy)
                    else:
                        # A cursor trail can cross a struck-through old price.
                        # Require both effective prices and the same component lettering.
                        from vision import price_value
                        label=np.s_[cy-26:cy-2,99:330]
                        if not hover_stable(a[label],b[label]):
                            raise Stop(tr("Component name changed"))
                        values=[amount(col[cy-1:cy+27,98:320],15,"after") for col in (a,b)]
                        if not all(v.affordable for v in values) or price_value(self.ocr,values[0])!=price_value(self.ocr,values[1]):
                            raise Stop(tr("Component price changed on hover"))
            for i in range(len(self.layout['columns'])):
                if not steady(column(hovered,self.layout,i)[:51],column(expected,self.layout,i)[:51]):
                    raise Stop(tr("Header changed on hover"))
        else:
            x,y,w,h=menu
            before=crop(expected,menu)
            after=crop(hovered,menu)
            # A highlighted row may change colour, but its text must still be in place.
            left=max(w//2-10,12)
            edge=lambda im:cv2.Canny(cv2.cvtColor(im[:,:left],cv2.COLOR_BGR2GRAY),55,130)
            if cv2.matchTemplate(edge(before),edge(after),cv2.TM_CCORR_NORMED)[0,0]<.72:
                raise Stop(tr("Menu row changed on hover"))
        self.check()
        self.mouse.click(button)

    def context(self,a):
        if a.slot not in range(6) or self.original_slots[a.slot]:
            raise Stop(tr("Cannot use an original slot"))
        label=self.current.slots[a.slot]
        ident=key(a.item)
        if label not in (ident,"locked:"+ident) or (a.kind=="lock" and label!=ident):
            raise Stop(tr("Item origin unconfirmed"))
        box=inventory_boxes(self.layout)[a.slot]
        icon=crop(self.frame,box)
        if (not icon_matches(icon,self.patch[ident]["icon"])
                or self.samples.is_locked(icon)!=label.startswith("locked:")):
            raise Stop(tr("Icon or lock state changed"))
        self.click(center(box),"right",self.frame)
        # Clear the cursor highlight over the icon before comparing its pixels.
        self.mouse.move(self.layout["park"])
        self.wait(.17)
        opened=self.get_frame()
        # An unrecognised menu is left untouched; never choose a row by index.
        for k in ("wallet","hero"):
            if not steady(crop(self.frame,self.layout[k]),crop(opened,self.layout[k])):
                raise Stop(tr("Menu covers the HUD check area"))
        if not icon_matches(crop(opened,box),icon):
            raise Stop(tr("Menu covers the selected item"))
        x,y,r=self.samples.menu(opened,a.slot,a.kind)
        if steady(crop(opened,r),crop(self.frame,r)):
            raise Stop(tr("Menu opening unconfirmed"))
        self.wait(.065)
        self.click((x,y),"left",opened,r)

    def act(self,a):
        self.check()
        if a.col!=self.col or self.last is not None:
            raise Stop(tr("Invalid action sequence"))
        if a.kind=="buy":
            if self.current.gold-a.price < self.cfg["limits"]["reserve"]:
                raise Stop(tr("Gold reserve reached"))
            strip=column(self.frame,self.layout,a.col)
            xy=self.component(strip,a.item,a.price)
            self.click(xy,a.button,self.frame)
        elif a.kind=="recipe":
            if key(a.item)!=self.current.names[a.col]:
                raise Stop(tr("Recipe header mismatch"))
            strip=column(self.frame,self.layout,a.col)
            rect=self.samples.recipe(strip,True,298)
            xy=point(self.layout,a.col,*center(rect))
            self.click(xy,a.button,self.frame)
        elif a.kind in ("sell","lock"):
            self.context(a)
        else:
            raise Stop(tr("Unknown action"))
        self.last=a
