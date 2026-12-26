"""Desktop Duplication for a fixed visible game area. No external runtime."""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import threading
import time
import uuid

import numpy as np

D3D11_SDK_VERSION = 7
D3D11_CREATE_DEVICE_BGRA_SUPPORT = 0x20
D3D11_USAGE_STAGING = 3
D3D11_CPU_ACCESS_READ = 0x20000
DXGI_FORMAT_B8G8R8A8_UNORM = 87
D3D11_MAP_READ = 1
DXGI_ERROR_WAIT_TIMEOUT = 0x887A0027

IID_IDXGIOutput1 = "00cddea8-939b-4b83-a340-a685226666cc"
IID_ID3D11Texture2D = "6f15aaf2-d208-4e89-9ab4-489535d34f9c"


class CaptureUnavailable(Exception):
    """The GPU path cannot be used. The caller must fall back to mss."""


def _guid(text):
    return C.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _method(obj, index):
    vtable = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    return vtable[index]


def _call(obj, index, restype, argtypes, *args):
    return C.WINFUNCTYPE(restype, C.c_void_p, *argtypes)(_method(obj, index))(obj, *args)


def _release(obj):
    if obj:
        _call(obj, 2, C.c_ulong, ())


def _query_interface(obj, iid):
    out = C.c_void_p()
    hr = _call(obj, 0, C.c_long, (C.c_void_p, C.POINTER(C.c_void_p)), iid, C.byref(out))
    if hr < 0 or not out.value:
        raise CaptureUnavailable("QueryInterface failed 0x%08x" % (hr & 0xffffffff))
    return out


class RECT(C.Structure):
    _fields_ = [("left", C.c_long), ("top", C.c_long), ("right", C.c_long), ("bottom", C.c_long)]


class DXGI_OUTPUT_DESC(C.Structure):
    _fields_ = [
        ("DeviceName", C.c_wchar * 32),
        ("DesktopCoordinates", RECT),
        ("AttachedToDesktop", W.BOOL),
        ("Rotation", C.c_int),
        ("Monitor", C.c_void_p),
    ]


class DXGI_OUTDUPL_POINTER_POSITION(C.Structure):
    _fields_ = [("Position", W.POINT), ("Visible", W.BOOL)]


class DXGI_OUTDUPL_FRAME_INFO(C.Structure):
    _fields_ = [
        ("LastPresentTime", C.c_longlong),
        ("LastMouseUpdateTime", C.c_longlong),
        ("AccumulatedFrames", W.UINT),
        ("RectsCoalesced", W.BOOL),
        ("ProtectedContentMaskedOut", W.BOOL),
        ("PointerPosition", DXGI_OUTDUPL_POINTER_POSITION),
        ("TotalMetadataBufferSize", W.UINT),
        ("PointerShapeBufferSize", W.UINT),
    ]


class D3D11_TEXTURE2D_DESC(C.Structure):
    _fields_ = [
        ("Width", W.UINT),
        ("Height", W.UINT),
        ("MipLevels", W.UINT),
        ("ArraySize", W.UINT),
        ("Format", W.UINT),
        ("SampleCount", W.UINT),
        ("SampleQuality", W.UINT),
        ("Usage", W.UINT),
        ("BindFlags", W.UINT),
        ("CPUAccessFlags", W.UINT),
        ("MiscFlags", W.UINT),
    ]


class D3D11_MAPPED_SUBRESOURCE(C.Structure):
    _fields_ = [("pData", C.c_void_p), ("RowPitch", W.UINT), ("DepthPitch", W.UINT)]


class D3D11_BOX(C.Structure):
    _fields_ = [(key,W.UINT) for key in ("left","top","front","right","bottom","back")]


def _check(hr, name):
    if hr < 0:
        raise CaptureUnavailable(f"{name} 0x{hr & 0xffffffff:08x}")


def _qpc(function):
    counter=C.c_longlong()
    if not function(C.byref(counter)):
        raise CaptureUnavailable("Performance counter unavailable")
    return counter.value


def _inside(rect, bounds):
    x,y,w,h=rect
    left,top,width,height=bounds
    return w>0 and h>0 and left<=x and top<=y and x+w<=left+width and y+h<=top+height


class DXGICapture:
    """Own all Direct3D objects on one thread. Never return a cached image."""

    def __init__(self, area):
        self.area=area
        self.device=self.context=self.duplication=None
        self.staging={}
        self.d3d=C.WinDLL("d3d11")
        self.dxgi=C.WinDLL("dxgi")
        self.d3d.D3D11CreateDevice.restype=C.c_long
        self.d3d.D3D11CreateDevice.argtypes=[
            C.c_void_p,C.c_int,C.c_void_p,W.UINT,C.c_void_p,W.UINT,W.UINT,
            C.POINTER(C.c_void_p),C.c_void_p,C.POINTER(C.c_void_p)]
        self.dxgi.CreateDXGIFactory1.restype=C.c_long
        self.dxgi.CreateDXGIFactory1.argtypes=[C.c_void_p,C.POINTER(C.c_void_p)]
        try:
            self._bind()
        except BaseException:
            self.close()
            raise

    def _bind(self):
        factory=C.c_void_p()
        _check(self.dxgi.CreateDXGIFactory1(_guid("770aae78-f26f-4dba-a829-253c83d1b387"),
                                             C.byref(factory)), "CreateDXGIFactory1")
        try:
            for a in range(32):
                adapter=C.c_void_p()
                if _call(factory,7,C.c_long,(W.UINT,C.POINTER(C.c_void_p)),a,C.byref(adapter))<0:
                    break
                try:
                    for i in range(32):
                        output=C.c_void_p()
                        if _call(adapter,7,C.c_long,(W.UINT,C.POINTER(C.c_void_p)),i,C.byref(output))<0:
                            break
                        try:
                            desc=DXGI_OUTPUT_DESC()
                            _check(_call(output,7,C.c_long,(C.POINTER(DXGI_OUTPUT_DESC),),
                                         C.byref(desc)), "GetDesc")
                            r=desc.DesktopCoordinates
                            bounds=(r.left,r.top,r.right-r.left,r.bottom-r.top)
                            if desc.AttachedToDesktop and _inside(self.area,bounds):
                                if desc.Rotation!=1:
                                    raise CaptureUnavailable("Rotated monitor")
                                self.bounds=bounds
                                self._duplicate(adapter,output)
                                return
                        finally:
                            _release(output)
                finally:
                    _release(adapter)
        finally:
            _release(factory)
        raise CaptureUnavailable("Game area is outside a single monitor")

    def _duplicate(self,adapter,output):
        self.device=C.c_void_p()
        self.context=C.c_void_p()
        _check(self.d3d.D3D11CreateDevice(adapter,0,None,D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                                         None,0,D3D11_SDK_VERSION,C.byref(self.device),
                                         None,C.byref(self.context)), "D3D11CreateDevice")
        out1=_query_interface(output,_guid(IID_IDXGIOutput1))
        self.duplication=C.c_void_p()
        try:
            _check(_call(out1,22,C.c_long,(C.c_void_p,C.POINTER(C.c_void_p)),
                         self.device,C.byref(self.duplication)), "DuplicateOutput")
        finally:
            _release(out1)

    def _buffer(self,w,h):
        key=w,h
        if key not in self.staging:
            # A full game area and a small HUD strip are the normal pair.
            if len(self.staging)>=2:
                _release(self.staging.pop(next(iter(self.staging))))
            desc=D3D11_TEXTURE2D_DESC(Width=w,Height=h,MipLevels=1,ArraySize=1,
                Format=DXGI_FORMAT_B8G8R8A8_UNORM,SampleCount=1,
                Usage=D3D11_USAGE_STAGING,CPUAccessFlags=D3D11_CPU_ACCESS_READ)
            buf=C.c_void_p()
            _check(_call(self.device,5,C.c_long,
                         (C.POINTER(D3D11_TEXTURE2D_DESC),C.c_void_p,C.POINTER(C.c_void_p)),
                         C.byref(desc),None,C.byref(buf)), "CreateTexture2D")
            self.staging[key]=buf
        return self.staging[key]

    def _copy(self,resource,rect):
        x,y,w,h=rect
        left,top,width,height=self.bounds
        texture=_query_interface(resource,_guid(IID_ID3D11Texture2D))
        try:
            desc=D3D11_TEXTURE2D_DESC()
            _call(texture,10,None,(C.POINTER(D3D11_TEXTURE2D_DESC),),C.byref(desc))
            if ((desc.Width,desc.Height)!=(width,height) or desc.SampleCount!=1
                    or desc.Format!=DXGI_FORMAT_B8G8R8A8_UNORM or not _inside(rect,self.bounds)):
                raise CaptureUnavailable(f"Desktop surface changed ({desc.Format})")
            dest=self._buffer(w,h)
            if rect==self.bounds:
                _call(self.context,47,None,(C.c_void_p,C.c_void_p),dest,texture)
            else:
                # Copy only this rectangle across the GPU / CPU boundary.
                box=D3D11_BOX(x-left,y-top,0,x-left+w,y-top+h,1)
                _call(self.context,46,None,
                      (C.c_void_p,W.UINT,W.UINT,W.UINT,W.UINT,C.c_void_p,W.UINT,C.POINTER(D3D11_BOX)),
                      dest,0,0,0,0,texture,0,C.byref(box))
            return dest
        finally:
            _release(texture)

    def _pixels(self,buf,w,h):
        import cv2
        mapped=D3D11_MAPPED_SUBRESOURCE()
        _check(_call(self.context,14,C.c_long,
                     (C.c_void_p,W.UINT,W.UINT,W.UINT,C.POINTER(D3D11_MAPPED_SUBRESOURCE)),
                     buf,0,D3D11_MAP_READ,0,C.byref(mapped)), "Map")
        try:
            if not mapped.pData or mapped.RowPitch<4*w:
                raise CaptureUnavailable("Invalid row pitch")
            data=(C.c_ubyte*(mapped.RowPitch*h)).from_address(mapped.pData)
            bgra=np.ndarray((h,w,4),dtype=np.uint8,buffer=data,strides=(mapped.RowPitch,4,1))
            # cvtColor allocates independent storage before the staging buffer is unmapped.
            return cv2.cvtColor(bgra,cv2.COLOR_BGRA2BGR)
        finally:
            _call(self.context,15,None,(C.c_void_p,W.UINT),buf,0)

    def read(self,rect,after):
        """Return (QPC, BGR) for a new presentation, or None while waiting."""
        if not _inside(rect,self.area):
            raise CaptureUnavailable("Invalid capture rectangle")
        info=DXGI_OUTDUPL_FRAME_INFO()
        resource=C.c_void_p()
        hr=_call(self.duplication,8,C.c_long,
                 (W.UINT,C.POINTER(DXGI_OUTDUPL_FRAME_INFO),C.POINTER(C.c_void_p)),
                 8,C.byref(info),C.byref(resource))
        if (hr & 0xffffffff)==DXGI_ERROR_WAIT_TIMEOUT:
            return None
        _check(hr,"AcquireNextFrame")
        try:
            stamp=info.LastPresentTime
            if not info.AccumulatedFrames or stamp<=after or stamp<=0:
                return None
            if not resource.value or info.ProtectedContentMaskedOut:
                raise CaptureUnavailable("Invalid desktop surface")
            buffer=self._copy(resource,rect)
        finally:
            _release(resource)
            _check(_call(self.duplication,14,C.c_long,()),"ReleaseFrame")
        return stamp,self._pixels(buffer,*rect[2:])

    def close(self):
        for buf in self.staging.values():
            _release(buf)
        self.staging.clear()
        for name in ("duplication","context","device"):
            _release(getattr(self,name))
            setattr(self,name,None)


def compatible_colors(candidate, reference):
    """Reject clipping / color shifts on the first visible shop before any action."""
    if candidate.shape!=reference.shape or candidate.dtype!=reference.dtype:
        return False
    # A few animated pixels outside the shop should not disable capture.
    stride=max(1,min(reference.shape[:2])//100)
    a=candidate[::stride,::stride].astype(np.int16)
    b=reference[::stride,::stride].astype(np.int16)
    mask=(b.max(axis=2)>24)&(b.min(axis=2)<230)
    if mask.sum()<max(16,mask.size//8):
        return False
    return bool((np.abs(a-b).max(axis=2)[mask]<=4).mean()>=.85)


class MSSCapture:
    """One fresh synchronous read per request, owned entirely by the worker.

    GDI does not expose presentation timestamps. Fence at the beginning of
    each read, then require the same visible changes as on the legacy path.
    """
    def __init__(self,area):
        from mss import MSS
        self.area=area
        self.full=MSS()
        self.hud=None
        self.counter=C.WinDLL("kernel32").QueryPerformanceCounter

    def read(self,rect,after):
        import cv2
        x,y,w,h=rect
        if not _inside(rect,self.area):
            raise CaptureUnavailable("Invalid capture rectangle")
        if rect!=self.area and self.hud is None:
            from mss import MSS
            self.hud=MSS()
        camera=self.full if rect==self.area else self.hud
        stamp=_qpc(self.counter)
        if stamp<=after:
            return None
        shot=camera.grab((x,y,x+w,y+h))
        return stamp,cv2.cvtColor(np.asarray(shot),cv2.COLOR_BGRA2BGR)

    def close(self):
        if self.hud is not None:
            self.hud.close()
        self.full.close()


class FrameStream:
    """Single-consumer asynchronous capture with at most one pending region.

    Each request has a generation. Events that can change the UI invalidate
    all buffered and in-flight work. Timestamps use the same QPC clock as DXGI.
    """

    def __init__(self,area,*,factory=DXGICapture,clock=None,frequency=None):
        if clock is None:
            kernel=C.WinDLL("kernel32")
            frequency=_qpc(kernel.QueryPerformanceFrequency)
            clock=lambda:_qpc(kernel.QueryPerformanceCounter)
        self.clock=clock
        self.frequency=frequency
        self.observed_at=0.0
        self.max_age=int(frequency*.065)
        self.area=tuple(area)
        self.cv=threading.Condition()
        self.closed=False
        self.error=None
        self.request=None
        self.packet=None
        self.last=0
        self.fence=0
        self.thread=threading.Thread(target=self._worker,args=(factory,),name="Shop capture",daemon=True)
        self.thread.start()

    def _worker(self,factory):
        source=None
        try:
            if factory in (DXGICapture,MSSCapture):
                user=C.WinDLL("user32")
                user.SetThreadDpiAwarenessContext(C.c_void_p(-4))
            source=factory(self.area)
            while True:
                with self.cv:
                    self.cv.wait_for(lambda:self.closed or
                                     (self.request is not None and self.packet is None))
                    if self.closed:
                        return
                    request=self.request
                    rect,minimum=request
                item=source.read(rect,minimum)
                if item is None:
                    continue
                stamp,frame=item
                if stamp<=minimum:
                    continue
                if (frame.dtype!=np.uint8 or frame.shape!=(rect[3],rect[2],3)
                        or (not frame[::12,::12].any() and not frame.any())):
                    raise CaptureUnavailable("Blank or invalid frame")
                frame.flags.writeable=False
                with self.cv:
                    if self.request is request and not self.closed:
                        self.packet=(stamp,frame)
                        self.cv.notify_all()
        except Exception as exc:
            with self.cv:
                self.error=str(exc) or type(exc).__name__
                self.cv.notify_all()
        finally:
            if source is not None:
                source.close()

    def invalidate(self):
        """Discard anything presented before the last mouse event."""
        with self.cv:
            self.fence=max(self.fence,self.clock())
            self.packet=self.request=None
            self.cv.notify_all()

    def prefetch(self,rect):
        rect=tuple(rect)
        if not _inside(rect,self.area):
            raise CaptureUnavailable("Requested area changed")
        with self.cv:
            if self.closed or self.error:
                raise CaptureUnavailable(self.error or "Capture closed")
            if self.request is None or self.request[0]!=rect:
                self.packet=None
                self.request=(rect,max(self.last,self.fence,self.clock()-self.max_age))
                self.cv.notify_all()

    def grab(self,rect,check,timeout=None):
        if timeout is None:
            timeout=.14 if self.last else 1.0
        deadline=time.perf_counter()+timeout
        while True:
            check()
            self.prefetch(rect)
            with self.cv:
                remaining=deadline-time.perf_counter()
                if remaining<=0:
                    raise CaptureUnavailable("Timed out waiting for a new presentation")
                if self.packet is None:
                    self.cv.wait(min(.006,remaining))
                    continue
                stamp,frame=self.packet
                self.packet=self.request=None
                now=self.clock()
                if stamp>now:
                    raise CaptureUnavailable("Invalid presentation timestamp")
                if stamp<=max(self.last,self.fence,now-self.max_age):
                    continue
                self.last=stamp
                self.observed_at=time.perf_counter()-(now-stamp)/self.frequency
                return frame

    def close(self):
        with self.cv:
            self.closed=True
            self.packet=self.request=None
            self.cv.notify_all()
        self.thread.join(timeout=.25)
