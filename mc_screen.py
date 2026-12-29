"""Foreground-only Windows reader. No window activation or output APIs."""
import ctypes as C
from ctypes import wintypes as W
import time
import win32gui as gui,win32process
import psutil
import numpy as np
from mc_contracts import Frame,hotbar,Font
from mc_world import KEYS,code

u=C.windll.user32
class Device(C.Structure):
    _fields_=[('page',W.USHORT),('usage',W.USHORT),('flags',W.DWORD),('target',W.HWND)]
class Header(C.Structure):
    _fields_=[('kind',W.DWORD),('size',W.DWORD),('device',W.HANDLE),('param',W.WPARAM)]
class Mouse(C.Structure):
    _fields_=[('flags',W.USHORT),('buttons',W.DWORD),('raw',W.DWORD),('x',W.LONG),('y',W.LONG),('extra',W.DWORD)]
class Keyboard(C.Structure):
    _fields_=[('scan',W.USHORT),('flags',W.USHORT),('reserved',W.USHORT),('vk',W.USHORT),('msg',W.UINT),('extra',W.DWORD)]
u.GetRawInputData.argtypes=[W.HANDLE,W.UINT,W.LPVOID,C.POINTER(W.UINT),W.UINT]
u.GetRawInputData.restype=W.UINT

def foreground(title):
    try:
        h=gui.GetForegroundWindow()
        if not h or gui.IsIconic(h) or gui.GetClassName(h) not in ('GLFW30','LWJGL'):return None
        if title.casefold() not in gui.GetWindowText(h).casefold():return None
        pid=win32process.GetWindowThreadProcessId(h)[1]
        if psutil.Process(pid).name().lower() not in ('javaw.exe','java.exe'):return None
        return h
    except (psutil.Error,gui.error):return None

class Listener:
    def __init__(self):
        self.target=None;self.reset()
        wc=gui.WNDCLASS();wc.lpszClassName='ArloMCReadOnly'
        wc.lpfnWndProc=self.event;wc.hInstance=0
        self.atom=gui.RegisterClass(wc)
        self.window=gui.CreateWindow(self.atom,'',0,0,0,0,0,0,0,0,None)
    def reset(self):
        self.keys=set();self.mouse=[0,0,0];self.bad=False
    def attach(self,h):
        self.target=None
        gui.PumpWaitingMessages()
        devices=(Device*2)(*[Device(1,k,0x100 if h else 1,self.window if h else None) for k in (2,6)])
        if not u.RegisterRawInputDevices(devices,2,C.sizeof(Device)):raise C.WinError()
        self.reset();self.target=h
    def event(self,h,msg,w,l):
        if msg==255 and self.target and gui.GetForegroundWindow()==self.target:
            try:
                buf=C.create_string_buffer(256);n=W.UINT(256);off=C.sizeof(Header)
                got=u.GetRawInputData(l,0x10000003,buf,C.byref(n),off)
                if got!=n.value or got<off+16:raise ValueError()
                kind=Header.from_buffer(buf).kind
                if kind==0:
                    m=Mouse.from_buffer(buf,off)
                    if m.flags&1:self.bad=True
                    self.mouse[0]+=m.x;self.mouse[1]+=m.y
                    if m.buttons&1024:self.mouse[2]+=C.c_short(m.buttons>>16).value
                    for flag,key in ((1,1),(4,2),(16,4)):
                        if m.buttons&flag:self.keys.add(key)
                elif kind==1:
                    k=Keyboard.from_buffer(buf,off)
                    if not k.flags&1 and k.vk in KEYS:self.keys.add(k.vk)
            except Exception:self.bad=True
        return gui.DefWindowProc(h,msg,w,l)
    def interval(self):
        gui.PumpWaitingMessages()
        if gui.GetForegroundWindow()!=self.target or self.bad:
            self.reset();return None
        a=code([int(v in self.keys or bool(u.GetAsyncKeyState(v)&0x8000)) for v in KEYS],*self.mouse)
        self.reset();return a

def grab(camera,h,seq,epoch,*,packed=False):
    x,y=gui.ClientToScreen(h,(0,0));_,_,w,height=gui.GetClientRect(h)
    if w<320 or height<180 or gui.GetForegroundWindow()!=h:return None
    # Reject covered/minimized client regions and changes of focus during capture.
    if any(gui.WindowFromPoint((x+i,y+j))!=h for i,j in [(8,8),(w-9,8),(8,height-9),(w-9,height-9),(w//2,height//2)]):return None
    bgra=np.asarray(camera.grab(dict(left=x,top=y,width=w,height=height)))
    if packed:
        import cv2
        rgb=cv2.cvtColor(bgra,cv2.COLOR_BGRA2RGB)
    else:
        rgb=bgra[:,:,2::-1]
    if gui.GetForegroundWindow()!=h:return None
    return Frame(seq,time.monotonic(),rgb,None,epoch)

def read_labels(frame,reader,scale=2):
    # Optional M1A eyes.Font instance initialized with owner-provided PNG bytes only.
    # Do not discover game fonts or inspect JARs. No OCR strings enter the replay.
    if reader is not None:
        if not isinstance(reader,Font):raise TypeError('Expected M1A pixel reader')
        return reader.read(frame.pixels,scale=scale)
    return []

def read(frame):

    import cv2
    rgb=frame.pixels
    slots={hotbar(rgb,s) for s in range(1,7)}-{-1}
    slot=next(iter(slots)) if len(slots)==1 else -1
    small=cv2.resize(rgb,(64,36),interpolation=cv2.INTER_AREA)
    return small,slot

