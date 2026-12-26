"""The same one-column decisions for the desktop, dry-run and image replay."""
from i18n import tr,journal_action,journal_text,journal_line
import time
from column_roll import near_target, check_roll, transaction, Columns
from engine import validate
from guided import Guide
from ocr import Stop


def missing_column(samples):
    problems=[x for x in samples.missing() if x!=tr("slot recipe")]
    if not samples.data.get("bag",{}).get("empty"):
        problems.append(tr("empty backpack slot"))
    return problems


def hud_probe(layout,regions):
    """One fixed bottom strip for repeated checks, or use full frames."""
    if "size" not in layout:
        return None
    w,h=layout["size"]
    x,y,iw,ih=layout["inventory"]
    left=max(0,x-12)
    top=max(0,y-165)
    if any(a<left or b<top or a+c>w or b+d>h for a,b,c,d in regions):
        return None
    return left,top,w-left,h-top


def step_frame(port,cfg,action,before):
    """Perform one input at most. The generator still checks the returned frame."""
    from driver import steady
    from vision import crop
    port.check()
    limits=cfg["limits"]
    layout=port.layout
    if action.button=="wheel":
        from vision import column
        index=next((i for i,(x,y,w,h) in enumerate(layout["columns"])
                    if x<action.x<x+w and y<action.y<y+h),None)
        if index is None:
            raise Stop(tr("Rolling column not found"))
        current=port.get_frame()
        if not steady(column(before,layout,index)[:225],column(current,layout,index)[:225]):
            raise Stop(tr("Offer changed before scrolling"))
        port.mouse.move((action.x,action.y))
        port.wait(.04)
        port.mouse.wheel_down()
        port.wait(.055)
        port.mouse.move(layout["park"])
        original=column(current,layout,index)[890:970]
        until=time.monotonic()+limits["wait_seconds"]
        prev=None
        epoch=getattr(port.screen,"capture_epoch",0)
        while time.monotonic()<until:
            port.wait(.03)
            now=port.get_frame()
            if epoch!=getattr(port.screen,"capture_epoch",0):
                prev=None
                epoch=port.screen.capture_epoch
            tail=column(now,layout,index)[890:970]
            if prev is not None and not steady(tail,original) and steady(tail,prev):
                return now
            prev=tail
        raise Stop(tr("No visible scroll in the selected column"))
    if action.button=="move":
        # The native adapter already parked immediately after the left click.
        # Always get a new frame, but do not impose another full delay.
        port.mouse.move(layout["park"])
        if action.action==tr("Check that the menu closed"):
            port.wait(.24)
        return port.get_frame()
    if action.price and port.sale_deadline==float("inf"):
        port.sale_deadline=min(port.deadline,time.monotonic()+limits["sale_seconds"])
    rapid=cfg.get("rapid") and getattr(port,"rapid",False) is True
    port.menu_source=action.source_rect
    port.click((action.x,action.y),action.button,before,menu=action.menu_rect)
    if action.button!="right":
        # Let Dota receive mouse-up while the pointer is still on the menu row.
        if action.menu_rect and getattr(port.mouse,"auto_park",False) is True:
            port.wait(.004 if rapid else .012)
        port.mouse.move(layout["park"])
    if not cfg.get("fast"):
        port.wait(limits["settle_ms"]/1000)
        return port.get_frame()

    # Wait for a real visible transition, then two stable readings. Never
    # resend the action if the UI takes longer than the deadline to respond.
    regions=[layout[k] for k in ("inventory","backpack","wallet")]
    if action.button=="right":
        x,y=action.x,action.y
        h,w=before.shape[:2]
        pane=(x+62,max(0,y-108),min(170,w-x-62),min(111,h-max(0,y-108)))
        if action.source_rect and getattr(port.mouse,"auto_park",False) is True:
            regions=[pane,layout["wallet"]]
        else:
            regions.append(pane)
    elif action.menu_rect:
        if action.source_rect and getattr(port.mouse,"auto_park",False) is True:
            regions=[action.source_rect,layout["wallet"],action.menu_rect]
        else:
            regions.append(action.menu_rect)
    started=time.monotonic()
    until=started+limits["wait_seconds"]
    # Menu actions only need the next UI paint, followed by a stable frame.
    is_menu=action.button=="right" or action.menu_rect is not None
    grab=getattr(port.screen,"capture_region",None) if rapid else None
    rect=hud_probe(layout,regions) if callable(grab) else None
    if rect:
        relative=[(x-rect[0],y-rect[1],w,h) for x,y,w,h in regions]
    original=[crop(before,r) for r in regions]
    if not rapid:
        port.wait(.006 if is_menu else .02)
    prev=None
    checked=started
    epoch=getattr(port.screen,"capture_epoch",0)
    prefetch=getattr(port.screen,"prefetch",None) if rapid else None
    while time.monotonic()<until:
        # Only the first observation can be partial. Every decision requires
        # a second, full fresh frame with the shop and inventory guards intact.
        if rect and prev is None and time.monotonic()-checked<.075:
            port.check()
            piece=grab(rect)
            if piece.shape!= (rect[3],rect[2],3):
                raise Stop(tr("Region outside frame"))
            tiles=[crop(piece,r) for r in relative]
            now=None
        else:
            now=port.get_frame()
            checked=time.monotonic()
            tiles=[crop(now,r) for r in regions]
        # Do not confirm a DXGI observation with a different reader.
        if epoch!=getattr(port.screen,"capture_epoch",0):
            prev=None
            epoch=port.screen.capture_epoch
        changed=any(not steady(a,b) for a,b in zip(original,tiles))
        if action.menu_rect and steady(original[-1],tiles[-1]):
            # A successful sale can leave a fading panel behind. Verify the
            # slot, price and lock before the transaction may dismiss it.
            if not action.source_rect or time.monotonic()-started<.32:
                changed=False
        if changed and now is not None and prev is not None and all(steady(a,b) for a,b in zip(prev,tiles)):
            port.check()
            return now
        prev=tiles if changed else None
        if callable(prefetch):
            prefetch(None if changed else rect)
        port.wait(.002 if rapid else (.006 if is_menu else .012))
    raise Stop(tr("No stable change after ")+action.action+tr(". Retry disabled"))


def run_column(port,cfg,col,maximum=0,via="",*,live=False,log=print):
    validate(cfg)
    if col not in range(len(cfg["layout"]["columns"])) or type(maximum)!=int or maximum<0:
        raise Stop(tr("Check the column and recipe limit"))
    limits=cfg["limits"]
    port.deadline=time.monotonic()+limits["max_seconds"]
    if live:
        if missing_column(port.samples):
            raise Stop(tr("Calibrate the backpack, menus and recipe"))
        frame=port.settled()
    elif port.screen:
        frame=port.screen.capture()
    else:
        frame=port.frame
    state=Guide(dict(cfg,on_switch=log),port.samples,port.ocr,frame)
    columns=Columns(dict(cfg,on_switch=log),col)
    gross=0
    last=None
    for count in range(limits["max_rolls"]+1):
        port.check()
        log(tr("Gold {} | spent {} | completed {} | ").format(state.gold, gross, count)+" / ".join(state.titles))
        found=near_target(state,via)
        if found:
            title,idx=found
            message=tr("FOUND | {} | column {} | {}").format(state.hero, idx + 1, title)
            if last and "returned" in last:
                message+=tr(" | Purchases refunded, balance {}").format(state.gold)
            elif count:
                message+=tr(" | Stopped before selling the last scroll and components")
            port.notify(message)
            return message
        if last and last.get("found"):
            raise Stop(tr("Target unconfirmed after refund. Purchases stopped"))
        if last:
            next_col=columns.advance(last,state.gold)
            if next_col is None:
                return tr("Refund complete. Repeated offers stopped the search.")
            col=next_col
        if count==limits["max_rolls"]:
            return tr("Roll limit reached")
        if not live:
            item,parts,fee,_=check_roll(state,col,maximum,gross)
            plan=" → ".join([parts[0].name,tr("lock"),*[c.name for c in parts[1:]],tr("recipe {}").format(fee),tr("verify"),tr("refund")])
            return tr("Dry run | column {} | {} | {} | total {}").format(col + 1, item.item, plan, item.total)
        gen=transaction(state,col,maximum,via,gross)
        a=next(gen)
        port.sale_deadline=min(port.deadline,time.monotonic()+limits["sale_seconds"])
        while True:
            port.check()
            log(f"  {a.action}"+(tr(" for {}").format(a.price) if a.price else ""))
            frame=step_frame(port,cfg,a,frame)
            try:
                a=gen.send(frame)
            except StopIteration as outcome:
                state,report=outcome.value
                break
        port.sale_deadline=float("inf")
        gross+=report["total"]
        last=report
        log(tr("  {} → {} | balance {}").format(report['from'], report['to'], state.gold))
    raise Stop(tr("Invalid roll count"))


def save_pending(origin,col,pending,log):
    """Local crash journal for a single unfinished cycle, never input on its own."""
    from samples import LOCAL
    import json, hashlib, cv2
    folder=LOCAL/("resume"+str(time.time_ns()))
    try:
        folder.mkdir()
        def save(name,frame):
            ok,data=cv2.imencode(".png",frame,[cv2.IMWRITE_PNG_COMPRESSION,1])
            if not ok:
                raise OSError(tr("encoding frame"))
            (folder/name).write_bytes(data)
            return hashlib.sha256(data).hexdigest()
        save("origin.png",origin)
        steps=[]
        commands=[]
        for i,(a,after) in enumerate(pending):
            name="before.png" if i==len(pending)-1 else str(i)+".png"
            steps.append(dict(command=[journal_action(a.action,"en"),a.x,a.y,a.button,a.price],image=name,sha256=save(name,after)))
            commands.append(journal_line(a,"en"))
        (folder/"session.log").write_text("\n".join(commands),encoding="utf8")
        (folder/"audit.json").write_text(json.dumps(dict(column=col+1,steps=steps,language="en"),ensure_ascii=False),encoding="utf8")
        log(tr("Saved log {} | column {}").format(folder.name, col + 1))
    except (cv2.error,OSError) as error:
        log(tr("Could not save log: {}").format(error))


def resume_decision(gen,state,record,pending=None):
    """Match the recorded decisions, never re-issue purchased actions."""
    from guided import require
    from vision import load_image, crop, pixel_error
    from samples import LOCAL
    import json
    import hashlib
    folder=LOCAL/record
    audit=json.loads((folder/"audit.json").read_text(encoding="utf8"))
    code=audit.get("language","ru")
    expected=load_image(folder/"before.png")
    menu=audit["steps"][-1]["command"][3]=="right"
    checked=Guide(state.cfg,state.samples,state.ocr,expected,menu_open=True,previous=state if menu else None)
    require(checked.names==state.names and checked.gold==state.gold,tr("Shop or balance changed after stopping"))
    closing=(len(audit["steps"])>1 and audit["steps"][-2]["command"][3]=="right"
             and audit["steps"][-1]["command"][3]=="left")
    closing=closing or audit["steps"][-1]["command"][0]==journal_text("Close open menu",code)
    if closing:
        # The menu can mask neighbouring slots for a frame after the sale.
        # All slots, source, bag, balance and lock are checked by gen.send
        # against the pre-menu state before another command can be returned.
        require("?" not in state.slots,tr("Wait for the menu to close"))
    if not menu and not closing:
        require(checked.slots==state.slots,tr("Slots differ from the last frame"))
        for rect in state.boxes+[state.layout["backpack"]]:
            require(pixel_error(crop(expected,rect),crop(state.frame,rect))<5,tr("Inventory changed after stopping"))
    commands=[]
    action=next(gen)
    for entry in audit["steps"]:
        signature=[journal_action(action.action,code),action.x,action.y,action.button,action.price]
        require(entry["command"]==signature,tr("Command does not match the log"))
        commands.append(journal_line(action,code))
        path=folder/entry["image"]
        require(path.resolve().parent==folder.resolve() and
                hashlib.sha256(path.read_bytes()).hexdigest()==entry["sha256"],tr("Frame changed"))
        if pending is not None:
            pending.append((action,load_image(path) if entry is not audit["steps"][-1] else state.frame))
        if entry is not audit["steps"][-1]:
            action=gen.send(load_image(path))
    require("\n".join(commands) in (folder/"session.log").read_text(encoding="utf8"),
            tr("Sequence missing from the log"))
    return gen.send(state.frame)


def run_collection(port,cfg,col,maximum,via,*,live=False,log=print):
    """Drive exactly one checked action per frame. No input for scan."""
    from column_roll import collect
    validate(cfg)
    rules=cfg["limits"]
    port.deadline=float("inf") if cfg.get("continuous") else time.monotonic()+rules["max_seconds"]
    if live:
        if cfg.get("fast") and getattr(port.mouse,"auto_park",False) is True:
            port.mouse.move_event=True
        frame=port.settled()
    else:
        frame=port.screen.capture() if port.screen else port.frame
    state=Guide(cfg,port.samples,port.ocr,frame,menu_open=bool(cfg.get("recover")))
    title=cfg["target"]["item"]
    mode=tr("Search") if cfg.get("find_only") else tr("Build")
    chain=(via+" → " if via else "")+title
    log(tr("{} {} | column {} | {} gold").format(mode, chain, col + 1, state.gold))
    log(tr("Shop columns")+" | "+" / ".join(state.titles))
    from samples import LOCAL
    from vision import load_image
    if cfg.get("recover") and (LOCAL/cfg["recover"]/"parts.json").exists():
        cfg=dict(cfg,resume_parts=LOCAL/cfg["recover"])
        del cfg["recover"]
    pending=[]
    cycle_start=menu_start=None
    menus=[]
    def completed():
        nonlocal menu_start
        if live and cycle_start is not None and not recovering:
            elapsed=(time.perf_counter()-cycle_start)*1000
            if menus:
                lock=sum(ms for kind,ms in menus if kind=="lock")
                sales=sum(ms for kind,ms in menus if kind=="sell")
                log(tr("Timing | cycle {:.0f} ms | lock {:.0f} ms | sales {:.0f} ms").format(
                    elapsed,lock,sales))
        menu_start=None
        menus.clear()
        port.sale_deadline=float("inf")
        pending.clear()
        if cfg.get("diagnostic") and timings:
            log(tr("Average input and frame wait time in ms | ")+" | ".join(
                f"{name} {1000*sum(vals)/len(vals):.0f}" for name,vals in timings.items()))
        timings.clear()
    def start_cycle(view,index):
        nonlocal origin,active_col,recovering,cycle_start,recovery_frame
        cycle_start=time.perf_counter()
        if view.frame is not recovery_frame:
            recovering=False
        recovery_frame=None
        pending.clear()
        origin,active_col=view.frame,index
    recovering=bool(cfg.get("recover") or cfg.get("resume_parts"))
    origin,active_col=frame,col
    timings={}
    native_park=live and cfg.get("fast") and getattr(port.mouse,"auto_park",False) is True
    def reread(previous):
        if not live or previous is not getattr(port,"latest",None):
            return None
        if cfg.get("rapid") and hasattr(port.screen,"prefetch_present"):
            port.screen.prefetch_present()
        port.wait(.012 if cfg.get("rapid") else .025)
        return port.get_frame()
    state.cfg=dict(cfg,on_complete=completed,on_switch=log,on_start=start_cycle,native_park=native_park,
                   reread=reread if live and cfg.get("fast") else None)
    if cfg.get("recover"):
        folder=LOCAL/cfg["recover"]
        first=folder/"origin.png"
        initial=Guide(state.cfg,state.samples,state.ocr,load_image(first if first.exists() else folder/"origin.jpg"))
    else:
        initial=state
    # Do not retain a Guide in its own callback for the rest of a session.
    recovery_frame=initial.frame if recovering else None
    gen=collect(initial,col,maximum,via,rules["max_rolls"])
    try:
        if cfg.get("recover"):
            action=resume_decision(gen,state,cfg["recover"],pending if cfg.get("diagnostic") else None)
            recovering=False
            port.sale_deadline=min(port.deadline,time.monotonic()+rules["sale_seconds"])
            log(tr("Log and inventory verified. Duplicate purchases disabled."))
        else:
            action=next(gen)
        del state,initial
        if not live:
            return tr("Dry run | first action {} | price {}").format(action.action, action.price)
        while True:
            port.check()
            log(f"  {action.action}"+(tr(" for {}").format(action.price) if action.price else ""))
            kind=tr("menu") if action.button=="right" else tr("select") if action.menu_rect else tr("purchase")
            t=time.perf_counter()
            if action.button=="right" and action.source_rect:
                menu_start=t
            frame=step_frame(port,cfg,action,frame)
            captured=time.perf_counter()
            if action.menu_rect and menu_start is not None:
                # Include opening, locating, selecting and waiting for a stable
                # result. The overall cycle also includes the final checks.
                menu_kind="sell" if action.action.startswith(tr("Sell")+" /") else "lock"
                menus.append((menu_kind,1000*(captured-menu_start)))
                menu_start=None
            if action.button!="move":
                timings.setdefault(kind,[]).append(time.perf_counter()-t)
            if cfg.get("diagnostic"):
                pending.append((action,frame))
            action=gen.send(frame)
            if native_park and frame is not port.latest:
                frame=port.latest
                if pending:
                    pending[-1]=(pending[-1][0],frame)
            if cfg.get("diagnostic"):
                log(tr("    input {:.0f} ms | analysis {:.0f} ms").format(1000 * (captured - t), 1000 * (time.perf_counter() - captured)))
    except Stop:
        if pending and not recovering:
            save_pending(origin,active_col,pending,log)
        raise
    except StopIteration as end:
        report=end.value
        if report.get("found"):
            message=tr("FOUND | {} | column {} | gold {}").format(report['found'], report['column'], report['gold'])
            port.notify(message)
            return message
        for item in report["built"]:
            log(tr("Built {} | slot {} | gold {}").format(item['assembled'], item['slot'], item['gold']))
        from engine import key
        if report["built"] and key(report["built"][-1]["assembled"])==key(cfg["target"]["item"]):
            message=tr("FOUND AND BUILT | {} | slot {}").format(report['built'][-1]['assembled'], report['built'][-1]['slot'])
            port.notify(message)
            return message
        return tr("Stopped | rolls {} | gold {} | column {}").format(report.get('count', len(report['rolls'])), report['gold'], report['column'])
