"""A local Tk front end for the screen-only shop worker. Starts idle."""
import os
import i18n
from i18n import tr
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from launch_options import (ROOT,LOCAL,LIMITS,catalog,command,preferences,save,suggested_via,
                            normal,item_name,filtered,artwork,KINDS,hero_items,compatible)
from ui_theme import BG,CARD,INPUT,EDGE,INK,MUTED,GOLD,GREEN,RED,FONT,button,label
from gallery import Illustrations, ItemGallery, QuickSearch
from augments import Approval, effects_for, read_pools, save_pool
from augment_ui import AugmentPicker, draw_icon

COLUMNS=("Column 1","Column 2","Column 3","Column 4")
APP_ID="Balagan.Shop.Launcher"
APP_ICON=ROOT/"assets"/"balagan.ico"


def taskbar_identity():
    """Give this Python process its own taskbar group before creating any Tk window."""
    if sys.platform!="win32":
        return False
    import ctypes
    try:
        set_id=ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
        set_id.argtypes=[ctypes.c_wchar_p]
        set_id.restype=ctypes.c_long
        return set_id(APP_ID)==0
    except (AttributeError,OSError):
        return False


def window_icon(root):
    if sys.platform=="win32" and APP_ICON.is_file():
        try:
            # Native ICO includes separate small and large icons and scaling variants.
            root.iconbitmap(default=str(APP_ICON))
            root.iconbitmap(str(APP_ICON))
            return
        except tk.TclError:
            pass
    try:
        root.shop_icon=tk.PhotoImage(master=root,file=str(APP_ICON.with_suffix(".png")))
        root.iconphoto(True,root.shop_icon)
    except tk.TclError:
        pass


def combo(parent,var,items,*,readonly=False):
    return ttk.Combobox(parent,textvariable=var,values=items,state="readonly" if readonly else "normal",
                        height=10,width=16,font=(FONT,11),style="Shop.TCombobox")


def checkbox(parent,var,text):
    return tk.Checkbutton(parent,text=text,variable=var,font=(FONT,11,"bold"),bg=parent["bg"],
                          activebackground=parent["bg"],fg=INK,activeforeground=GOLD,
                          selectcolor=INPUT,disabledforeground=MUTED,highlightthickness=0,
                          anchor="w",padx=0,bd=0,cursor="hand2")


def emblem(parent):
    c=tk.Canvas(parent,bg=BG,width=48,height=52,highlightthickness=0)
    c.create_polygon(24,1,46,25,24,50,2,25,outline=GOLD,fill="#392d27",width=1)
    c.create_polygon(24,8,39,25,24,43,9,25,outline="#a08057",fill=BG,width=1)
    c.create_polygon(14,21,21,24,24,15,27,24,34,21,30,30,18,30,fill=GOLD)
    c.create_line(20,33,28,33,fill=GOLD,width=2)
    return c


class Launcher:
    def __init__(self,root,draft=None):
        self.next_language=None
        self.columns=tuple(map(tr,COLUMNS))
        self.root=root
        root.title(tr("Midway of Madness Automation"))
        window_icon(root)
        root.configure(bg=BG)
        root.resizable(True,False)
        root.minsize(615,1)
        root.option_add("*TCombobox*Listbox.font",(FONT,11))
        root.option_add("*TCombobox*Listbox.background",INPUT)
        root.option_add("*TCombobox*Listbox.foreground",INK)
        root.option_add("*TCombobox*Listbox.selectBackground",GOLD)
        root.option_add("*TCombobox*Listbox.selectForeground",BG)
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("Shop.TCombobox",padding=(10,8),foreground=INK,fieldbackground=INPUT,
                        background=INPUT,arrowcolor=GOLD,arrowsize=15,bordercolor=EDGE,
                        selectbackground=INPUT,selectforeground=INK,insertcolor=INK,
                        lightcolor=INPUT,darkcolor=INPUT)
        style.map("Shop.TCombobox",fieldbackground=[("readonly",INPUT),("disabled",CARD)],
                  foreground=[("readonly",INK),("disabled",MUTED)],bordercolor=[("focus",GOLD)],
                  background=[("active",EDGE)],selectbackground=[("readonly",INPUT)])
        self.all_items,self.heroes=catalog()
        self.art=Illustrations(root)
        self.data=compatible(preferences()) if draft is None else draft
        self.items=hero_items(self.data["hero"])
        self.approvals=read_pools()
        self.proc=None
        self.output=queue.Queue()
        self.closing=False
        self.vars={name:(tk.BooleanVar(root,value=v) if type(v) is bool else tk.StringVar(root,value=v))
                   for name,v in self.data.items() if name!="column"}
        self.column=tk.StringVar(root,value=self.columns[self.data["column"]-1])
        self.last_item=self.data["item"]
        outer=tk.Frame(root,bg=BG,padx=24,pady=19)
        outer.pack(fill="both",expand=True)
        top=tk.Frame(outer,bg=BG)
        top.pack(fill="x",pady=(0,16))
        emblem(top).pack(side="left",padx=(0,13))
        title=tk.Frame(top,bg=BG)
        title.pack(side="left")
        label(title,tr("Midway of Madness Automation"),15,bold=True).pack(anchor="w")
        label(title,"DOTA 2    /    "+tr("Shop assistant")+"    /    1.1.0 Beta 3",9,fg=GOLD,bold=True).pack(anchor="w")
        self.language_var=tk.StringVar(root,value=i18n.LANGUAGES[i18n.language])
        self.language_box=combo(top,self.language_var,tuple(i18n.LANGUAGES.values()),readonly=True)
        self.language_box.configure(width=9)
        self.language_box.pack(side="right",padx=(10,0))
        self.language_box.bind("<<ComboboxSelected>>",self.switch_language)
        self.status=label(top,tr("●  Ready"),10,fg=GREEN,bold=True)
        self.status.pack(side="right")
        box=tk.Frame(outer,bg=CARD,padx=18,pady=16,highlightthickness=1,highlightbackground=EDGE)
        box.pack(fill="x")
        pair=tk.Frame(box,bg=CARD)
        pair.pack(fill="x",pady=(0,14))
        pair.columnconfigure(0,weight=1)
        label(pair,tr("Hero  •  manual selection"),fg=MUTED).grid(row=0,column=0,sticky="w")
        label(pair,tr("Starting column"),fg=MUTED).grid(row=0,column=1,sticky="w",padx=(7,0))
        label(pair,tr("Dota 2 language"),fg=MUTED).grid(row=0,column=2,sticky="w",padx=(14,0))
        self.clients={"ru":tr("Russian"),"en":tr("English")}
        self.client_var=tk.StringVar(root,value=self.clients[self.vars["client"].get()])
        self.client_box=combo(pair,self.client_var,tuple(self.clients.values()),readonly=True)
        self.client_box.configure(width=13)
        self.client_box.grid(row=1,column=2,sticky="ew",padx=(14,0),pady=(5,0))
        self.client_box.bind("<<ComboboxSelected>>",self.switch_client)
        hero_row=tk.Frame(pair,bg=CARD)
        hero_row.grid(row=1,column=0,sticky="ew",padx=(0,7),pady=(5,0))
        self.portrait=label(hero_row,"",fg=MUTED)
        self.portrait.pack(side="left",padx=(0,7))
        self.hero=combo(hero_row,self.vars["hero"],self.heroes,readonly=True)
        self.hero.pack(side="left",fill="x",expand=True)
        self.vars["hero"].trace_add("write",self.on_hero)
        self.art.preview(self.portrait,self.vars["hero"].get(),"heroes",(64,36))
        self.col=combo(pair,self.column,self.columns,readonly=True)
        self.col.configure(width=11)
        self.col.grid(row=1,column=1,sticky="ew",padx=(7,0),pady=(5,0))
        line=tk.Frame(box,bg=CARD)
        line.pack(fill="x")
        label(line,tr("Find an item"),12,bold=True).pack(side="left")
        self.item_count=label(line,tr("{} items").format(len(self.items)),9,fg=MUTED)
        self.item_count.pack(side="right")
        target=tk.Frame(box,bg=CARD)
        target.pack(fill="x",pady=(7,14))
        self.picture=self.icon_button(target,"item")
        self.picture.pack(side="left",padx=(0,10))
        self.gallery_button=button(target,tr("Catalog"),self.gallery,small=True)
        self.gallery_button.pack(side="right",padx=(10,0))
        self.search=QuickSearch(target,root,self.vars["item"],self.items,self.art)
        self.item=self.search.entry
        self.vars["item"].trace_add("write",self.on_item)
        self.on_item()
        filters=tk.Frame(box,bg=CARD)
        filters.pack(fill="x",pady=(0,10))
        self.choose_effects=button(filters,tr("Augments"),self.effect_picker,small=True)
        self.choose_effects.pack(side="right")
        self.effect_summary=tk.Canvas(filters,bg=CARD,bd=0,height=38,width=1,highlightthickness=0,cursor="hand2")
        self.effect_summary.pack(side="left",fill="x",expand=True,padx=(0,6))
        self.effect_summary.bind("<Button-1>",lambda _:self.effect_picker())
        self.show_effects()
        self.penalty=checkbox(box,self.vars["skip_negative"],tr("Skip items with penalties"))
        self.penalty.pack(fill="x")
        self.filter_note=label(box,"",10,fg=MUTED,wraplength=510,justify="left")
        self.filter_note.pack(fill="x",padx=(22,0),pady=(2,0))
        self.vars["skip_negative"].trace_add("write",self.describe_filter)
        self.describe_filter()
        tk.Frame(box,bg=EDGE,height=1).pack(fill="x",pady=(12,0))
        modes=tk.Frame(box,bg=CARD)
        modes.pack(fill="x",pady=(11,0))
        self.collect=checkbox(modes,self.vars["collect"],tr("Buy and assemble matches"))
        self.collect.pack(side="left")
        self.rapid=checkbox(modes,self.vars["rapid"],tr("Quick clicks"))
        self.rapid.pack(side="right",padx=(12,0))
        backend=tk.Frame(box,bg=CARD)
        backend.pack(fill="x",pady=(5,0))
        self.gpu=checkbox(backend,self.vars["gpu"],tr("GPU capture (DXGI)"))
        self.gpu.pack(side="left")
        label(backend,tr("Automatic fallback to MSS"),9,fg=MUTED).pack(side="right")
        self.chain=tk.Frame(box,bg=CARD)
        label(self.chain,tr("Build first"),fg=MUTED).pack(side="left",padx=(22,10))
        self.via_picture=self.icon_button(self.chain,"via")
        self.via_picture.pack(side="left",padx=(0,8))
        self.vars["via"].trace_add("write",self.on_via)
        self.on_via()
        self.via=combo(self.chain,self.vars["via"],["",*self.items],readonly=True)
        self.via.pack(side="right",fill="x",expand=True)
        self.mode_note=label(box,"",10,fg=MUTED)
        self.mode_note.pack(fill="x",padx=(22,0),pady=(2,0))
        self.vars["collect"].trace_add("write",self.show_chain)
        self.show_chain()
        middle=tk.Frame(outer,bg=BG)
        middle.pack(fill="x",pady=(12,10))
        self.details=label(middle,"",10,fg=MUTED)
        self.details.pack(side="left")
        self.options=button(middle,tr("Limits"),self.limits,small=True)
        self.options.pack(side="right")
        self.show_budget()
        console=tk.Frame(outer,bg="#0a0d15",padx=12,pady=10)
        console.pack(fill="x")
        self.log=tk.Text(console,background="#0a0d15",foreground=MUTED,relief="flat",
                         height=4,width=58,wrap="word",font=(FONT,10),state="disabled",
                         cursor="arrow",highlightthickness=0,padx=0,pady=0)
        self.log.pack(fill="both",expand=True)
        self.log.tag_configure("gold",foreground=GOLD)
        self.log.tag_configure("green",foreground=GREEN)
        self.log.tag_configure("red",foreground=RED)
        self.write(self.instructions())
        self.write(tr("Select your hero manually. The launcher does not read the hero name."),"gold")
        actions=tk.Frame(outer,bg=BG)
        actions.pack(fill="x",pady=(16,10))
        actions.columnconfigure((0,1,2),weight=1,uniform="buttons")
        self.preview=button(actions,tr("Dry Run"),lambda:self.start(False))
        self.live=button(actions,tr("Start"),lambda:self.start(True),primary=True)
        self.image_button=button(middle,tr("Open Image"),self.open_image,small=True)
        self.stop_button=button(actions,tr("Stop"),self.stop)
        self.preview.grid(row=0,column=0,sticky="ew",padx=(0,6))
        self.live.grid(row=0,column=1,sticky="ew",padx=6)
        self.image_button.pack(side="right",padx=(8,6))
        self.stop_button.grid(row=0,column=2,sticky="ew",padx=(6,0))
        self.stop_button.configure(state="disabled")
        label(outer,tr("F8  —  start in the shop       •       F12 or Esc  —  stop"),10,fg=MUTED).pack()
        self.controls=[self.item,self.search.clear_button,self.picture,self.gallery_button,self.via_picture,self.live,self.preview,self.options,self.hero,self.col,self.penalty,self.collect,self.rapid,self.gpu,self.via]
        self.controls.extend([self.choose_effects,self.language_box,self.client_box,self.image_button])
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.bind("<Escape>",lambda e:self.stop())
        self.poll_id=root.after(80,self.poll)
        root.update_idletasks()
        width=max(640,root.winfo_reqwidth())
        height=root.winfo_reqheight()
        root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}+{max(0,(root.winfo_screenheight()-height)//2)}")
        root.minsize(width,1)
        self.sync_actions()
        self.hero.focus_set()

    def instructions(self):
        return tr("Dry run reads the shop. Start enables clicks after you press F8.")

    def switch_client(self,event=None):
        if self.proc is not None:
            self.client_var.set(self.clients[self.vars["client"].get()])
            return
        self.vars["client"].set(next(k for k,v in self.clients.items() if v==self.client_var.get()))
        self.show_chain()
        self.show_budget()
        self.status.config(text=tr("●  Ready"),fg=GREEN)
        self.write(self.instructions(),"gold")

    def open_image(self):
        if self.proc is not None:
            return
        path=filedialog.askopenfilename(parent=self.root,title=tr("Open Image"),
                filetypes=[(tr("Shop screenshots"),"*.png *.jpg *.jpeg *.webp")])
        if path:
            self.start(False,path)

    def switch_language(self,event=None):
        code=next((k for k,v in i18n.LANGUAGES.items() if v==self.language_var.get()),None)
        if self.proc is not None or not code or code==i18n.language:
            self.language_var.set(i18n.LANGUAGES[i18n.language])
            return
        try:
            i18n.save_language(code)
        except OSError as error:
            self.language_var.set(i18n.LANGUAGES[i18n.language])
            messagebox.showerror(tr("Cannot save language"),str(error),parent=self.root)
            return
        # Recreate only the UI. Preserve the unsaved item text, limits and physical column.
        self.next_language=(code,self.values())
        self.root.after_cancel(self.poll_id)
        self.root.destroy()

    def show_chain(self,*args):
        if self.vars["collect"].get():
            self.chain.pack(fill="x",pady=(9,0))
            self.mode_note.config(text=tr("Leave this field empty to skip the prerequisite."))
        else:
            self.chain.pack_forget()
            self.mode_note.config(text=tr("A match stops the search and stays in the shop."))
        self.sync_actions()
        if hasattr(self,"details"):
            self.root.update_idletasks()
            self.root.geometry(f"{self.root.winfo_width()}x{self.root.winfo_reqheight()}")

    def describe_filter(self,*args):
        self.filter_note.config(text=(tr("A red penalty on any component rules out the entire offer.")
                               if self.vars["skip_negative"].get() else tr("Penalties allowed. The augment filter still applies.")))

    def approval(self):
        hero=self.vars["hero"].get()
        return self.approvals.get(hero) or Approval(hero)

    def show_effects(self):
        pool=self.approval()
        c=self.effect_summary
        c.delete("all")
        chosen=pool.selected
        preview=chosen or list({e.ability:e for e in effects_for(pool.hero).values()}.values())
        count=min(4,len(preview))
        for i,effect in enumerate(preview[:count]):
            draw_icon(c,self.art,effect,36*i,4,28,show_badge=bool(chosen))
        text=((tr("Approved only") if pool.only else tr("Any approved"))+"  ·  "+str(len(chosen))
              if chosen else tr("Any augment"))
        c.create_text(count*36+8,19,text=text,font=(FONT,10,"bold"),anchor="w",fill=GREEN if chosen else MUTED)

    def effect_picker(self):
        if self.proc is not None:
            return
        self.search.hide()
        AugmentPicker(self.root,self.art,self.approval(),self.set_effects).show()

    def set_effects(self,selection):
        if selection.hero!=self.vars["hero"].get() or self.proc is not None:
            raise ValueError(tr("The hero or launcher state changed."))
        save_pool(selection)
        self.approvals[selection.hero]=selection
        self.show_effects()
        self.write(tr("{}  •  Selected augments — {}.").format(selection.hero, len(selection.ids)) if selection.ids
                   else tr("{}  •  Augment filter off.").format(selection.hero),"green")

    def icon_button(self,parent,field):
        return tk.Button(parent,command=lambda:self.gallery(field),relief="flat",bd=0,
                         highlightthickness=0,bg=INPUT,fg=GOLD,activebackground=EDGE,
                         activeforeground=GOLD,font=(FONT,10),padx=0,pady=0,cursor="hand2")

    def gallery(self,field="item"):
        if self.proc is not None:
            return
        self.search.hide()
        var=self.vars[field]
        picker=ItemGallery(self.root,self.art,self.items,self.vars["hero"].get(),
                           var.get(),var.set,title=tr("Target item") if field=="item" else tr("Build first"))
        picker.show()

    def on_hero(self,*args):
        hero=self.vars["hero"].get()
        self.art.preview(self.portrait,hero,"heroes",(64,36))
        self.show_effects()
        previous=self.items
        self.items=hero_items(hero)
        self.search.hide()
        self.search.items=self.items
        self.via.configure(values=["",*self.items])
        old=self.vars["item"].get()
        selected=item_name(old,self.all_items)
        if selected not in self.items:
            self.vars["item"].set("")
            self.vars["via"].set("")
        else:
            if selected not in previous:
                self.last_item=""
            if self.vars["via"].get() not in self.items:
                self.vars["via"].set("")
            self.on_item()
        self.search.hide()
        if hasattr(self,"log"):
            if not self.items:
                self.write(tr("Could not load the item pool for ")+hero+tr(". Start disabled."),"red")
            elif old and selected not in self.items:
                self.write(tr("{}  •  {} is unavailable. Choose another item.").format(hero, selected),"gold")
            else:
                self.write(tr("{}  •  Available items — {}.").format(hero, len(self.items)))

    def on_via(self,*args):
        name=item_name(self.vars["via"].get(),self.items)
        self.art.preview(self.via_picture,name if name in self.items else "",size=(55,40))
        self.sync_actions()

    def on_item(self,*args):
        value=self.vars["item"].get()
        name=item_name(value,self.all_items)
        hits=filtered(self.items,query=value)
        exact=name in self.items
        self.search.update(hits)
        self.art.preview(self.picture,name if exact else "")
        kind=artwork()["items"].get(name,{}).get("kind")
        hero=self.vars["hero"].get()
        if not self.items:
            message,color=tr("Hero pool missing"),RED
        elif exact:
            message="{}   •   {}   /   {}".format(tr(KINDS.get(kind, "Item")), hero, len(self.items))
            color=GOLD if kind in ("relic","relic_part","event") else MUTED
        elif not value.strip():
            message,color=tr("{}   •   Available  {}").format(hero, len(self.items)),MUTED
        elif name in self.all_items or not hits:
            message,color=tr("Unavailable for {}").format(hero),RED
        else:
            message,color=tr("{}   •   Matches  {}").format(hero, len(hits)),MUTED
        self.item_count.config(text=message,fg=color)
        if normal(name)!=normal(self.last_item):
            suggested=suggested_via(name) if exact else ""
            self.vars["via"].set(suggested if suggested in self.items else "")
            self.last_item=name
        self.sync_actions()

    def sync_actions(self):
        if not hasattr(self,"preview"):
            return
        name=item_name(self.vars["item"].get(),self.items)
        via=self.vars["via"].get()
        valid=bool(self.proc is None and name in self.items and (not via or via in self.items)
                   and not (self.vars["collect"].get() and via==name))
        for widget in (self.preview,self.live,self.image_button):
            widget.configure(state="normal" if valid else "disabled")
        for widget in (self.col,self.collect,self.options):
            widget.configure(state="disabled" if self.proc is not None else
                             "readonly" if widget is self.col else "normal")

    def complete_item(self,event=None):
        return self.search.complete(event)

    def values(self):
        data={name:v.get().strip() if isinstance(v,tk.StringVar) else v.get() for name,v in self.vars.items()}
        return dict(data,column=self.columns.index(self.column.get())+1)

    def show_budget(self):
        count=tr("Until match") if self.vars["continuous"].get() else self.vars["max_rolls"].get()+tr(" rolls")
        self.details.config(text=tr("{}    •    Reserve {}    •    Per roll {}").format(count, self.vars['reserve'].get(), self.vars['max_per_roll'].get()))

    def limits(self):
        if self.proc:
            return
        win=tk.Toplevel(self.root,bg=BG,padx=22,pady=18)
        win.title(tr("Spending limits"))
        win.transient(self.root)
        win.resizable(False,False)
        draft={k:tk.StringVar(win,value=self.vars[k].get()) for k in LIMITS}
        loop=tk.BooleanVar(win,value=self.vars["continuous"].get())
        fields={}
        for row,(name,text) in enumerate(LIMITS.items()):
            label(win,tr(text),11).grid(row=row,column=0,sticky="w",pady=5)
            entry=tk.Entry(win,textvariable=draft[name],font=(FONT,11),bg=INPUT,fg=INK,bd=0,width=12,
                           insertbackground=INK,justify="center",disabledbackground=CARD,disabledforeground=MUTED)
            entry.grid(row=row,column=1,sticky="ew",ipady=5,padx=(12,0))
            fields[name]=entry
        check=checkbox(win,loop,tr("Continue until a match or manual stop"))
        check.grid(row=5,columnspan=2,sticky="w",pady=(10,3))
        def configure(*_):
            fields["max_rolls"].configure(state="disabled" if loop.get() else "normal")
        loop.trace_add("write",configure)
        configure()
        label(win,tr("Full refunds restore the budget in continuous mode. Your gold reserve always applies."),
              10,fg=MUTED,wraplength=330,justify="left").grid(row=6,columnspan=2,sticky="w",pady=5)
        def accept():
            data=dict(self.values(),continuous=loop.get(),**{k:s.get() for k,s in draft.items()})
            try:
                data=save(compatible(data),allow_empty=True)
            except (OSError,ValueError) as e:
                messagebox.showerror(tr("Check your limits"),str(e),parent=win)
                return
            for name in [*LIMITS,"continuous"]:
                self.vars[name].set(data[name])
            self.show_budget()
            win.destroy()
        button(win,tr("Save"),accept,primary=True).grid(row=7,columnspan=2,sticky="ew",pady=(14,0))
        win.bind("<Escape>",lambda e:win.destroy())
        win.geometry(f"+{self.root.winfo_x()+90}+{self.root.winfo_y()+70}")
        win.grab_set()

    def write(self,line,tag=""):
        self.log.configure(state="normal")
        self.log.insert("end",line.strip()+"\n",tag)
        if int(self.log.index("end-1c").split(".")[0])>250:
            self.log.delete("1.0","30.0")
        self.log.see("end-1c")
        self.log.configure(state="disabled")

    def busy(self,active):
        self.search.hide()
        for w in self.controls:
            w.configure(state="disabled" if active else "readonly" if w in (self.hero,self.col,self.via,self.language_box,self.client_box) else "normal")
        self.stop_button.configure(state="normal" if active else "disabled",fg=RED)
        if not active:
            self.sync_actions()

    def start(self,live,image_path=None):
        if self.proc is not None:
            return
        if live and image_path:
            return
        typed=self.vars["item"].get().strip()
        if typed and self.search.matches and item_name(typed,self.items) not in self.items:
            self.search.focus()
            self.search.draw()
            self.write(tr("Choose a specific item from the suggestions. Press Enter to select."),"gold")
            return
        try:
            v=save(self.values())
            args=command(v,live=live,approval=self.approval())
            if image_path:
                args+=["--file",str(image_path)]
                if v["client"]=="ru":
                    args.append("--native-frame")
            env=dict(os.environ,MIDWAY_LANGUAGE=i18n.language)
            if not v["gpu"]:
                env["MIDWAY_CAPTURE"]="mss"
            self.proc=subprocess.Popen(args,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                    encoding="utf8",errors="replace",stdin=subprocess.DEVNULL,bufsize=1,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except (OSError,ValueError) as exc:
            messagebox.showerror(tr("Could not start"),str(exc),parent=self.root)
            return
        self.busy(True)
        self.live_session=live
        self.cancelled=False
        self.found=False
        self.status.config(text=tr("●  Checking") if image_path else tr("●  Waiting for F8"),fg=GOLD)
        self.write((tr("Starting") if live else tr("Dry run only"))+"  •  "+v["hero"]+"  /  "+v["item"],"gold")
        def read(worker):
            with worker.stdout as stream:
                for line in stream:
                    self.output.put(line.strip().replace("\a",""))
            self.output.put(worker.wait())
        threading.Thread(target=read,args=(self.proc,),daemon=True).start()

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            try:
                (LOCAL/("stop"+str(self.proc.pid))).touch()
                self.cancelled=True
                self.status.config(text=tr("●  Stopping"),fg=GOLD)
            except OSError:
                self.write(tr("Could not send the stop signal. Press F12 or Esc."),"red")

    def poll(self):
        while not self.output.empty():
            line=self.output.get_nowait()
            if isinstance(line,int):
                self.proc=None
                self.busy(False)
                if self.closing:
                    self.root.destroy()
                    return
                if not self.found:
                    self.status.config(text=tr("●  Stopped") if line else tr("●  Ready"),fg=RED if line and not self.cancelled else GREEN)
                continue
            if line.startswith(tr("F8 received")):
                self.status.config(text=tr("●  Rolling") if self.live_session else tr("●  Checking"),fg=GREEN)
            if line.startswith(tr("FOUND")):
                self.found=True
                self.status.config(text=tr("●  Found"),fg=GREEN)
                self.root.bell()
            if self.vars["client"].get()=="en" or line.startswith((tr("Capture |"),tr("Timing |"),tr("Shop columns"),tr("Roll "),tr("Skip"),tr("Augments"),tr("Log"),tr("Recalculated"),tr("Built"),tr("Stopped"),tr("STOP"),
                                tr("FOUND"),tr("Dry run"),tr("Open the shop"),tr("F8 received"),tr("Saved"),tr("Build "),tr("Search "),
                                tr("No more clicks"),tr("Repeat"),"Traceback",tr("Error"))) or tr("switching column") in line or "Error:" in line:
                kind="green" if line.startswith((tr("FOUND"),tr("Built"))) else "red" if line.startswith(tr("STOP")) else "gold" if line.startswith(tr("Skip")) else ""
                self.write(line,kind)
        self.poll_id=self.root.after(80,self.poll)

    def close(self):
        if self.proc is not None:
            self.closing=True
            self.stop()
            return
        try:
            save(compatible(self.values()),allow_empty=True)
        except (ValueError,OSError):
            pass
        self.root.destroy()


def main():
    from provision import seed_profiles
    seed_profiles()
    taskbar_identity()
    draft=None
    while True:
        root=tk.Tk()
        try:
            app=Launcher(root,draft)
            root.mainloop()
            if not app.next_language:
                return
            i18n.language,draft=app.next_language
        except Exception as exc:
            messagebox.showerror(tr("Midway of Madness Automation"),str(exc),parent=root)
            root.destroy()
            return


if __name__=="__main__":
    main()
