"""Local, keyboard-accessible illustrated item picker. No network or game input."""
from i18n import tr
import tkinter as tk
from tkinter import font, ttk

from launch_options import (GROUPS, describe_item, filtered, image_path, in_group,
                            item_name, hero_items)
from ui_theme import BG, CARD, INPUT, EDGE, INK, MUTED, GOLD, FONT, label, button


class Illustrations:
    """Keep Tk references alive for this launcher. Decode WebP with the project's OpenCV."""
    def __init__(self,root):
        self.root=root
        self.cache={}

    def get(self,name,folder="items",size=(88,64)):
        path=image_path(name,folder)
        if path is None:
            return None
        key=(path,size)
        if key not in self.cache:
            self.cache[key]=self._read(path,size)
        return self.cache[key]

    def _read(self,path,size):
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        try:
            raw=path.read_bytes()
            if len(raw)>150000 or raw[:4]!=b"RIFF" or raw[8:12]!=b"WEBP":
                return None
            im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            if im is None:
                return None
            w,h=size
            im=cv2.resize(im,(w,h),interpolation=cv2.INTER_AREA)
            data=f"P6\n{w} {h}\n255\n".encode("ascii")+cv2.cvtColor(im,cv2.COLOR_BGR2RGB).tobytes()
            return tk.PhotoImage(master=self.root,format="PPM",data=data)
        except (OSError,cv2.error,tk.TclError):
            return None

    def preview(self,widget,name,folder="items",size=(66,48)):
        photo=self.get(name,folder,size)
        if not photo:
            key=("blank",size)
            if key not in self.cache:
                self.cache[key]=tk.PhotoImage(master=self.root,width=size[0],height=size[1])
            widget.configure(image=self.cache[key],text="◇",compound="center",width=size[0],height=size[1])
        else:
            widget.configure(image=photo,text="",compound="center",width=size[0],height=size[1])


class QuickSearch:
    """The popup is a child of the launcher, with no native focus or input hooks."""
    row_height=42
    visible=6

    def __init__(self,parent,root,var,items,art):
        self.root,self.var,self.items,self.art=root,var,items,art
        self.matches=[]
        self.active=self.first=0
        self.box=tk.Frame(parent,bg=INPUT,highlightthickness=1,highlightbackground=EDGE)
        self.box.pack(side="left",fill="x",expand=True)
        self.clear_button=tk.Button(self.box,text="×",command=self.clear,bd=0,bg=INPUT,
                activebackground=EDGE,fg=MUTED,activeforeground=GOLD,cursor="hand2",
                font=(FONT,13),padx=9,pady=2,relief="flat",takefocus=False)
        self.clear_button.pack(side="right",fill="y")
        self.entry=e=tk.Entry(self.box,textvariable=var,font=(FONT,11),bg=INPUT,fg=INK,
                   disabledbackground=CARD,disabledforeground=MUTED,insertbackground=GOLD,
                   selectbackground=EDGE,selectforeground=INK,bd=0,width=14,relief="flat")
        e.pack(side="left",padx=(11,0),ipady=9,fill="x",expand=True)
        self.popup=tk.Frame(root,bg=EDGE,padx=1,pady=1)
        self.canvas=c=tk.Canvas(self.popup,bg=CARD,highlightthickness=0,bd=0,cursor="hand2")
        c.pack(fill="both",expand=True)
        c.bind("<Button-1>",self.click)
        c.bind("<Motion>",self.hover)
        c.bind("<MouseWheel>",self.wheel)
        e.bind("<FocusIn>",lambda _:self.box.configure(highlightbackground=GOLD))
        e.bind("<FocusOut>",self.blur)
        e.bind("<ButtonRelease-1>",self.select_existing)
        e.bind("<Down>",lambda _:self.step(1))
        e.bind("<Up>",lambda _:self.step(-1))
        e.bind("<Escape>",self.dismiss)
        e.bind("<Return>",self.complete)
        e.bind("<KP_Enter>",self.complete)
        root.bind("<Control-f>",self.focus)
        root.bind("<Button-1>",self.outside,add="+")
        self.box.bind("<Configure>",lambda _:self.draw() if self.open else None)

    @property
    def open(self):
        return bool(self.popup.winfo_manager())

    def focus(self,event=None):
        if self.entry["state"]=="normal":
            self.entry.focus_set()
            self.entry.selection_range(0,"end")
            self.entry.icursor("end")
        return "break"

    def select_existing(self,event):
        if not self.entry.selection_present() and item_name(self.var.get(),self.items) in self.items:
            self.focus()

    def clear(self):
        self.focus()
        self.var.set("")

    def hide(self):
        self.popup.place_forget()

    def dismiss(self,event):
        if self.open:
            self.hide()
            return "break"

    def blur(self,event):
        self.box.configure(highlightbackground=EDGE)
        self.hide()

    def outside(self,event):
        if event.widget not in (self.entry,self.canvas,self.clear_button):
            self.hide()

    def update(self,matches):
        self.matches=matches
        self.active=self.first=0
        if matches and self.root.focus_get()==self.entry and self.entry["state"]=="normal":
            self.draw()
        else:
            self.hide()

    def draw(self):
        c=self.canvas
        c.delete("all")
        width=self.box.winfo_width()
        if not self.matches or width<50:
            self.hide()
            return
        names=self.matches[self.first:self.first+self.visible]
        x=self.box.winfo_rootx()-self.root.winfo_rootx()
        y=self.box.winfo_rooty()-self.root.winfo_rooty()+self.box.winfo_height()+3
        self.popup.place(x=x,y=y,width=width,height=2+len(names)*self.row_height)
        self.popup.lift()
        for row,name in enumerate(names):
            selected=self.active==self.first+row
            top=row*self.row_height
            mid=top+self.row_height//2
            c.create_rectangle(0,top,width,top+self.row_height,outline="",fill=EDGE if selected else CARD)
            photo=self.art.get(name,size=(44,32))
            if photo:
                c.create_image(30,mid,image=photo)
            c.create_text(62,mid,anchor="w",text=name,font=(FONT,10,"bold"),fill=GOLD if selected else INK)
            if in_group(name,"special"):
                c.create_text(width-17,mid,text="◆",font=(FONT,10),fill=GOLD)
        if len(self.matches)>self.visible:
            h=self.visible*self.row_height
            pos=h*self.first/len(self.matches)
            c.create_rectangle(width-5,pos,width-2,pos+h*self.visible/len(self.matches),fill=MUTED,outline="")

    def step(self,amount):
        if not self.matches:
            return "break"
        if self.open:
            self.active=min(len(self.matches)-1,max(0,self.active+amount))
        self.first=max(0,min(self.active,max(self.first,self.active-self.visible+1)))
        self.draw()
        return "break"

    def wheel(self,event):
        self.first=min(max(0,len(self.matches)-self.visible),max(0,self.first+(-3 if event.delta>0 else 3)))
        self.active=self.first+event.y//self.row_height
        self.draw()
        return "break"

    def hover(self,event):
        i=self.first+event.y//self.row_height
        if 0<=i<len(self.matches) and self.active!=i:
            self.active=i
            self.draw()

    def click(self,event):
        self.active=self.first+event.y//self.row_height
        return self.complete()

    def complete(self,event=None):
        if (self.open or len(self.matches)==1) and 0<=self.active<len(self.matches):
            self.var.set(self.matches[self.active])
            self.focus()
        self.hide()
        return "break"


class ItemGallery:
    def __init__(self,root,art,items,hero,selected,accept,*,title=None):
        title=title or tr("Target item")
        self.art=art
        allowed=set(hero_items(hero))
        items=[name for name in items if name in allowed]
        self.items=items
        self.hero=hero
        self.selected=item_name(selected,items)
        self.accept=accept
        self.win=w=tk.Toplevel(root,bg=BG,padx=20,pady=17)
        w.withdraw()
        w.title(tr("Midway of Madness Automation  •  ")+title)
        w.transient(root)
        w.resizable(False,False)
        self.query=tk.StringVar(w)
        self.group="special" if self.selected in items and in_group(self.selected,"special") else "all"
        self.active=-1
        self.matches=[]
        self.tiles=[]
        head=tk.Frame(w,bg=BG)
        head.pack(fill="x",pady=(0,12))
        label(head,title,16,bold=True).pack(side="left")
        label(head,"  /  "+hero,12,fg=GOLD,bold=True).pack(side="left")
        self.count=label(head,"",10,fg=MUTED)
        self.count.pack(side="right")
        row=tk.Frame(w,bg=BG)
        row.pack(fill="x",pady=(0,12))
        label(row,tr("Search"),10,fg=MUTED).pack(side="left",padx=(0,10))
        self.entry=tk.Entry(row,textvariable=self.query,font=(FONT,12),bg=INPUT,fg=INK,
                            insertbackground=GOLD,relief="flat",bd=0,highlightthickness=1,
                            highlightbackground=EDGE,highlightcolor=GOLD,selectbackground=GOLD,
                            selectforeground=BG)
        self.entry.pack(side="left",fill="x",expand=True,ipady=7)
        button(row,tr("Clear"),self.clear,small=True).pack(side="left",padx=(8,0))
        strip=tk.Frame(w,bg=BG)
        strip.pack(fill="x",pady=(0,12))
        self.tabs={}
        for k,text in GROUPS.items():
            n=len(filtered(items,k))
            tab=button(strip,f"{tr(text)}  {n}",lambda g=k:self.change_group(g),small=True)
            tab.pack(side="left",padx=(0,6))
            tab.unbind("<Enter>")
            tab.unbind("<Leave>")
            self.tabs[k]=tab

        body=tk.Frame(w,bg=BG)
        body.pack(fill="both",expand=True)
        self.font=font.Font(root=w,family=FONT,size=10,weight="bold")
        self.cw=max(145,self.font.measure("Necronomicon 3")+38)
        self.rh=84+2*self.font.metrics("linespace")+10
        self.cols=max(3,min(5,(w.winfo_screenwidth()-110)//self.cw))
        self.width=self.cols*self.cw
        self.height=min(self.rh*4,max(200,w.winfo_screenheight()-355))
        self.grid=c=tk.Canvas(body,width=self.width,height=self.height,bg=BG,bd=0,
                              highlightthickness=0,yscrollincrement=1,takefocus=1)
        c.pack(side="left",fill="both",expand=True)
        style=ttk.Style(w)
        style.configure("Gallery.Vertical.TScrollbar",background=EDGE,troughcolor=BG,arrowcolor=MUTED,
                        bordercolor=BG,lightcolor=EDGE,darkcolor=EDGE,arrowsize=12)
        self.scroll=ttk.Scrollbar(body,orient="vertical",command=c.yview,style="Gallery.Vertical.TScrollbar")
        self.scroll.pack(side="right",fill="y",padx=(5,0))
        c.configure(yscrollcommand=self.scroll.set)
        foot=tk.Frame(w,bg=CARD,padx=13,pady=10)
        foot.pack(fill="x",pady=(10,0))
        self.detail=label(foot,"",10,bold=True,fg=GOLD)
        self.detail.pack(fill="x")
        self.info=label(foot,"",10,fg=MUTED)
        self.info.pack(fill="x",pady=(3,0))
        # Fixed-width canvas defines the dialog width, even for long item names.
        self.detail.config(width=1)
        self.info.config(width=1)
        self.query.trace_add("write",lambda *_:self.draw())
        c.bind("<Button-1>",self.click)
        c.bind("<Motion>",self.hover)
        c.bind("<Leave>",lambda _:c.configure(cursor=""))
        w.bind("<MouseWheel>",self.wheel)
        w.bind("<Escape>",lambda _:self.close())
        w.bind("<Return>",lambda _:self.choose(self.active))
        w.bind("<KP_Enter>",lambda _:self.choose(self.active))
        w.bind("<Down>",lambda _:self.move(self.cols))
        w.bind("<Up>",lambda _:self.move(-self.cols))
        w.bind("<Control-f>",self.search)
        c.bind("<Left>",lambda _:self.move(-1))
        c.bind("<Right>",lambda _:self.move(1))
        self.entry.bind("<Down>",self.to_grid)
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.draw(prefer=self.selected)
        w.update_idletasks()

    def show(self):
        w=self.win
        parent=w.master
        x=parent.winfo_rootx()+(parent.winfo_width()-w.winfo_reqwidth())//2
        y=parent.winfo_rooty()+(parent.winfo_height()-w.winfo_reqheight())//2
        x=max(0,min(x,w.winfo_screenwidth()-w.winfo_reqwidth()-14))
        y=max(0,min(y,w.winfo_screenheight()-w.winfo_reqheight()-80))
        w.geometry(f"+{x}+{y}")
        w.deiconify()
        w.grab_set()
        self.entry.focus_set()

    def close(self):
        if self.win.grab_current()==self.win:
            self.win.grab_release()
        self.win.destroy()

    def search(self,event=None):
        self.entry.focus_set()
        self.entry.select_range(0,"end")
        return "break"

    def clear(self):
        self.query.set("")
        self.search()

    def change_group(self,group):
        self.group=group
        self.draw()
        self.search()

    def draw(self,prefer=None):
        for name,tab in self.tabs.items():
            active=name==self.group
            tab.configure(bg=GOLD if active else INPUT,fg=BG if active else INK,
                          activebackground=GOLD if active else EDGE,activeforeground=BG if active else INK)
        self.matches=filtered(self.items,self.group,self.query.get())
        self.count.configure(text=tr("Matches  {}").format(len(self.matches)))
        c=self.grid
        c.delete("all")
        self.tiles=[]
        self.active=-1
        self.full=max(self.height,((len(self.matches)+self.cols-1)//self.cols)*self.rh)
        c.configure(scrollregion=(0,0,self.width,self.full))
        c.yview_moveto(0)
        if not self.matches:
            c.create_text(self.width/2,self.height/2,text=tr("No matches"),fill=MUTED,font=(FONT,13))
            self.detail.configure(text=tr("Check the spelling or choose All."))
            self.info.configure(text=tr("Showing only items available to {}.").format(self.hero))
            return
        for i,name in enumerate(self.matches):
            x=(i%self.cols)*self.cw
            y=(i//self.cols)*self.rh
            cx=x+self.cw//2
            fill=CARD
            tile=c.create_rectangle(x+4,y+4,x+self.cw-4,y+self.rh-4,fill=fill,
                                    outline=GOLD if name==self.selected else EDGE,width=1)
            self.tiles.append(tile)
            picture=self.art.get(name)
            if picture:
                c.create_image(cx,y+45,image=picture)
            else:
                c.create_text(cx,y+45,text="◇",fill=MUTED,font=(FONT,24))
            if name==self.selected:
                c.create_oval(x+self.cw-24,y+9,x+self.cw-10,y+23,fill=GOLD,outline="")
                c.create_line(x+self.cw-21,y+16,x+self.cw-18,y+19,x+self.cw-13,y+13,fill=BG,width=2)
            c.create_text(cx,y+82,text=name,fill=GOLD if name==self.selected else INK,
                          font=self.font,width=self.cw-16,anchor="n",justify="center")
        match=prefer if prefer else item_name(self.query.get(),self.matches)
        self.highlight(self.matches.index(match) if match in self.matches else 0,scroll=True)

    def highlight(self,index,scroll=False):
        if not 0<=index<len(self.matches):
            return
        if self.active!=index:
            if self.active>=0:
                old=self.matches[self.active]
                self.grid.itemconfigure(self.tiles[self.active],outline=GOLD if old==self.selected else EDGE,
                                        fill=CARD,width=1)
            self.active=index
            name=self.matches[index]
            self.grid.itemconfigure(self.tiles[index],outline=GOLD,fill=INPUT,width=2)
            kind,info=describe_item(name,self.hero)
            self.detail.configure(text=f"{name}    •    {kind}")
            self.info.configure(text=info)
        if scroll:
            y=(index//self.cols)*self.rh
            top=self.grid.canvasy(0)
            if y<top or y+self.rh>top+self.height:
                self.grid.yview_moveto(max(0,min(y,self.full-self.height))/self.full)

    def wheel(self,event):
        steps=max(1,abs(event.delta)//120)
        self.grid.yview_scroll((-1 if event.delta>0 else 1)*steps*self.rh,"units")
        return "break"

    def to_grid(self,event):
        self.grid.focus_set()
        self.highlight(self.active,scroll=True)
        return "break"

    def move(self,step):
        if self.matches:
            self.highlight(min(len(self.matches)-1,max(0,self.active+step)),scroll=True)
        return "break"

    def index_at(self,event):
        x=event.x
        y=int(self.grid.canvasy(event.y))
        if not (0<=x<self.width and 0<=y<self.full):
            return -1
        if not (4<=x%self.cw<=self.cw-4 and 4<=y%self.rh<=self.rh-4):
            return -1
        i=(y//self.rh)*self.cols+x//self.cw
        return i if i<len(self.matches) else -1

    def hover(self,event):
        i=self.index_at(event)
        self.grid.configure(cursor="hand2" if i>=0 else "")
        self.highlight(i)

    def click(self,event):
        self.choose(self.index_at(event))

    def choose(self,index):
        if 0<=index<len(self.matches):
            self.accept(self.matches[index])
            self.close()
        return "break"
