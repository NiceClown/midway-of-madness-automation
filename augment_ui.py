"""Visual, multi-select filter for one hero. Uses local icons from the launcher cache."""
from i18n import tr,effect_name,effect_title
import tkinter as tk
from tkinter import font,ttk,messagebox

from augments import Approval,effects_for
from launch_options import normal
from ui_theme import BG,CARD,EDGE,INPUT,INK,MUTED,GOLD,GREEN,FONT,label,button


def check(parent,var,text,action):
    return tk.Checkbutton(parent,variable=var,text=text,bg=parent["bg"],highlightthickness=0,
                          activebackground=parent["bg"],activeforeground=GOLD,fg=INK,
                          selectcolor=INPUT,font=(FONT,10),anchor="w",bd=0,padx=0,
                          cursor="hand2",command=action)


def draw_icon(c,art,effect,x,y,side=48,*,show_badge=True):
    photo=art.get(effect.icon,"abilities",(side,side))
    if photo:
        c.create_image(x,y,image=photo,anchor="nw")
    else:
        c.create_text(x+side/2,y+side/2,text="?",fill=MUTED,font=(FONT,12,"bold"))
    if show_badge and effect.ability!="Предмет":
        size=22 if side>=42 else 15
        badge=art.get(effect.badge,"abilities",(size,size))
        if badge:
            c.create_image(x+side+4,y+side+4,image=badge,anchor="se")


class AugmentPicker:
    def __init__(self,parent,art,initial,accept):
        self.art,self.hero,self.accept=art,initial.hero,accept
        self.effects=effects_for(self.hero)
        self.keywords={e.id:tuple(map(normal,e.search_terms+[effect_name(e)+" "+effect_title(e)])) for e in self.effects.values()}
        self.selected=set(initial.ids)
        self.ability=""
        self.win=w=tk.Toplevel(parent,bg=BG,padx=20,pady=15)
        w.withdraw()
        w.transient(parent)
        w.title(tr("Augments  •  ")+self.hero)
        w.resizable(False,False)
        self.query=tk.StringVar(w)
        self.only=tk.BooleanVar(w,value=initial.only)
        self.via=tk.BooleanVar(w,value=initial.via)
        self.starred=tk.BooleanVar(w,value=False)

        heading=tk.Frame(w,bg=BG)
        heading.pack(fill="x")
        portrait=label(heading,"")
        self.art.preview(portrait,self.hero,"heroes",(72,41))
        portrait.pack(side="left",padx=(0,12))
        label(heading,tr("Augments"),17,bold=True).pack(side="left")
        label(heading,"  /  "+self.hero,13,fg=GOLD,bold=True).pack(side="left")
        self.count=label(heading,"",11,fg=GREEN,bold=True)
        self.count.pack(side="right")
        find=tk.Frame(w,bg=BG)
        find.pack(fill="x",pady=(14,9))
        label(find,tr("Search"),10,fg=MUTED).pack(side="left",padx=(0,10))
        self.entry=tk.Entry(find,textvariable=self.query,font=(FONT,11),fg=INK,bg=INPUT,
                            bd=0,highlightthickness=1,highlightbackground=EDGE,highlightcolor=GOLD,
                            insertbackground=GOLD,selectbackground=GOLD,selectforeground=BG)
        self.entry.pack(side="left",fill="x",expand=True,ipady=6)
        button(find,tr("Clear search"),self.clear_query,small=True).pack(side="left",padx=10)
        check(find,self.starred,tr("Selected only"),self.filter).pack(side="left")

        bar=tk.Frame(w,bg=BG)
        bar.pack(fill="x",pady=(0,9))
        self.tabs={}
        groups={"":None}
        for effect in self.effects.values():
            groups.setdefault(effect_name(effect),effect)
        for ability,example in groups.items():
            photo=self.art.get(example.icon,"abilities",(33,33)) if example else None
            tab=tk.Button(bar,image=photo or "",text="" if photo else (tr("All") if not ability else ability[:3]),
                         font=(FONT,10,"bold"),relief="flat",bd=0,padx=7,pady=1,
                         bg=CARD,fg=INK,activebackground=EDGE,activeforeground=INK,
                         cursor="hand2",highlightthickness=0,command=lambda a=ability:self.group(a))
            tab.pack(side="left",padx=(0,5),ipadx=3,ipady=3)
            tab.bind("<Enter>",lambda event,a=ability:self.caption.configure(text=a or tr("All abilities")))
            tab.bind("<Leave>",lambda event:self.caption.configure(text=self.ability or tr("All abilities")))
            self.tabs[ability]=tab
        self.caption=label(bar,tr("All abilities"),10,fg=MUTED)
        self.caption.pack(side="left",padx=4)

        body=tk.Frame(w,bg=BG)
        body.pack(fill="both",expand=True)
        self.font=font.Font(root=w,family=FONT,size=10)
        self.bold=font.Font(root=w,family=FONT,size=10,weight="bold")
        self.cols=3 if w.winfo_screenwidth()>=980 else 2
        self.cw=max(285,min(336,(w.winfo_screenwidth()-100)//self.cols))
        self.row_h=max(96,36+3*self.font.metrics("linespace"))
        self.width=self.cw*self.cols
        self.height=min(self.row_h*5,max(185,w.winfo_screenheight()-407))
        self.grid=c=tk.Canvas(body,width=self.width,height=self.height,bg=BG,bd=0,
                              highlightthickness=0,yscrollincrement=1,takefocus=True)
        c.pack(side="left",fill="both",expand=True)
        ttk.Style(w).configure("Effects.Vertical.TScrollbar",background=EDGE,troughcolor=BG,
                arrowcolor=MUTED,bordercolor=BG,lightcolor=EDGE,darkcolor=EDGE,arrowsize=12)
        scroll=ttk.Scrollbar(body,orient="vertical",command=c.yview,style="Effects.Vertical.TScrollbar")
        scroll.pack(side="right",fill="y",padx=(6,0))
        c.configure(yscrollcommand=scroll.set)
        self.note=label(w,"",10,fg=MUTED,width=1)
        self.note.pack(fill="x",pady=(6,9))
        options=tk.Frame(w,bg=CARD,padx=12,pady=9)
        options.pack(fill="x")
        for text,value in ((tr("At least one approved"),False),(tr("Approved augments only"),True)):
            tk.Radiobutton(options,text=text,value=value,variable=self.only,font=(FONT,10,"bold"),
                           fg=INK,activeforeground=GOLD,bg=CARD,activebackground=CARD,selectcolor=INPUT,
                           borderwidth=0,padx=0,cursor="hand2",command=self.footer).pack(side="left",padx=(0,16))
        check(options,self.via,tr("Also apply to “Build first”"),self.footer).pack(side="right")
        lower=tk.Frame(w,bg=BG)
        lower.pack(fill="x",pady=(12,0))
        button(lower,tr("Clear selection"),self.reset,small=True).pack(side="left")
        self.save_button=button(lower,tr("Save"),self.save,primary=True,small=True)
        self.save_button.pack(side="right")
        button(lower,tr("Cancel"),self.close,small=True).pack(side="right",padx=9)
        self.hint=label(lower,"",10,fg=MUTED,width=1)
        self.hint.pack(side="left",fill="x",expand=True,padx=12)
        self.query.trace_add("write",lambda *_:self.filter())
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Escape>",lambda _:self.close())
        w.bind("<MouseWheel>",self.wheel)
        w.bind("<Control-f>",self.search)
        self.entry.bind("<Down>",lambda _:self.to_grid())
        self.entry.bind("<Return>",lambda _:self.toggle(0) if len(self.visible)==1 else self.to_grid())
        for event,step in (("<Left>",-1),("<Right>",1),("<Up>",-self.cols),("<Down>",self.cols)):
            c.bind(event,lambda _,s=step:self.move(s))
        for event in ("<space>","<Return>"):
            c.bind(event,lambda _:self.toggle(self.active))
        c.bind("<Motion>",self.hover)
        c.bind("<Button-1>",self.click)
        c.bind("<Leave>",lambda _:self.describe(-1))
        self.active=-1
        self.filter()
        w.update_idletasks()

    def show(self):
        w=self.win
        parent=w.master
        x=parent.winfo_rootx()+(parent.winfo_width()-w.winfo_reqwidth())//2
        y=parent.winfo_rooty()+(parent.winfo_height()-w.winfo_reqheight())//2
        x=max(0,min(x,w.winfo_screenwidth()-w.winfo_reqwidth()-12))
        y=max(0,min(y,w.winfo_screenheight()-w.winfo_reqheight()-74))
        w.geometry(f"+{x}+{y}")
        w.deiconify()
        w.grab_set()
        self.entry.focus_set()

    def close(self):
        if self.win.grab_current()==self.win:
            self.win.grab_release()
        self.win.destroy()

    def selection(self):
        ids=tuple(i for i in self.effects if i in self.selected)
        return Approval(self.hero,ids,bool(ids) and self.only.get(),bool(ids) and self.via.get())

    def save(self):
        try:
            self.accept(self.selection())
        except (OSError,ValueError) as exc:
            messagebox.showerror(tr("Could not save"),str(exc),parent=self.win)
            return
        self.close()

    def footer(self):
        n=len(self.selected)
        self.count.configure(text=tr("Selected  {} of {}").format(n, len(self.effects)))
        if not n:
            hint=tr("No selection. Augment filter off.")
        elif self.only.get():
            hint=tr("Every visible augment must be approved.")
        else:
            hint=tr("One matching augment is enough.")
        self.hint.configure(text=hint)
        self.save_button.configure(text=tr("Save") if n else tr("No filter"))

    def reset(self):
        self.selected.clear()
        self.starred.set(False)
        self.filter()

    def group(self,ability):
        self.ability=ability
        self.caption.configure(text=ability or tr("All abilities"))
        self.filter()

    def clear_query(self):
        self.starred.set(False)
        self.ability=""
        self.caption.configure(text=tr("All abilities"))
        self.query.set("")
        self.entry.focus_set()

    def filter(self):
        needle=normal(self.query.get())
        self.visible=[e for e in self.effects.values()
                      if (not self.ability or self.ability==effect_name(e))
                      and (not self.starred.get() or e.id in self.selected)
                      and any(needle in text for text in self.keywords[e.id])]
        for name,tab in self.tabs.items():
            tab.configure(bg=GOLD if self.ability==name else CARD,fg=BG if self.ability==name else INK)
        self.active=0 if self.visible else -1
        self.draw()
        self.grid.yview_moveto(0)

    def draw(self):
        c=self.grid
        c.delete("all")
        self.tiles=[]
        self.full=max(self.height,((len(self.visible)+self.cols-1)//self.cols)*self.row_h)
        c.configure(scrollregion=(0,0,self.width,self.full))
        if not self.visible:
            c.create_text(self.width//2,self.height//2,fill=MUTED,font=(FONT,12),
                          text=tr("No matches. Clear search or choose another ability."))
        for i,e in enumerate(self.visible):
            x=(i%self.cols)*self.cw
            y=(i//self.cols)*self.row_h
            selected=e.id in self.selected
            t=c.create_rectangle(x+4,y+4,x+self.cw-4,y+self.row_h-4,fill="#17312e" if selected else CARD,
                                 width=2 if selected else 1,outline=GREEN if selected else EDGE)
            self.tiles.append(t)
            draw_icon(c,self.art,e,x+15,y+(self.row_h-50)//2)
            c.create_text(x+80,y+12,anchor="nw",text=effect_name(e),fill=GREEN if selected else GOLD,font=self.bold)
            box=c.create_text(x+80,y+16+self.bold.metrics("linespace"),anchor="nw",text=effect_title(e),
                              width=self.cw-95,fill=INK,font=self.font)
            if c.bbox(box)[3]>y+self.row_h-6:
                text=effect_title(e)
                while c.bbox(box)[3]>y+self.row_h-6 and len(text)>5:
                    text=text.rsplit(" ",1)[0] if " " in text else text[:-2]
                    c.itemconfigure(box,text=text+"…")
            cx=x+self.cw-21
            c.create_oval(cx-8,y+13,cx+8,y+29,outline=GREEN if selected else MUTED,
                          fill=GREEN if selected else INPUT)
            if selected:
                c.create_line(cx-4,y+21,cx-1,y+24,cx+5,y+17,fill=BG,width=2)
        self.footer()
        self.describe(-1)

    def describe(self,index):
        if not 0<=index<len(self.visible):
            self.note.configure(text=tr("Click cards to select multiple augments. The corner badge shows the effect type."))
        else:
            effect=self.visible[index]
            self.note.configure(text=effect_name(effect)+"    /    "+effect_title(effect))

    def toggle(self,index):
        if 0<=index<len(self.visible):
            code=self.visible[index].id
            self.selected.symmetric_difference_update({code})
            if self.starred.get():
                self.visible.pop(index)
            self.draw()
            self.highlight(min(index,len(self.visible)-1))
        return "break"

    def at(self,event):
        x,y=event.x,int(self.grid.canvasy(event.y))
        if not (0<=x<self.width and 0<=y<self.full and 4<=x%self.cw<=self.cw-4 and 4<=y%self.row_h<=self.row_h-4):
            return -1
        index=(y//self.row_h)*self.cols+x//self.cw
        return index if index<len(self.visible) else -1

    def click(self,event):
        self.grid.focus_set()
        self.toggle(self.at(event))

    def highlight(self,index):
        if 0<=self.active<len(self.tiles):
            old=self.visible[self.active]
            self.grid.itemconfigure(self.tiles[self.active],outline=GREEN if old.id in self.selected else EDGE)
        self.active=index
        if index>=0:
            self.grid.itemconfigure(self.tiles[index],outline=GOLD)
        self.describe(index)

    def hover(self,event):
        index=self.at(event)
        self.grid.configure(cursor="hand2" if index>=0 else "")
        self.highlight(index)

    def search(self,event=None):
        self.entry.focus_set()
        self.entry.select_range(0,"end")
        return "break"

    def to_grid(self):
        self.grid.focus_set()
        self.move(0)
        return "break"

    def move(self,step):
        if self.visible:
            self.highlight(min(len(self.visible)-1,max(0,self.active+step)))
            y=(self.active//self.cols)*self.row_h
            top=self.grid.canvasy(0)
            if y<top or y+self.row_h>top+self.height:
                self.grid.yview_moveto(max(0,min(y,self.full-self.height))/self.full)
        return "break"

    def wheel(self,event):
        self.grid.yview_scroll((-1 if event.delta>0 else 1)*self.row_h*max(1,abs(event.delta)//120),"units")
        return "break"
