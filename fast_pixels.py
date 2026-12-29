"""Optional native capture with the same region, focus and cover checks as MSS."""
import ctypes as C,time
from pathlib import Path
import numpy as np,cv2
P=C.c_void_p
try:
    dll=C.CDLL(str(Path(__file__).with_name("mc_pixels.dll")))
    dll.start_camera.argtypes=[P]
    dll.start_camera.restype=P
    dll.release_camera.argtypes=[P]
    dll.release_camera.restype=None
    dll.pixels.argtypes=[P,P,C.c_int,C.c_int,P]
    dll.tiny.argtypes=[P,P]
    dll.tiny.restype=None
except (AttributeError,OSError):
    dll=None

def small(x):
    if dll and x.shape==(1387,2560,3) and x.dtype==np.uint8 and x.flags.c_contiguous:
        out=np.empty((36,64,3),dtype=np.uint8)
        dll.tiny(x.ctypes.data,out.ctypes.data)
        return out
    return cv2.resize(x,(64,36),interpolation=cv2.INTER_AREA)

class Camera:
    def __init__(self,h,fallback):
        self.h,self.fallback=h,fallback
        self.ptr=dll.start_camera(h) if dll else None
        self.good=self.missed=0
        self.buf=np.empty((1387,2560,4),np.uint8)
    def close(self):
        if self.ptr:
            dll.release_camera(self.ptr)
            self.ptr=None
    def grab(self,r):
        if self.ptr and (r['width'],r['height'])==(2560,1387):
            rc=dll.pixels(self.ptr,self.h,r['left'],r['top'],self.buf.ctypes.data)
            if rc==1:
                self.good+=1
                return self.buf
            self.missed+=1
            if rc<0:self.close()
        return self.fallback.grab(r)

