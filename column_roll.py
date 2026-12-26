"""A single-column transaction. Every yield requires one new image from the caller."""
from i18n import tr,journal_text
from difflib import SequenceMatcher
import cv2
import numpy as np
from engine import key, find_target
from guided import Guide, Click, require
from recipes import bag_box, bag_slots, bag_empty, pending_cost, active_row
from samples import decode, shop_icon, blank_footer, icon_matches
from vision import center, crop, pixel_error, point, unique_hit, column, verify_zero
from ocr import Stop
from penalties import rejected
from augment_scan import review


def near_target(g,via):
    for t in (g.cfg["target"]["item"],via):
        if not t:
            continue
        for i,name in enumerate(g.names):
            if name==key(t):
                if rejected(g,i,announce=True):
                    continue
                if review(g,i,announce=True) is None:
                    continue
                if t==via or g.cfg.get("any_effect"):
                    return g.titles[i],i
                match=find_target(g.state(),g.cfg)
                if match:
                    idx,_=match
                    return g.titles[idx],idx
            elif SequenceMatcher(None,name,key(t)).ratio()>=.78:
                raise Stop(tr("Unclear name similar to target: ")+g.titles[i])
    return None


def scroll_match(icon,strip,rect,fee):
    # The backpack is desaturated. The shop emblem is different for each recipe.
    _,y,_,h=rect
    x={1:110,2:104,3:98,4:90}.get(len(str(fee)),90)
    ref=strip[y+h//2-25:y+h//2+25,x:x+70]
    gray=lambda a:cv2.cvtColor(a,cv2.COLOR_BGR2GRAY)
    observed=cv2.copyMakeBorder(cv2.resize(gray(icon),(86,43)),5,5,2,2,cv2.BORDER_REPLICATE)
    if 38<=len(ref)<50 and fee==0:
        # The shop's lower gradient fades the last part of a tall recipe.
        # Preserve aspect ratio and undo the gradient on the visible portion.
        height=round(len(ref)*.8)
        visible=cv2.resize(gray(ref),(72,height)).astype(np.float32)
        fade=1-.8*np.linspace(0,len(ref)/50,height,dtype=np.float32)[:,None]
        response=cv2.matchTemplate(observed[:height+10].astype(np.float32),visible/fade,cv2.TM_CCOEFF_NORMED)
        return float(response.max())
    response=cv2.matchTemplate(observed,cv2.resize(gray(ref),(72,40)),cv2.TM_CCOEFF_NORMED)
    score=float(response.max())
    if .55<=score<.64:
        # The moving green cursor can pass over the bottom of a gold scroll.
        # Check both its upper detail and the full red channel at the same offset.
        b,g,r=cv2.split(ref.astype(np.float32))
        if ((g[30:]-r[30:]>15)&(g[30:]-b[30:]>25)).sum()>15:
            top=cv2.matchTemplate(observed[:45],cv2.resize(gray(ref),(72,40))[:34],cv2.TM_CCOEFF_NORMED)
            red=cv2.matchTemplate(observed,cv2.resize(ref[:,:,2],(72,40)),cv2.TM_CCOEFF_NORMED)
            _,peak,_,(x0,y0)=cv2.minMaxLoc(top)
            if peak>.74 and red[y0,x0]>.66:
                return float(red[y0,x0])
    return score


def verify_menu_source(before,opened,box):
    # The panel can cover other slots. Compare the visible left side of the
    # source icon, outside the game cursor, before selecting any menu row.
    a,b=(crop(frame,box) for frame in (before,opened))
    h,w=a.shape[:2]
    # If the entire icon is bit-identical, the three regions below still
    # need contrast, but there is no need to register one image to itself.
    identical=np.array_equal(a,b)
    # A cursor glow at one edge should not mask the other one.
    regions=(np.s_[h//10:h-h//10,w//16:w*3//10],
             np.s_[h//12:h*5//16,w//16:w-w//16],
             np.s_[h//14:h-h//10,w//16:2*w//5])
    scores=[]
    for roi in regions:
        left,right=a[roi],b[roi]
        if identical:
            require(left.std()>7,tr("Unconfirmed icon"))
            continue
        require(min(left.std(),right.std())>7,tr("Unconfirmed icon"))
        scores.append(float(cv2.matchTemplate(left,right,cv2.TM_CCOEFF_NORMED)[0,0]))
    if identical:
        return
    left_consistent=min(scores[0],scores[2])>.97 and icon_matches(a,b)
    require(left_consistent or (scores[1]>.65 and max(scores[0],scores[2])>.65 and max(scores)>.85),
            tr("Selected item icon changed after opening the menu"))


def cached_menu(frame,rect,samples,kind):
    # A hit still requires the same label in the same relative position.
    patch=decode(samples.data["menus"][kind]["image"])
    tile=crop(frame,rect)
    return (tile.shape==patch.shape and pixel_error(tile,patch)<=10 and
            cv2.matchTemplate(tile,patch,cv2.TM_CCOEFF_NORMED)[0,0]>=.958)


def predicted_slot(cfg,empty,which):
    choices=tuple(empty)
    require(choices,tr("Expected slot is occupied"))
    cache=cfg.setdefault("_destinations",{})
    return cache.get((which,choices),choices[0])


def purchase_position(before,after,ref):
    if not before.cfg.get("fast"):
        return after.slot(ref)
    free=tuple(i for i,v in enumerate(before.slots) if not v)
    guess=predicted_slot(before.cfg,free,"item")
    actual=[i for i in free if after.slots[i] not in ("","?")]
    require(len(actual)==1,tr("Could not confirm exactly one new slot"))
    if actual[0]!=guess:
        # A different destination must be established by a unique full match.
        guess=after.slot(ref)
        require(guess==actual[0],tr("New component unconfirmed"))
    else:
        after.slot(ref,expected=guess)
    before.cfg["_destinations"]["item",free]=guess
    return guess


def menu_choice(g,prev,pos,kind,bag=False):
    require(g.gold==prev.gold and g.names==prev.names,tr("Menu differs from the last frame"))
    box=bag_box(g.layout,pos) if bag else g.boxes[pos]
    verify_menu_source(prev.frame,g.frame,box)
    cached=g.cfg.setdefault("_menus",{})
    hint=cached.get((kind,bag,pos)) if g.cfg.get("fast") else None
    if hint and cached_menu(g.frame,hint,g.samples,kind):
        rect=hint
    elif bag:
        x,y=center(box)
        pat=decode(g.samples.data["menus"]["sell"]["image"])
        a,b,w,h=unique_hit(g.frame[y-210:y+28,x+30:x+290],pat,.958,10)
        rect=x+30+a,y-210+b,w,h
        require(abs(rect[0]-x-50)<15 and abs(rect[1]-y+68)<32,tr("Scroll menu moved"))
    else:
        _,_,rect=g.samples.menu(g.frame,pos,kind)
    if g.cfg.get("client")=="en":
        # Verify the whole action and the companion label at the same offset.
        # The word Lock also appears inside Unlock.
        x,y,w,h=rect
        locked=kind=="sell" and not bag and prev.samples.is_locked(prev.icons[pos])
        patch=decode(g.samples.data["unlock"] if locked else g.samples.data["menus"]["lock"]["image"])
        observed=crop(g.frame,(x,y-53 if kind=="sell" else y,patch.shape[1],patch.shape[0]))
        require(abs(x-center(box)[0]-54)<14 and pixel_error(observed,patch)<=10 and
                cv2.matchTemplate(observed,patch,cv2.TM_CCOEFF_NORMED)[0,0]>=.958,
                tr("English menu and lock state disagree."))
    require(pixel_error(crop(prev.frame,rect),crop(g.frame,rect))>12,tr("Menu did not appear"))
    cached[kind,bag,pos]=rect
    x,y=center(rect)
    if kind=="sell" and not bag:
        x=rect[0]+rect[2]-5
    return Click((tr("Sell") if kind=="sell" else tr("Lock combining"))+f" / {pos+1}",x,y,menu_rect=rect,source_rect=box)


def free_bag_slots(g):
    if "empty" not in g.samples.data.get("bag",{}):
        raise Stop(tr("Calibrate the backpack"))
    empty=decode(g.samples.data["bag"]["empty"])
    return [i for i,b in enumerate(bag_slots(g.frame,g.layout)) if bag_empty(b,empty)]


def check_roll(g,col,maximum,gross,resuming=False):
    s=g.state(focus=col)
    require(g.names==s.names and g.gold==s.gold,tr("Shop changed"))
    require(len(g.slots)==6 and g.slots==s.slots and "?" not in g.slots,tr("Initial slots unconfirmed"))
    item=s.offers[col]
    strip=g.cols[col]
    parts=[p for p in item.cards if not p.owned]
    for c in item.cards:
        if c.owned and not resuming:
            require(not c.available and c.price is None,tr("Component ownership unclear"))
            if g.samples.stash_match(g.frame,strip,c) is None:
                g.slot(shop_icon(strip,c))
    fee=pending_cost(strip,item,g.ocr,maximum)
    require(fee>0 or col in s.eligible,tr("Cannot confirm zero recipe cost"))
    # A paid scroll is a separate step. A rejected upgrade can be cycled
    # with just its one missing part if all other parts are accounted for.
    single=(len(parts)==1 and fee>0 and any(c.owned for c in item.cards)
            and (rejected(g,col) or review(g,col) is None) and len(free_bag_slots(g))==3)
    require(len(parts)>=(1 if resuming or single else 2) and len(parts)<=g.slots.count(""),tr("Insufficient space for separate purchases"))
    require(len(set(key(p.name) for p in item.cards))==len(item.cards),tr("Duplicate components"))
    limits=g.cfg["limits"]
    require(item.total<=limits["max_per_roll"] and item.total+gross<=limits["max_gross"]
            and g.gold-item.total>=limits["reserve"],tr("Purchase limit or reserve reached"))
    require("bag" in g.samples.data and not [x for x in g.samples.missing() if x!=tr("slot recipe")],
            tr("Missing menu, lock, active recipe or backpack samples"))
    free=free_bag_slots(g)
    require(free,tr("No backpack space for the scroll"))
    for c in parts:
        g.buy(col,c,limits["reserve"],strip)
    return item,parts,fee,free


class Columns:
    """Switch only after a verified full refund for the same unchanged offer."""
    def __init__(self,cfg,col):
        self.col=col
        self.size=len(cfg["layout"]["columns"]) if "layout" in cfg else 3
        self.limit=cfg.get("switch_after",0)
        self.excluded=set(cfg.get("blocked_columns",()))
        self.blocked=set(self.excluded)
        self.continuous=cfg.get("continuous",False)
        self.streak=0
        self.log=cfg.get("on_switch",lambda message:None)
        require(self.size in (3,4) and col in range(self.size) and col not in self.blocked,tr("Selected column is excluded"))
        require(type(self.limit) is int and self.limit>=0,tr("Invalid repeat threshold"))

    def advance(self,report,balance):
        report["column"]=self.col+1
        if not report.get("repeat"):
            self.streak=0
            return self.col
        require("returned" in report and report["returned"]==balance and
                key(report["from"])==key(report["to"]),tr("Repeat detected without a confirmed refund"))
        if not self.limit:
            return None
        self.streak+=1
        if self.streak<self.limit:
            self.log(tr("Repeat {} | column {} | {}/{}").format(report['to'], self.col + 1, self.streak, self.limit))
            return self.col
        self.blocked.add(self.col)
        others=[(self.col+step)%self.size for step in range(1,self.size)]
        for candidate in others:
            if candidate not in self.blocked:
                self.log(tr("{} repeated | switching column {} → {} | refunded {}").format(report['to'], self.col + 1, candidate + 1, balance))
                self.col=candidate
                self.streak=0
                return candidate
        if self.continuous and any(c not in self.excluded for c in others):
            self.blocked=self.excluded|{self.col}
            candidate=next(c for c in others if c not in self.blocked)
            self.log(tr("Repeated offers across all columns | switching column {} → {}").format(self.col + 1, candidate + 1))
            self.col=candidate
            self.streak=0
            return candidate
        self.log(tr("All available columns repeated. Purchases stopped."))
        return None


def resume_parts(start,col,folder,item):
    """Prove ownership of earlier purchases from the log, original empty slots and icons."""
    import json
    from vision import load_image
    rec=json.loads((folder/"parts.json").read_text(encoding="utf8"))
    saved=load_image(folder/"before.png")
    origin=load_image(folder/"inventory.png")
    ledger=(folder/"session.log").read_text(encoding="utf8")
    past=Guide(start.cfg,start.samples,start.ocr,saved)
    baseline=Guide(start.cfg,start.samples,start.ocr,origin)
    adjusted=rec.get("resume_gold")
    require(past.names==start.names and past.hero==start.hero
            and (past.summary==start.summary if adjusted is None else start.gold==adjusted)
            and rec["column"]==col+1 and key(rec["item"])==key(item.item)
            and baseline.gold==rec["gold"],tr("Interrupted operation mismatch"))
    held={}
    for j,(number,name,price) in enumerate(rec["parts"]):
        pos=number-1
        match=[p for p in item.cards if key(p.name)==key(name) and p.owned]
        require(0<=pos<6 and not baseline.slots[pos] and pos not in held and len(match)==1
                and journal_text("{} / {} for {}",rec.get("language","ru")).format(item.item, name, price) in ledger,tr("Component origin unconfirmed"))
        icon=cv2.convertScaleAbs(shop_icon(start.cols[col],match[0]),alpha=2.45)
        require(start.slot(icon,j==0)==pos and pixel_error(past.icons[pos],start.icons[pos])<6,
                tr("Lock and component mismatch"))
        held[pos]=(icon,j==0,price)
    cost=sum(v[2] for v in held.values())
    require(held and past.gold+cost==baseline.gold,tr("Previous component costs do not add up"))
    if adjusted is not None:
        # Explicit continuation after moving all unrelated items to the stash.
        # Only tracked purchases may remain, and the bag must be empty.
        require(all(i in held or not v for i,v in enumerate(start.slots)) and
                all(bag_empty(im,decode(start.samples.data["bag"]["empty"])) for im in bag_slots(start.frame,start.layout)),
                tr("Expected only purchased components and an empty backpack"))
        return held,("",)*6,start.gold+cost
    for i in range(6):
        if i not in held:
            require(pixel_error(baseline.icons[i],start.icons[i])<6,tr("Initial slots changed"))
    require(held and start.gold+sum(v[2] for v in held.values())==baseline.gold and
            pixel_error(crop(origin,start.layout["backpack"]),crop(start.frame,start.layout["backpack"]))<5,
            tr("Balance or backpack changed"))
    return held,baseline.slots,baseline.gold


def transaction(start,col,maximum,via="",gross=0):
    state=start
    l=start.layout
    recovery=start.cfg.pop("resume_parts",None)
    item,parts,fee,free=check_roll(start,col,maximum,gross,bool(recovery))
    src=start.cols[col]
    gold=start.gold
    names=start.names
    bag=bag_slots(start.frame,l)
    stash=[rect for card in item.cards if card.owned
           and (rect:=start.samples.stash_match(start.frame,src,card)) is not None]
    held,initial,original_gold=resume_parts(start,col,recovery,item) if recovery else ({},start.slots,start.gold)
    report={"from":item.item,"total":item.total+original_gold-gold,"recipe":fee}
    limits=start.cfg["limits"]
    def budget(cost):
        require(cost<=limits["max_per_roll"] and gross+cost<=limits["max_gross"] and
                original_gold-cost>=limits["reserve"],tr("Price exceeds budget"))
    budget(report["total"])
    def step(click,clear_cursor=False):
        nonlocal state
        frame=yield click
        menu_open=clear_cursor or (click.button=="right" and tr("menu") in click.action)
        # A fading tooltip can cross the shop balance. Retry the observation only.
        refresh=start.cfg.get("reread")
        for attempt in range(5):
            try:
                observed=Guide(start.cfg,start.samples,start.ocr,frame,previous=state,menu_open=menu_open)
                require(observed.gold==gold,tr("After {} expected {}, observed {}").format(click.action, gold, observed.gold))
                state=observed
                return
            except Stop:
                if not refresh or attempt==4:
                    raise
                frame=refresh(frame)
                if frame is None:
                    raise

    def refresh_view():
        nonlocal state
        refresh=start.cfg.get("reread")
        frame=refresh(state.frame) if refresh else None
        if frame is None:
            return False
        for attempt in range(5):
            try:
                updated=Guide(start.cfg,start.samples,start.ocr,frame,previous=state)
                break
            except Stop:
                if attempt==4:
                    raise
                frame=refresh(frame)
                if frame is None:
                    raise
        require(updated.gold==gold and updated.names==names,tr("Balance or stock changed"))
        state=updated
        return True

    def check(receipt=False):
        for attempt in range(5):
            try:
                return check_view(receipt)
            except Stop:
                if attempt==4 or not refresh_view():
                    raise

    def check_view(receipt):
        require(state.names==names, tr("Offers changed"))
        for i,old in enumerate(initial):
            if i in held:
                ref,locked,_=held[i]
                require(state.slot(ref,locked,expected=i)==i,tr("Icon or lock moved"))
            elif old:
                require(old==state.slots[i] and pixel_error(state.icons[i],start.icons[i])<7,tr("Original item changed"))
            else:
                require(not state.slots[i],tr("Slot {} unexpectedly occupied").format(i + 1))
        for rect in stash:
            require(pixel_error(crop(state.frame,rect),crop(start.frame,rect))<4,tr("Stashed component changed"))
        cur=bag_slots(state.frame,l)
        changed=[i for i in range(3) if pixel_error(bag[i],cur[i])>6]
        if receipt:
            require(len(changed)==1 and changed[0] in free,tr("The scroll must land in an empty backpack slot"))
            if start.cfg.get("fast"):
                expected=predicted_slot(start.cfg,free,"bag")
                start.cfg["_destinations"]["bag",tuple(free)]=changed[0]
                if expected!=changed[0] and start.cfg.get("on_switch"):
                    start.cfg["on_switch"](tr("Confirmed scroll slot {}").format(changed[0] + 1))
            return changed[0]
        require(not changed,tr("Backpack changed"))

    def menu(pos,kind,refund=0,in_bag=False):
        nonlocal gold,state
        before=state
        box=bag_box(l,pos) if in_bag else state.boxes[pos]
        opening=Click((tr("Scroll") if in_bag else tr("Component"))+tr(" / menu {}").format(pos + 1),*center(box),"right",source_rect=box)
        yield from step(opening)
        reread=start.cfg.get("reread") if start.cfg.get("rapid") else None
        for attempt in range(4):
            try:
                action=menu_choice(state,before,pos,kind,in_bag)
                break
            except Stop:
                if not reread:
                    if not start.cfg.get("native_park") or not start.cfg.get("continuous"):
                        raise
                    action=None
                    break
                if attempt==3:
                    raise
                # A hover glow can arrive before the menu text. Only reread
                # the original slot. Rapid mode never reissues the click.
                require(state.gold==before.gold and state.names==before.names,
                        tr("Menu differs from the last frame"))
                verify_menu_source(before.frame,state.frame,box)
                frame=reread(state.frame)
                if frame is None:
                    raise
                state=Guide(start.cfg,start.samples,start.ocr,frame,menu_open=True,previous=state)
        if action is None:
            # A previous fading panel can absorb a right-click. Re-open
            # only after proving the entire unoccluded pre-menu state.
            yield from step(Click(tr("Check that the menu closed"),*l["park"],"move"))
            check(receipt=in_bag)
            require(state.summary==before.summary and all(pixel_error(a,b)<5 for a,b in zip(state.icons,before.icons))
                    and pixel_error(crop(before.frame,l["backpack"]),crop(state.frame,l["backpack"]))<5,
                    tr("Initial slots unconfirmed after hovering"))
            before=state
            yield from step(opening)
            action=menu_choice(state,before,pos,kind,in_bag)
        gold+=refund
        x,y,w,h=l["inventory"]
        # The cursor's glow can mask an otherwise empty slot. After verifying
        # the gold and headers, allow only a cursor move, then recheck all slots.
        margin=34 if pos>=3 and not in_bag else 8
        if kind=="sell":
            margin=max(margin,start.samples.data.get("cursor_margin",8))
        clear=(not start.cfg.get("native_park") and x-8<=action.x<x+w+margin and y-8<=action.y<y+h+8)
        yield from step(action,clear_cursor=clear)
        def menu_visible():
            return cached_menu(state.frame,action.menu_rect,state.samples,kind)
        if start.cfg.get("native_park") and menu_visible():
            # Wait out a frame of fade before closing a genuinely stale panel.
            refresh_view()
        if start.cfg.get("native_park") and menu_visible():
            require(state.names==names and state.gold==gold,tr("Action outcome unconfirmed"))
            if kind=="lock":
                require(not in_bag and state.slot(held[pos][0],True,expected=pos)==pos,tr("Lock did not appear"))
            elif in_bag:
                empty=decode(state.samples.data["bag"]["empty"])
                require(bag_empty(bag_slots(state.frame,l)[pos],empty),tr("Scroll was not sold"))
            else:
                require(state.slots[pos]=="",tr("Component sale unconfirmed"))
            banner=l["shop"]
            require(pixel_error(crop(state.frame,banner),state.samples.anchors["shop"])<8,
                    tr("Shop label unconfirmed"))
            yield from step(Click(tr("Close open menu"),*center(banner)))
            for attempt in range(5):
                if not menu_visible() or not refresh_view():
                    break
            require(not menu_visible(),tr("Menu did not close"))
        if clear:
            yield from step(Click(tr("Dismiss tooltip"),*l["park"],"move"))

    for j,part in enumerate(parts):
        check()
        try:
            action=state.buy(col,part,limits["reserve"],src)
        except Stop:
            # A purchased modifier can reprice the unbought items in the shop.
            # Re-identify the same pending cards and reconcile the new total.
            if not held:
                raise
            for attempt in range(5):
                try:
                    obs=state.state(focus=col)
                    current=obs.offers[col]
                    require(len(current.cards)==len(item.cards) and
                            all(c.owned or c.available for c in current.cards),tr("Cards refreshing"))
                    break
                except Stop:
                    if attempt==4 or not refresh_view():
                        raise
                    check()
            remain=[p for p in current.cards if not p.owned]
            require(obs.names==names and obs.gold==gold and
                    [key(p.name) for p in remain]==[key(p.name) for p in parts[j:]],
                    tr("Offer contents changed"))
            for old,new in zip(parts[j:],remain):
                require(icon_matches(shop_icon(src,old),shop_icon(state.cols[col],new)),
                        tr("Icon changed during price update"))
            fee=pending_cost(state.cols[col],current,state.ocr,maximum)
            require(fee>0 or col in obs.eligible,tr("Free recipe unconfirmed"))
            total=original_gold-gold+current.total
            budget(total)
            if start.cfg.get("on_switch"):
                start.cfg["on_switch"](tr("Recalculated {} | {} → {} | total {}").format(part.name, part.price, remain[0].price, total))
            report.update(total=total,recipe=fee)
            parts[j:]=remain
            part=parts[j]
            src=state.cols[col]
            action=state.buy(col,part,limits["reserve"],src)
        before=state
        gold-=part.price
        yield from step(action)
        ref=shop_icon(src,part)
        pos=purchase_position(before,state,ref)
        require(not start.slots[pos] and pos not in held,tr("Slot occupied before purchase"))
        held[pos]=(ref,False,part.price)
        # If the free scroll is already in the bag, the last purchase may
        # advance this column without creating a new scroll. Never click a
        # recipe on the new offer. Require conservation of the whole bag.
        if j==len(parts)-1 and not fee and [i for i in range(len(names)) if state.names[i]!=names[i]]==[col]:
            names=state.names
            report.update(to=state.titles[col],automatic=True)
        check()
        if j==0 and not recovery:
            yield from menu(pos,"lock")
            held[pos]=(ref,True,part.price)
            check()
        elif not start.cfg.get("native_park"):
            # A tooltip on the left hides the next row. A native driver only moves.
            yield from step(Click(tr("Dismiss tooltip"),*l["park"],"move"))
            check()
    if not report.get("automatic"):
        if not fee and item.cards[-1].bottom>=930 and start.cfg.get("native_park"):
            verify_zero(state.cols[col],(184,179,22,30),True)
            x,y=point(l,col,360,242)
            end=point(l,col,360,860)[1]
            bar=state.frame[y:end,x:x+4].astype(np.float32)
            visible=(bar.size and np.mean((np.abs(bar[:,:,0]-bar[:,:,1])<3)
                         & (bar[:,:,1]>76) & (bar[:,:,1]-bar[:,:,2]>9))>.90)
            if visible:
                yield from step(Click(tr("Reveal bottom recipe"),*point(l,col,275,770),"wheel"))
                check()
        for attempt in range(7):
            ready=state.cols[col]
            try:
                if fee:
                    from recipes import active_quote
                    rect,actual=active_quote(ready,start.ocr)
                else:
                    verify_zero(ready,(184,179,22,30),True)
                    try:
                        rect=start.samples.recipe(ready,True,298)
                    except Stop:
                        if item.cards[-1].bottom<890:
                            raise
                        rect=start.samples.faded_zero(ready,item.cards[-1].bottom)
                break
            except Stop:
                refresh=start.cfg.get("reread")
                if not refresh or attempt==6:
                    raise
                frame=refresh(state.frame)
                if frame is None:
                    raise
                state=Guide(start.cfg,start.samples,start.ocr,frame,previous=state)
                require(state.gold==gold,tr("Gold changed before recipe purchase"))
                check()
        if fee:
            require(actual<=maximum,tr("Scroll price now exceeds the limit"))
            fee=actual
            budget(original_gold-gold+fee)
            report.update(total=original_gold-gold+fee,recipe=fee)
        action=Click(tr("Recipe ")+item.item,*point(l,col,*center(rect)),start.cfg["controls"]["recipe_button"],fee)
        gold-=fee
        yield from step(action)
        changed=[i for i in range(len(names)) if state.names[i]!=names[i]]
        same=not changed and start.cfg.get("refund_repeat",False)
        if same:
            verify_zero(state.cols[col],(184,179,22,30),True)
            report["repeat"]=True
        else:
            require(changed==[col],tr("Expected a change in column {}, changed {}").format(col + 1, [i + 1 for i in changed]))
        names=state.names
        pos=check(receipt=True)
        score=scroll_match(bag_slots(state.frame,l)[pos],ready,rect,fee)
        require(score>=.64,tr("Scroll unconfirmed in backpack ({:.2f})").format(score))
        report.update(to=state.titles[col],slot=pos+1)
    # During refunds the last tooltip can hide a modifier. Inspect the new
    # target after all refunds, with its own original component rows visible.
    delayed=(start.cfg.get("skip_negative") or start.cfg.get("approval")) and start.cfg.get("finish_refund")
    if not delayed and near_target(state,via):
        report["found"]=True
        if not start.cfg.get("finish_refund"):
            return state,report
    if not report.get("automatic"):
        yield from menu(pos,"sell",fee,True)
        check()
    for pos in reversed(list(held)):
        yield from menu(pos,"sell",held[pos][2])
        del held[pos]
        check()
    require(state.slots==initial and state.gold==original_gold,tr("Full refund unconfirmed"))
    report["returned"]=state.gold
    if delayed and any(n in (key(start.cfg["target"]["item"]),key(via)) for n in state.names):
        # The caller always rechecks the exact result on this clean frame.
        report["candidate"]=True
    return state,report


def assemble(start,col,title,maximum,*,with_state=False,gross=0):
    """Single supervised purchase for an exact, confirmed offer. Never sell or lock."""
    require(not rejected(start,col),tr("Item with a penalty excluded from assembly"))
    approved=review(start,col)
    require(approved is not None,tr("Augments do not match the approved list"))
    src=start.cols[col]
    l=start.layout
    s=start.state(focus=col)
    item=s.offers[col]
    require(key(title)==key(item.item)==start.names[col] and s.gold==start.gold
            and s.names==start.names,tr("Verify the item to build"))
    fee=pending_cost(src,item,start.ocr,maximum)
    require(fee>0 or col in s.eligible,tr("Recipe price unconfirmed"))
    require(len(set(key(p.name) for p in item.cards))==len(item.cards),tr("Repeated components"))
    limits=start.cfg["limits"]
    require(item.total<=min(limits["max_per_roll"],limits["max_gross"]-gross)
            and s.gold-item.total>=limits["reserve"],tr("Build budget exceeded"))
    parts=[p for p in item.cards if not p.owned]
    require(0<len(parts)<=start.slots.count(""),tr("Insufficient space to build"))
    refs={}
    for p in item.cards:
        if p.owned:
            require(p.price is None and not p.available,tr("Owned component status unclear"))
            icon=shop_icon(src,p)
            refs[start.slot(icon)]=icon
        else:
            start.buy(col,p,limits["reserve"],src)
    require(len(refs)+len(parts)==len(item.cards),tr("Ambiguous component slots"))
    expected=start.gold
    state=start
    def check(g,assembled=False):
        require(g.gold==expected,tr("Build balance {}, expected {}").format(g.gold, expected))
        require(pixel_error(crop(start.frame,l["backpack"]),crop(g.frame,l["backpack"]))<6,tr("Backpack changed"))
        if not assembled:
            require(start.names==g.names,tr("Offer changed before recipe purchase"))
        for i,old in enumerate(start.slots):
            if i in refs:
                if not assembled:
                    require(g.slot(refs[i])==i,tr("Component changed"))
            elif old:
                require(old==g.slots[i] and pixel_error(start.icons[i],g.icons[i])<7,tr("Original inventory changed"))
            elif not assembled:
                require(not g.slots[i],tr("Empty slot occupied"))
    for part in parts:
        if state is not start:
            require(not rejected(state,col),tr("A penalty appeared during assembly"))
            require(review(state,col)==approved,tr("Augments changed during assembly"))
        action=state.buy(col,part,limits["reserve"],src)
        expected-=part.price
        previous=state
        state=Guide(start.cfg,start.samples,start.ocr,(yield action),previous=previous)
        icon=shop_icon(src,part)
        pos=purchase_position(previous,state,icon)
        require(not start.slots[pos] and pos not in refs,tr("Purchased component unconfirmed"))
        refs[pos]=icon
        check(state)
        state=Guide(start.cfg,start.samples,start.ocr,(yield Click(tr("Dismiss tooltip"),*l["park"],"move")))
        check(state)
    if approved:
        require(not rejected(state,col) and review(state,col)==approved,
                tr("Augments unconfirmed before recipe purchase"))
    if fee:
        rect=active_row(state.cols[col],fee,start.ocr)
        action=Click(tr("Assemble ")+title,*point(l,col,*center(rect)),start.cfg["controls"]["recipe_button"],fee)
    else:
        verify_zero(state.cols[col],(184,179,22,30),True)
        action=state.zero(col)
    expected-=fee
    state=Guide(start.cfg,start.samples,start.ocr,(yield action))
    check(state,True)
    pos=state.slot(src[92:169,121:226])
    require(pos in refs or not start.slots[pos],tr("Unexpected destination for finished item"))
    require(all(not v for i,v in enumerate(state.slots) if i!=pos and
                (i in refs or not start.slots[i])),tr("Components left after assembly"))
    report={"assembled":item.item,"slot":pos+1,"total":item.total,"gold":state.gold,"offers":state.titles}
    if with_state:
        return state,report
    return report


def collect(state,col,maximum,via,rolls):
    """Collect a named prerequisite, then its upgrade, in the selected column."""
    cfg=state.cfg
    target=cfg["target"]["item"]
    find_only=cfg.get("find_only",False)
    require(cfg.get("any_effect") and key(target) and (not via or key(via)!=key(target)),
            tr("Use distinct target and prerequisite names with --any-effect"))
    require(not (via and find_only),tr("Find-only mode cannot build a prerequisite"))
    require(0<=col<len(state.names) and maximum>=0,tr("Check the column and maximum price"))
    cfg=dict(cfg,finish_refund=True)
    columns=Columns(cfg,col)
    state.cfg=cfg
    history=[]
    count=0
    continuous=cfg.get("continuous",False)
    log=cfg.get("on_switch",lambda message:None)
    begin=cfg.get("on_start",lambda view,index:None)
    built=[]
    gross=0
    saved=state.samples.icons.get(key(via)) if via else None
    have=bool(saved is not None and any(icon_matches(im,saved) for im in state.icons))
    if have:
        state.slot(saved)
    while True:
        budgeted=sum(p["total"] for p in built) if continuous else gross
        intermediate="" if have else via
        found=near_target(state,intermediate)
        if found:
            name,where=found
            if find_only:
                return {"found":name,"column":where+1,"rolls":history,"count":count,"built":built,
                        "gross":gross,"gold":state.gold,"offers":state.titles}
            require(where==col,tr("Target in another column. Rolling stopped"))
            final=key(name)==key(target)
            require(final or not have,tr("Prerequisite already owned. Duplicate purchase stopped"))
            if final and via:
                item=state.state().offers[col]
                needed=[p for p in item.cards if key(p.name)==key(via) and p.owned]
                require(len(needed)==1,tr("Required component unconfirmed: ")+via)
            begin(state,col)
            state,report=yield from assemble(state,col,target if final else via,maximum,with_state=True,gross=budgeted)
            log(tr("Built {} | gold {}").format(report['assembled'], state.gold))
            if cfg.get("on_complete"):
                cfg["on_complete"]()
            built.append(report)
            gross+=report["total"]
            if final:
                break
            have=True
            baseline=state.summary
            state=Guide(cfg,state.samples,state.ocr,(yield Click(tr("Dismiss tooltip"),*state.layout["park"],"move")))
            require(baseline==state.summary,tr("State changed after assembly"))
            continue
        if not continuous and count>=rolls:
            break
        begin(state,col)
        state,report=yield from transaction(state,col,maximum,intermediate,budgeted)
        require(report.get("returned")==state.gold,tr("Refund unconfirmed after rolling"))
        count+=1
        log(tr("Roll {} | column {} | {} → {} | refunded {}").format(count, col + 1, report['from'], report['to'], state.gold))
        if cfg.get("on_complete"):
            cfg["on_complete"]()
        history.append(report)
        if continuous:
            del history[:-50]
        gross+=report["total"]
        if report.get("found") or (report.get("candidate") and near_target(state,intermediate)):
            continue
        new_col=columns.advance(report,state.gold)
        if new_col is None:
            break
        col=new_col
    return {"rolls":history,"count":count,"built":built,"gross":gross,"gold":state.gold,"offers":state.titles,"column":col+1}
