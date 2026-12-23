"""Bind stock HUD controls once, before any input. Never rewrite a user profile."""
import json
from copy import deepcopy

from i18n import tr
from ocr import ROOT, Stop
from samples import check_layout, decode, matches_anchor


def bind_shop(cfg,samples,frame,selected,ocr):
    """Select a single 3/4-column geometry and keep it pinned for the session."""
    layout=deepcopy(cfg["layout"])
    en=cfg.get("client")=="en"
    stock=(layout["size"]==[2560,1440] and layout["shop"]==[347,258,71,320] and
           layout["close"]==[2065,109,53,52] and
           layout["columns"]==[[499+403*j,153,347,974] for j in range(3)])
    if not stock:
        if en:
            raise Stop(tr("English controls require the stock 2560 × 1440 profile."))
        samples.guard(frame)
    else:
        if frame.shape[:2]!=(1440,2560):
            raise Stop(tr("Window size changed. Recalibrate the shop"))
        controls=json.loads((ROOT/"calibration/controls.json").read_text(encoding="utf8"))
        sign=decode(controls["shop"]) if en else samples.anchors["shop"]
        close=samples.anchors["close"]
        # Widening the shop moves both edges out by half a column.
        variants=[(3,347,2065,499),(4,146,2267,298)]
        hits=[(n,x,z,left) for n,x,z,left in variants
              if matches_anchor(frame,(x,258,71,320),sign) and matches_anchor(frame,(z,109,53,52),close)]
        if len(hits)!=1:
            raise Stop(tr("Check the shop language, window size and visible shop borders."))
        count,x,z,left=hits[0]
        layout["columns"]=[[left+403*j,153,347,974] for j in range(count)]
        layout["shop"][0]=x
        layout["close"][0]=z
        if count==4:
            layout["park"]=[2042,832]
        if en:
            from english_shop import _layout
            measured=_layout(frame,ocr)
            if len(measured)!=count or any(abs(a-b)>2 for pair in zip(measured,layout["columns"])
                                          for a,b in zip(*pair)):
                raise Stop(tr("Unclear English column spacing."))
            layout["money"]=[1014,1164,177,42]
            samples.anchors["shop"]=sign
            samples.data["menus"]=controls["menus"]
            samples.data["unlock"]=controls["unlock"]
        # The frame of the six slots remains visible with a menu open.
        # Its position depends on the HUD, not on the hero selected in the UI.
        edge=decode(controls["edge"])
        positions=[(border,slot) for border,slot in ((1470,1477),(1488,1494))
                   if matches_anchor(frame,(border,1247,7,135),edge)]
        if len(positions)!=1:
            raise Stop(tr("Inventory position unconfirmed."))
        border,slot=positions[0]
        layout["inventory"][0]=layout["backpack"][0]=slot
        samples.hud_edge=((border,1247,7,135),edge)
    if not 1<=selected<=len(layout["columns"]):
        raise Stop(tr("Column {} is not visible. Choose a different starting column.").format(selected))
    check_layout(layout)
    samples.layout=cfg["layout"]=layout
    samples.guard(frame)
