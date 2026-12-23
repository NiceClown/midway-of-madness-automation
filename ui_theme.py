"""Shared style for the launcher and item picker."""
import tkinter as tk

BG="#10121b"
CARD="#1a1e2b"
INPUT="#282e40"
EDGE="#373e53"
INK="#f3f5fc"
MUTED="#b2bcd1"
GOLD="#ffcc76"
GREEN="#72dfba"
RED="#ff928d"
FONT="Segoe UI"


def label(parent,text,size=10,*,fg=INK,bold=False,**kw):
    return tk.Label(parent,text=text,fg=fg,bg=parent.cget("bg"),font=(FONT,size,"bold" if bold else "normal"),
                    anchor="w",bd=0,**kw)


def button(parent,text,cmd,*,primary=False,small=False):
    color=GOLD if primary else INPUT
    b=tk.Button(parent,text=text,command=cmd,fg=BG if primary else INK,bg=color,relief="flat",bd=0,
                activebackground="#ffd99a" if primary else EDGE,activeforeground=BG if primary else INK,
                padx=14,pady=6 if small else 10,cursor="hand2",takefocus=True,highlightthickness=0,
                disabledforeground="#69748d",font=(FONT,10 if small else 11,"bold"))
    b.bind("<Enter>",lambda e:b.config(bg=b.cget("activebackground")) if b["state"]!="disabled" else None)
    b.bind("<Leave>",lambda e:b.config(bg=color))
    return b
