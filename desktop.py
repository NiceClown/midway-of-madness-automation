"""Foreground client-area capture. The dry path never creates an input device."""
from i18n import tr
import ctypes as ct
from ctypes import wintypes as wt
import threading
import time
import sys
import numpy as np
from ocr import Stop


class Screen:
    def __init__(self):
        if sys.platform != "win32":
            raise Stop(tr("Live capture requires Windows"))
        self.u = ct.WinDLL("user32",use_last_error=True)
        u = self.u
        # Per-thread coordinates only, without changing OS/display settings.
        u.SetThreadDpiAwarenessContext.argtypes = [ct.c_void_p]
        u.SetThreadDpiAwarenessContext.restype = ct.c_void_p
        self.dpi = u.SetThreadDpiAwarenessContext(ct.c_void_p(-4))
        u.GetForegroundWindow.restype = wt.HWND
        u.GetWindowTextW.argtypes = [wt.HWND,wt.LPWSTR,ct.c_int]
        u.GetClientRect.argtypes = [wt.HWND,ct.POINTER(wt.RECT)]
        u.ClientToScreen.argtypes = [wt.HWND,ct.POINTER(wt.POINT)]
        u.WindowFromPoint.argtypes = [wt.POINT]
        u.WindowFromPoint.restype = wt.HWND
        u.GetAsyncKeyState.restype = ct.c_short
        self.hwnd = None
        import os
        from samples import LOCAL
        self.stop_file = LOCAL / ("stop"+str(os.getpid()))
        self.abort = threading.Event()
        self.done = threading.Event()
        self.until = float("inf")
        from mss import mss
        self.camera = mss()
        self._region_camera = None
        threading.Thread(target=self._watch,daemon=True).start()

    def close(self):
        self.done.set()
        if self._region_camera is not None:
            self._region_camera.close()
        self.camera.close()
        if self.dpi:
            self.u.SetThreadDpiAwarenessContext(self.dpi)

    def _watch(self):
        while not self.done.wait(.01):
            if self.down(0x7b) or self.down(0x1b) or self.stop_file.exists():
                self.abort.set()
                return
            if self.hwnd and self.u.GetForegroundWindow()!=self.hwnd:
                self.abort.set()
                return

    def down(self, code):
        return bool(self.u.GetAsyncKeyState(code)&0x8000)

    def window(self):
        hwnd = self.u.GetForegroundWindow()
        buf = ct.create_unicode_buffer(256)
        self.u.GetWindowTextW(hwnd,buf,256)
        if not hwnd or buf.value != "Dota 2":
            raise Stop(tr("Dota 2 must be in the foreground"))
        rect, p = wt.RECT(), wt.POINT()
        if not self.u.GetClientRect(hwnd,ct.byref(rect)) or not self.u.ClientToScreen(hwnd,ct.byref(p)):
            raise Stop(tr("Cannot read the visible game area"))
        return hwnd,(p.x,p.y,rect.right,rect.bottom)

    def arm(self):
        print(tr("Open the shop in Dota 2. Press F8 to begin, F12 or Esc to cancel."),flush=True)
        limit=time.monotonic()+90
        # Discard an older press, including F8 held before the prompt.
        released=not bool(self.u.GetAsyncKeyState(0x77)&0x8000)
        while time.monotonic()<limit:
            self.check()
            state=self.u.GetAsyncKeyState(0x77)
            if released and state&0x8001:
                self.hwnd,self.area=self.window()
                print(tr("F8 received. Dota 2 window verified."),flush=True)
                return
            if not state&0x8000:
                released=True
            time.sleep(.005)
        raise Stop(tr("F8 not confirmed"))

    def check(self):
        if self.abort.is_set() or self.down(0x7b) or self.down(0x1b):
            raise Stop(tr("Emergency stop or focus lost"))
        if time.monotonic()>=self.until:
            raise Stop(tr("Time limit reached before next action"))
        if self.hwnd and self.window()!=(self.hwnd,self.area):
            raise Stop(tr("Game window, focus, size or position changed"))

    def capture_region(self,rect):
        """Transient HUD probe. Never use it alone to select a click."""
        self.check()
        x,y,w,h=self.area
        left,top,width,height=rect
        if min(left,top)<0 or min(width,height)<1 or left+width>w or top+height>h:
            raise Stop(tr("Region outside frame"))
        if self._region_camera is None:
            # A separate MSS instance keeps the full-size bitmap allocated.
            from mss import mss
            self._region_camera=mss()
        import cv2
        shot=self._region_camera.grab((x+left,y+top,x+left+width,y+top+height))
        frame=cv2.cvtColor(np.asarray(shot),cv2.COLOR_BGRA2BGR)
        self.check()
        return frame

    def capture(self):
        self.check()
        x,y,w,h=self.area
        if w<800 or h<600:
            raise Stop(tr("Game minimized"))
        import cv2
        shot=self.camera.grab((x,y,x+w,y+h))
        frame=cv2.cvtColor(np.asarray(shot),cv2.COLOR_BGRA2BGR)
        self.check()
        return frame


class Mouse:
    auto_park=True
    hold_seconds=.024
    def __init__(self,screen):
        self.screen=screen
        self.u=screen.u
        self.expected=None
        self.u.mouse_event.argtypes=[wt.DWORD,wt.DWORD,wt.DWORD,wt.DWORD,ct.c_size_t]

    def check(self):
        self.screen.check()
        if any(self.screen.down(k) for k in (1,2,4,0x10,0x11,0x12)):
            raise Stop(tr("User input detected. Mouse button or modifier held"))
        if self.expected is not None:
            p=wt.POINT()
            if not self.u.GetCursorPos(ct.byref(p)) or max(abs(p.x-self.expected[0]),abs(p.y-self.expected[1]))>3:
                raise Stop(tr("User moved the cursor"))

    def move(self,point):
        self.check()
        a,b,w,h=self.screen.area
        x,y=point
        dest=(a+x,b+y)
        if not (0<=x<w and 0<=y<h) or self.u.WindowFromPoint(wt.POINT(*dest))!=self.screen.hwnd:
            raise Stop(tr("Point outside Dota 2 or covered by another window"))
        # A cursor warp alone can leave the in-game hover on the last slot.
        # Send a standard motion event at the same absolute virtual-desktop
        # location. Validate the foreground window and pixel before any click.
        if getattr(self,"move_event",False):
            ax,ay=(int((v-self.u.GetSystemMetrics(origin)+.5)*65536/self.u.GetSystemMetrics(extent))
                   for v,origin,extent in ((dest[0],76,78),(dest[1],77,79)))
            if not (0<=ax<65536 and 0<=ay<65536):
                raise Stop(tr("Point outside desktop"))
            self.u.mouse_event(0xC001,ax,ay,0,0)
        elif not self.u.SetCursorPos(*dest):
            raise Stop(tr("Could not position the cursor"))
        self.expected=dest
        self.check()

    def wheel_down(self):
        self.check()
        if not self.expected or self.u.WindowFromPoint(wt.POINT(*self.expected))!=self.screen.hwnd:
            raise Stop(tr("Another window covers the shop"))
        self.u.mouse_event(0x0800,0,0,(-120)&0xffffffff,0)

    def click(self,button):
        self.check()
        if not self.expected or self.u.WindowFromPoint(wt.POINT(*self.expected))!=self.screen.hwnd:
            raise Stop(tr("Another window covers the click target"))
        down,up={"left":(2,4),"right":(8,16)}[button]
        try:
            self.u.mouse_event(down,0,0,0,0)
            time.sleep(self.hold_seconds)
        finally:
            self.u.mouse_event(up,0,0,0,0)
