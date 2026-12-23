"Midway of Madness Automation. Live input requires an explicit opt-in."
from i18n import tr
import argparse
import json
from datetime import datetime
from pathlib import Path
import sys
import time

import cv2

from driver import Live, Preview
from engine import read_config, run, validate
from single import run_column, missing_column
from ocr import ROOT, Stop, WindowsOCR
from samples import LOCAL, Samples
from vision import load_image


def args_for(argv):
    p=argparse.ArgumentParser(description=tr("Midway of Madness Automation • inspect or roll the shop"))
    commands=p.add_subparsers(dest="mode")
    commands.add_parser("target",help=tr("target and limits"))
    commands.add_parser("doctor",help=tr("check Windows OCR and calibration samples"))
    commands.add_parser("learn",help=tr("use two F8 captures to calibrate a free recipe without input"))
    commands.add_parser("capture",help=tr("press F8 to capture the visible game window without moving the mouse"))
    scan=commands.add_parser("scan",help=tr("dry run, waits for F8 unless --file is provided"))
    scan.add_argument("--dry-run",action="store_true",help=tr("explicit dry run, already the default for scan"))
    scan.add_argument("--file",type=Path)
    scan.add_argument("--native-frame",action="store_true",help=tr("use the screen profile for a raw Windows capture"))
    c=commands.add_parser("teach",help=tr("calibrate from a local screenshot"))
    c.add_argument("kind",choices=["layout","base","lock-menu","locked","sell-menu","recipe-slot","active","pending"])
    c.add_argument("file",type=Path)
    c.add_argument("--slot",type=int,choices=range(1,7))
    c.add_argument("--col",type=int,choices=(1,2,3))
    live=commands.add_parser("live",help=tr("game input only after F8"))
    live.add_argument("--continuous",action="store_true",help=tr("continue until match or stop, full refunds release budget"))
    live.add_argument("--recover",help=tr("local log of a confirmed unfinished roll"))
    live.add_argument("--diagnostic",action="store_true",help=tr("save a shop frame on error"))
    live.add_argument("--confirm",required=True,choices=["SOLO"])
    roll=commands.add_parser("roll",help=tr("roll with lock and refund from roll.json, preview unless --confirm SOLO is supplied"))
    activity=roll.add_mutually_exclusive_group()
    activity.add_argument("--confirm",choices=["SOLO"],help=tr("allow real clicks after F8"))
    activity.add_argument("--dry-run",action="store_true")
    roll.add_argument("--file",type=Path,help=tr("inspect a file without clicks"))
    for sub in (scan, live, roll):
        sub.add_argument("--any-effect", action="store_true",
                         help=tr("find any augment without changing the saved target"))
        sub.add_argument("--fast",action="store_true",help=tr("wait for two stable frames after a change"))
        sub.add_argument("--profile",help=tr("local calibration profile without extension"))
        sub.add_argument("--item",help=tr("temporary item for --any-effect"))
        sub.add_argument("--hero",help=tr("hero for --any-effect"))
        sub.add_argument("--manual-hero",action="store_true",help=tr("use the selected hero without reading the name on screen"))
        sub.add_argument("--approve",action="append",default=[],help=tr("approved augment ID, repeat for additional augments"))
        sub.add_argument("--approved-only",action="store_true",help=tr("require approval of every augment"))
        sub.add_argument("--filter-via",action="store_true",help=tr("apply approval to the prerequisite too"))
        sub.add_argument("--skip-negative",action="store_true",help=tr("skip offers with a red penalty bar"))
        sub.add_argument("--collect",action="store_true",help=tr("build the target after the optional --via item"))
        sub.add_argument("--find-only",action="store_true",help=tr("stop on a matching offer after refund"))
        sub.add_argument("--column",type=int,choices=(1,2,3),help=tr("starting column"))
        sub.add_argument("--switch-after",type=int,default=2,help=tr("switch after N repeats, 0 stops"))
        sub.add_argument("--skip-column",type=int,choices=(1,2,3),action="append",default=[])
        sub.add_argument("--max-recipe",type=int,help=tr("maximum scroll price for selected column"))
        sub.add_argument("--via",default="",help=tr("additional stop on a prerequisite"))
        for name in ("max-per-roll","max-gross","reserve","max-rolls"):
            sub.add_argument("--"+name,type=int)
    args=p.parse_args(argv)
    args.autoroll=args.mode=="roll"
    if args.autoroll:
        if args.collect:
            p.error(tr("roll sells temporary purchases and leaves the target in the shop. Use live --collect to build"))
        if args.confirm and args.file:
            p.error(tr("Input cannot be enabled for file inspection"))
        defaults=json.loads((ROOT/"roll.json").read_text(encoding="utf8"))
        for field in ("column","max_rolls","max_recipe","max_per_roll","max_gross","reserve"):
            if getattr(args,field) is None:
                setattr(args,field,defaults[field])
            if type(getattr(args,field)) is not int:
                p.error(tr("Limit or column must be an integer"))
        if args.column not in (1,2,3):
            p.error(tr("Column must be between 1 and 3"))
        args.profile=args.profile or defaults.get("profile")
        args.hero=args.hero or defaults["hero"]
        args.via=args.via or ("" if args.item else defaults.get("via",""))
        args.item=args.item or defaults["item"]
        args.any_effect=True
        args.fast=args.fast or defaults.get("fast",True)
        args.mode="live" if args.confirm=="SOLO" else "scan"
    if args.mode in ("scan","live") and args.max_recipe is None:
        args.max_recipe=0
    if args.mode in ("scan","live","roll") and (args.switch_after<0 or args.column in args.skip_column):
        p.error(tr("Check repeat threshold and excluded columns"))
    if getattr(args,"fast",False) and not args.column:
        p.error(tr("--fast requires --column"))
    if getattr(args,"max_recipe",0)<0:
        p.error(tr("--max-recipe cannot be negative"))
    if (getattr(args,"max_recipe",0) or getattr(args,"via","")) and not args.column:
        p.error(tr("--max-recipe and --via require --column"))
    if getattr(args,"continuous",False) and not (args.collect or args.find_only):
        p.error(tr("--continuous requires --collect or --find-only"))
    if getattr(args,"find_only",False) and (args.collect or args.via):
        p.error(tr("--find-only cannot be combined with --collect or --via"))
    if any(getattr(args,x,False) for x in ("collect","find_only","skip_negative")) and not (args.column and args.any_effect):
        p.error(tr("This mode requires --column and --any-effect"))
    if (getattr(args,"hero","") or getattr(args,"item","")) and not args.any_effect:
        p.error(tr("Temporary item or hero requires --any-effect"))
    if getattr(args,"manual_hero",False):
        if not (args.hero and args.item and args.column and (args.collect or args.find_only)):
            p.error(tr("Manual selection needs hero, item, column and find or build mode"))
        from launch_options import check_pool
        try:
            check_pool(args.hero,args.item,args.via)
        except ValueError as exc:
            p.error(str(exc))
    args.approval=None
    if getattr(args,"approve",None) or getattr(args,"approved_only",False) or getattr(args,"filter_via",False):
        if not args.manual_hero:
            p.error(tr("Augment filtering requires a manually selected hero and launcher mode"))
        from augments import Approval
        try:
            args.approval=Approval(args.hero,tuple(args.approve),args.approved_only,args.filter_via)
        except (ValueError,OSError) as exc:
            p.error(str(exc))
    return args


def main(argv=None):
    args=args_for(argv)
    if args.mode is None and not (ROOT/"tests"/"shop.png").is_file():
        args=args_for(["doctor"])
    cfg=read_config()
    if getattr(args,"any_effect",False):
        cfg["any_effect"]=True
    cfg["fast"]=getattr(args,"fast",False)
    cfg["continuous"]=getattr(args,"continuous",False)
    cfg["diagnostic"]=getattr(args,"diagnostic",False)
    cfg["find_only"]=getattr(args,"find_only",False)
    cfg["skip_negative"]=getattr(args,"skip_negative",False)
    if args.approval:
        cfg.update(approval=args.approval,approved_via=args.via)
    if cfg["skip_negative"] or args.approval:
        cfg["finish_refund"]=True
    if getattr(args,"column",None):
        cfg.update(switch_after=args.switch_after,blocked_columns=[i-1 for i in args.skip_column],refund_repeat=True)
    if getattr(args,"recover",None):
        if not args.recover.isalnum() or not (args.collect or args.find_only):
            raise Stop(tr("Recovery requires a log name and build mode"))
        cfg["recover"]=args.recover
    if args.autoroll:
        cfg.update(finish_refund=True,refund_repeat=True,autoroll=True)
    col=getattr(args,"column",None)
    profile=getattr(args,"profile",None)
    if getattr(args,"item",None):
        cfg["target"]["item"]=args.item
    if getattr(args,"hero",None):
        cfg["target"]["hero"]=args.hero
    if getattr(args,"manual_hero",False):
        cfg["manual_hero"]=args.hero
    if profile:
        import json
        if not profile.isalnum():
            raise Stop(tr("Check the profile name"))
        profile=LOCAL/(profile+".json")
        cfg["layout"]=json.loads(profile.read_text(encoding="utf8"))["layout"]
    for name in ("max_per_roll","max_gross","reserve","max_rolls"):
        value=getattr(args,name,None)
        if value is not None:
            cfg["limits"][name]=value
    validate(cfg)
    if args.mode=="target":
        from setup_ui import choose_target
        choose_target(cfg)
        return
    if args.mode=="teach":
        from setup_ui import calibrate
        calibrate(cfg,args)
        return
    sample=ROOT/"tests"/"shop.png"
    if args.mode is None:
        # A demonstration should still work after the user has calibrated another resolution.
        import json
        cfg["layout"]=json.loads((ROOT/"tests"/"base.json").read_text(encoding="utf8"))["layout"]
        samples=Samples(cfg["layout"],ROOT/"tests"/"base.json")
    else:
        samples=Samples(cfg["layout"],profile) if profile else Samples(cfg["layout"])
    if profile and "native" in samples.data and (not getattr(args,"file",None) or getattr(args,"native_frame",False)):
        # Separate camera calibration for the raw, uncompressed desktop.
        from samples import decode
        native=samples.data["native"]
        cfg["layout"]["hero"]=native["hero"]
        samples.icons[""]=decode(native["empty"])
        if cfg["fast"] and (args.collect or args.find_only) and native.get("menu_park"):
            cfg["layout"]["park"]=native["menu_park"]
    screen=ocr=port=None
    try:
        if args.mode=="learn":
            from desktop import Screen
            from setup_ui import learn_pair
            screen=Screen()
            pictures=[]
            for message in (tr("Prepare a free active recipe manually. Move the cursor away and press F8."),
                            tr("Take the recipe manually. After the column changes, move the cursor away and press F8 again.")):
                print(message,flush=True)
                screen.arm()
                time.sleep(.15)
                pic=screen.capture()
                samples.guard(pic)
                pictures.append(pic)
                print(tr("\u0007Frame accepted."),flush=True)
            screen.close()
            screen=None
            ocr=WindowsOCR()
            learn_pair(samples,ocr,*pictures)
            return
        if args.mode=="capture":
            from desktop import Screen
            screen=Screen()
            screen.arm()
            time.sleep(.12)
            frame=screen.capture()
            LOCAL.mkdir(exist_ok=True)
            name=LOCAL/datetime.now().strftime("shop-%Y%m%d-%H%M%S-%f.png")
            cv2.imencode(".png",frame)[1].tofile(name)
            print(tr("Saved window capture:"),name)
            return
        ocr=WindowsOCR()
        t=cfg["target"]
        if args.mode=="doctor":
            print(tr("Russian Dota 2 client required."))
        elif args.approval:
            mode=tr("approved only") if args.approval.only else tr("at least one")
            print(tr("Augments | {} / {} | selected {} | {}").format(t['hero'], t['item'], len(args.approval.ids), mode))
        elif cfg.get("any_effect"):
            print(tr("Target: {} / {} / any augment").format(t['hero'], t['item']))
        else:
            print(tr("Target: {} / {} / {} / {}").format(t['hero'], t['item'], t['ability'], t['effect']))
            print(tr("Checking labels:"), " + ".join(t["labels"]))
        if cfg["skip_negative"]:
            print(tr("Filter enabled | Skip offers with a red penalty bar"))
        missing=missing_column(samples) if col else samples.missing()
        if col:
            role=tr("build first") if args.collect else tr("additional stop")
            print(tr("Starting column {} | switch after {} repeats | max recipe price {} | {} {}").format(col, args.switch_after, args.max_recipe, role, args.via or '—'))
            if cfg["fast"]:
                print(tr("Fast mode | two-frame verification"))
        if args.mode=="doctor":
            print(tr("Windows OCR (ru, en-US) ready. Calibration:"),cfg["layout"]["size"])
            for label,items in (("--column",missing_column(samples)),(tr("General mode"),missing)):
                print(label,tr("| missing ")+", ".join(items) if items else tr("| samples ready"))
            return
        if args.autoroll:
            print(tr("Auto roll | lock first component → recipe → refund purchases"))
        if args.mode=="live" and missing:
            raise Stop(tr("Input disabled. Missing samples: ")+", ".join(missing))
        if args.mode is None or (args.mode=="scan" and args.file):
            file=sample if args.mode is None else args.file
            print(tr("DRY RUN • file"),file)
            port=Preview(cfg,samples,ocr,frame=load_image(file))
        else:
            from desktop import Screen
            screen=Screen()
            if args.mode=="live":
                print(tr("LIVE INPUT. Solo testing only. Press F12 or Esc to stop."))
                print(tr("Limits:"),cfg["limits"])
                if cfg.get("continuous"):
                    print(tr("Until built or stopped. No overall timer or roll limit. Full refunds restore the budget."))
            else:
                print(tr("DRY RUN • single frame without input"))
            screen.arm()
            if args.mode=="live":
                from desktop import Mouse
                port=Live(cfg,samples,ocr,screen,Mouse(screen))
            else:
                port=Preview(cfg,samples,ocr,screen=screen)
        if col and (args.collect or args.find_only):
            from single import run_collection
            msg=run_collection(port,cfg,col-1,args.max_recipe,args.via,live=args.mode=="live")
        elif col:
            msg=run_column(port,cfg,col-1,args.max_recipe,args.via,live=args.mode=="live")
        else:
            msg=run(port,cfg,live=args.mode=="live")
        if not msg.startswith(tr("FOUND")):
            print(msg)
        if missing and args.mode!="live":
            print(tr("Additional samples needed: ")+", ".join(missing))
    except Stop:
        if getattr(args,"diagnostic",False) and getattr(port,"latest",None) is not None:
            picture=port.latest
            try:
                samples.guard(picture)
                LOCAL.mkdir(exist_ok=True)
                cv2.imencode(".png",picture)[1].tofile(LOCAL/"stopped.png")
                print(tr("Last shop frame saved in local/stopped.png"))
            except (Stop,cv2.error,OSError):
                pass
        raise
    finally:
        if screen:
            screen.close()
        if ocr:
            ocr.close()


if __name__=="__main__":
    try:
        from provision import seed_profiles
        seed_profiles()
        main()
    except (Stop,KeyboardInterrupt,ValueError,KeyError,TypeError,OSError,cv2.error) as e:
        print(tr("STOP • {}\nNo more clicks. Check inventory and gold.").format(e or tr("interrupted")),file=sys.stderr)
        sys.exit(2)
