"""Offline calibration windows. They have no game input methods."""
from i18n import tr
import tkinter as tk
from tkinter import ttk, messagebox
import cv2
from PIL import Image, ImageTk
from engine import validate
from samples import Samples, settings_save, check_layout
from ocr import Stop
from vision import column, crop, inventory_boxes, load_image, names_only, read_gold


def choose_target(cfg):
    root=tk.Tk()
    root.title(tr("Midway  •  Search target"))
    root.resizable(False,False)
    box=ttk.Frame(root,padding=18)
    box.pack(fill="both",expand=True)
    t=cfg["target"]
    heroes=cfg["choices"]["heroes"]
    fields={}
    def field(row,k,title,values,default):
        ttk.Label(box,text=title).grid(row=row,column=0,padx=(0,16),pady=5,sticky="w")
        w=ttk.Combobox(box,values=values,width=60)
        w.set(default)
        w.grid(row=row,column=1,sticky="ew",pady=5)
        fields[k]=w
    field(0,"item",tr("Shop header item"),cfg["choices"]["items"],t["item"])
    field(1,"hero",tr("Hero"),list(heroes),t["hero"])
    field(2,"ability",tr("Ability"),list(heroes.get(t["hero"],{})),t["ability"])
    field(3,"effect",tr("Catalog effect"),heroes.get(t["hero"],{}).get(t["ability"],[]),t["effect"])
    field(4,"labels",tr("In-game labels"),[]," ; ".join(t["labels"]))
    ttk.Label(box,text=tr("Enter custom labels as needed. Separate stats with a semicolon.\nUse the exact shop wording without numbers or plus signs.\nSeparate alternative spellings of one label with |."),
              foreground="#365274").grid(row=5,columnspan=2,pady=(6,15),sticky="w")
    for row,(k,title) in enumerate([("max_rolls",tr("Roll limit")),("reserve",tr("Gold to keep")),
                 ("max_per_roll",tr("Per-roll budget")),("max_gross",tr("Gross budget"))],6):
        field(row,k,title,[],cfg["limits"][k])
    def get(k):
        return fields[k].get().strip()
    def variant(event=None):
        path="/".join(map(get,("hero","ability","effect")))
        labels=cfg["effect_labels"].get(path, get("effect").split(" & "))
        fields["labels"].set(" ; ".join(labels))
    def skill(event=None):
        effects=heroes.get(get("hero"),{}).get(get("ability"),[])
        fields["effect"].configure(values=effects)
        fields["effect"].set(effects[0] if effects else "")
        variant()
    def hero(event=None):
        names=list(heroes.get(get("hero"),{}))
        fields["ability"].configure(values=names)
        fields["ability"].set(names[0] if names else "")
        skill()
    for k,fn in (("hero",hero),("ability",skill),("effect",variant)):
        fields[k].bind("<<ComboboxSelected>>",fn)
    def save():
        try:
            for f in ("hero","item","ability","effect"):
                t[f]=get(f)
            t["labels"]=[s.strip() for s in get("labels").split(";")]
            for k in ("max_rolls","reserve","max_per_roll","max_gross"):
                cfg["limits"][k]=int(get(k))
            path="/".join(map(get,("hero","ability","effect")))
            validate(cfg)
            cfg["effect_labels"][path]=t["labels"]
            settings_save(cfg)
            root.destroy()
        except (Stop,ValueError,OSError) as e:
            messagebox.showerror(tr("Could not save"),str(e),parent=root)
    ttk.Button(box,text=tr("Save without starting"),command=save).grid(row=10,column=1,sticky="e",pady=(16,0))
    root.mainloop()


def select(img,caption, *,single=False):
    """Select a rectangle on an offline picture. Cancellation never writes partial samples."""
    root=tk.Tk()
    root.title(tr("Shop calibration"))
    w,h=img.shape[1],img.shape[0]
    scale=min((root.winfo_screenwidth()-120)/w,(root.winfo_screenheight()-210)/h,6)
    photo=ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img,cv2.COLOR_BGR2RGB))
                             .resize((round(w*scale),round(h*scale))))
    ttk.Label(root,text=caption,wraplength=760,font=("Segoe UI",11,"bold")).pack(padx=10,pady=6)
    ttk.Label(root,text=tr("Drag to select. Enter accepts. Esc cancels.")).pack()
    view=tk.Canvas(root,width=photo.width(),height=photo.height(),highlightthickness=0,cursor="cross")
    view.pack(padx=8,pady=8)
    view.create_image(0,0,image=photo,anchor="nw")
    result=[]
    origin=[]
    def drag(e):
        if not origin:
            return
        x,y=origin
        view.delete("pick")
        x1,y1=round(x/scale),round(y/scale)
        if single:
            view.create_oval(x-4,y-4,x+4,y+4,outline="#ffcc25",width=2,tags="pick")
            result[:]=[x1,y1]
        else:
            view.create_rectangle(x,y,e.x,e.y,outline="#ffe248",width=2,tags="pick")
            x2,y2=max(0,min(w,round(e.x/scale))),max(0,min(h,round(e.y/scale)))
            result[:]=[min(x1,x2),min(y1,y2),abs(x1-x2),abs(y1-y2)]
    def begin(e):
        origin[:]=[e.x,e.y]
        drag(e)
    def cancel(*_):
        result.clear()
        root.destroy()
    view.bind("<Button-1>",begin)
    view.bind("<B1-Motion>",drag)
    root.bind("<Return>",lambda _:root.destroy())
    root.bind("<Escape>",cancel)
    root.protocol("WM_DELETE_WINDOW",cancel)
    root.mainloop()
    if not result or (not single and min(result[2:])<3):
        raise Stop(tr("Selection canceled"))
    return result


def learn_pair(samples,ocr,before,after):
    """Match the only new inventory slot to the only changed column. No click path."""
    from driver import steady
    from engine import key
    layout=samples.layout
    samples.guard(before)
    samples.guard(after)
    hero,names=names_only(before,layout,ocr)
    new_hero,new_names=names_only(after,layout,ocr)
    if (not key(hero) or key(hero)!=key(new_hero) or
            read_gold(before,layout,ocr)!=read_gold(after,layout,ocr)):
        raise Stop(tr("Hero or gold changed. Samples were not saved"))
    changed=[i for i,(a,b) in enumerate(zip(names,new_names)) if key(a)!=key(b)]
    slots=[i for i,r in enumerate(inventory_boxes(layout)) if not steady(crop(before,r),crop(after,r))]
    from recipes import bag_slots
    from vision import pixel_error
    from samples import encode
    old_bag,new_bag=bag_slots(before,layout),bag_slots(after,layout)
    bag_changes=[j for j in range(3) if not steady(old_bag[j],new_bag[j])]
    if len(changed)!=1 or len(slots)+len(bag_changes)!=1 or not all(key(n) for n in names+new_names):
        raise Stop(tr("Exactly one column and one slot must change"))
    i,pos=changed[0],(slots or bag_changes)[0]
    if slots:
        if samples.slots(before)[pos]!="" or samples.slots(after)[pos] in ("","?"):
            raise Stop(tr("No new item in the empty slot"))
    else:
        if (old_bag[pos][5:-5,6:-6].std()>18 or pixel_error(old_bag[pos],new_bag[pos])<12
                or new_bag[pos][5:-5,6:-6].std()<10):
            raise Stop(tr("Empty slot and new backpack scroll unconfirmed"))
    strip=column(before,layout,i)
    rect=select(strip,tr("Column {}, {}. Select the active recipe row with its scroll, zero price and coins").format(i + 1, names[i]))
    price=select(crop(strip,rect),tr("Select the full price area with room for more digits, excluding coins and scroll"))
    samples.teach_recipe(strip,True,rect,price)
    samples.recipe(strip,True,298)
    if slots:
        samples.teach_slot(after,pos,"recipe")
    else:
        from column_roll import scroll_match
        if scroll_match(new_bag[pos],strip,rect,0)<.64:
            raise Stop(tr("Scroll image differs from the sample"))
        samples.data["bag"]={"empty":encode(old_bag[pos]),"recipe":encode(new_bag[pos])}
    samples.save()
    print(tr("Recipe saved. Column {}: {} → {}, slot {}. No automatic start.").format(i + 1, names[i], new_names[i], pos + 1))


def calibrate(cfg,args):
    image=load_image(args.file)
    layout=cfg["layout"]
    if args.kind=="layout":
        layout["size"]=[image.shape[1],image.shape[0]]
        layout["columns"]=[select(image,tr("Column {}. Select the full card width from the header to the bottom of the column, excluding the reroll button.").format(i)) for i in range(1,args.columns+1)]
        for name,label in [("shop",tr("Vertical shop label")),
                           ("close",tr("Close button at the top right of the shop")),
                           ("hero",tr("Hero name over portrait with room for longer names")),
                           ("money",tr("Coins and full balance at the bottom of the shop")),
                           ("wallet",tr("Coins and full balance at the bottom right of the HUD")),
                           ("inventory",tr("Six inventory slots together, excluding borders and backpack")),
                           ("backpack",tr("Three backpack slots"))]:
            layout[name]=select(image,label)
        layout["park"]=select(image,tr("A point away from cards and tooltips"),single=True)
        check_layout(layout)
        settings_save(cfg)
        return
    if [image.shape[1],image.shape[0]]!=layout["size"]:
        raise Stop(tr("First calibrate layout for the game window size"))
    s=Samples(layout,reset=args.kind=="base")
    if args.kind!="base":
        s.guard(image)
    k=args.kind
    if k in ("base","locked","recipe-slot","lock-menu","sell-menu"):
        if not args.slot:
            raise Stop(tr("Provide --slot 1..6"))
        pos=args.slot-1
        icon=crop(image,inventory_boxes(layout)[pos])
        if k=="base":
            s.base(image,pos)
            s.guard(image)
        elif k=="recipe-slot":
            if s.identify(icon) in ("","?"):
                raise Stop(tr("Recipe not visible in this slot"))
            s.teach_slot(image,pos,"recipe")
        elif k=="locked":
            s.teach_lock(image,pos,select(icon,tr("Only the visible lock icon in the slot")))
        else:
            action=k.split("-")[0]
            label=tr("Lock combining") if action=="lock" else tr("Sell")
            rect=select(image,tr("Select only the row “")+label+tr("” with a small margin, excluding prices and adjacent actions"))
            s.teach_menu(image,pos,action,rect)
    elif k in ("active","pending"):
        if not args.col or args.col>len(layout["columns"]):
            raise Stop(tr("Choose a visible column."))
        strip=column(image,layout,args.col-1)
        rect=select(strip,tr("Free recipe row with scroll and coins, excluding adjacent cards"))
        price=select(crop(strip,rect),tr("Full price area with room for more digits, excluding coins and scroll"))
        s.teach_recipe(strip,k=="active",rect,price)
    s.save()
    print(tr("Saved."), tr("Still needed: ")+", ".join(s.missing()) if s.missing() else tr("Base samples ready."))
