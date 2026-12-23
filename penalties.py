"""Read the separate curse footer in a single normalised shop offer."""
from i18n import tr
import cv2
import numpy as np
from ocr import Stop
from vision import card_bounds, card_pixels


def penalty_rows(strip,*,require_all=False):
    """One-based component indices. Unknown or clipped modifiers cannot pass as clean."""
    if strip.shape != (974,347,3):
        raise Stop(tr("Column calibration mismatch"))
    bad=[]
    unknown=[]
    for number,(y,end) in enumerate(card_bounds(strip),1):
        h=end-y
        if 74<=h<=87:
            continue  # Plain component. A red price is not a curse.
        block=card_pixels(strip,y,end)
        if h<175 or end>952:
            unknown.append(number)
            continue
        # The negative stat is below rarity. Crop out the component picture,
        # discount label, animated gear, price, and both vertical borders.
        b,g,r=cv2.split(block[-41:-12,18:274].astype(np.float32))
        belt=(r-g>20)&(r-b>16)&(r>44)&(g<.65*r)
        red=bool(belt.mean()>.54 and (belt.mean(1)>.43).sum()>=21)
        ib,ig,ir=cv2.split(block[-45:-8,280:332].astype(np.float32))
        jewel=((ir-ig>42)&(ir-ib>28)&(ir>70)&(ig<.65*ir)).sum()
        # Unaffordable components can be shaded. Require both a continuous
        # maroon footer and the separate red gem before rejecting a dim row.
        shaded=(r-g>17)&(r-b>14)&(r>32)&(g<.63*r)
        if jewel>=100 and shaded.mean()>.62 and (shaded.mean(1)>.5).sum()>=22:
            bad.append(number)
            continue
        # A standalone "Жуткая" modifier puts the red gem in the body
        # and the red rarity ribbon underneath, without a second footer.
        cb,cg,cr=cv2.split(block[82:148,20:245].astype(np.float32))
        standalone=((cr-cg>20)&(cr-cb>14)&(cg<.68*cr)).mean()>.44
        if red and (jewel>=65 or standalone):
            bad.append(number)
            continue
        # The coloured rarity ribbon is the last row of an unpenalised
        # modifier. A minus in the ability description can be beneficial.
        blue,green,red_level=np.median(np.stack([b,g,r]),axis=(1,2))
        ribbon=(green>max(red_level,blue)+7 or blue>green+7 or
                (red_level>blue+13 and green>blue+9 and green>=red_level*.68))
        if red or standalone or jewel>=65 or belt.mean()>.18 or not ribbon:
            unknown.append(number)
    if unknown and (require_all or not bad):
        raise Stop(tr("Augment bar partly hidden on component ")+", ".join(map(str,unknown)))
    return tuple(bad)


def rejected(view,index,*,announce=False):
    if not view.cfg.get("skip_negative"):
        return False
    try:
        rows=penalty_rows(view.cols[index])
    except Stop as exc:
        raise Stop(tr("Column {}, {} • {}").format(index + 1, view.titles[index], exc)) from exc
    if rows and announce:
        log=view.cfg.get("on_switch")
        if log:
            log(tr("Skip | {} | column {} | penalty on component ").format(view.titles[index], index + 1)
                +", ".join(map(str,rows)))
    return bool(rows)
