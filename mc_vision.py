"""Screen evidence only. Independent of the learned model and actor."""
from pathlib import Path
import time,subprocess,re,ctypes
import cv2,numpy as np
from mc_contracts import hotbar
cv2.setNumThreads(1)
ROOT=Path(__file__).resolve().parent/'autoplay'
REFERENCE=cv2.imread(str(ROOT/'questbook-proof.png'))[:,:,::-1].copy()
def save_view(name,rgb):
    p=ROOT/'proof';p.mkdir(exist_ok=True)
    if not cv2.imwrite(str(p/(name+'.png')),rgb[:,:,::-1]):raise IOError(name)
def panel(rgb):
    # Look for the exact multicoloured Project Infinity logotype, not a darkened HUD alone.
    h,w=rgb.shape[:2];target=REFERENCE[33:191,263:587]
    best=0.
    for width in dict.fromkeys([round(w*.305),round(w*.381),round(h*.703),324,488,648,781,972,1300]):
        if width>w or width<100:continue
        tmp=cv2.resize(target,(width,round(width*158/324)))
        if tmp.shape[0]>h:continue
        region=rgb[:min(h,int(h*.73)),max(0,(w-width)//2-100):min(w,(w+width)//2+100)]
        if min(np.array(region.shape)-np.array(tmp.shape))<0:continue
        best=max(best,float(cv2.minMaxLoc(cv2.matchTemplate(region,tmp,cv2.TM_CCOEFF_NORMED))[1]))
        if best>.8:break
    return best
def hud(rgb):
    h,w=rgb.shape[:2];found=[]
    for s in range(1,7):
        k=hotbar(rgb,s)
        if k<0:continue
        hearts=rgb[h-41*s:h-29*s,w//2-93*s:w//2-8*s]
        red=(hearts[:,:,0]>135)&(hearts[:,:,1]<90)&(hearts[:,:,2]<95)
        if red.mean()>.035:found.append((s,k))
    return found[0] if len(found)==1 else None
def death_text(text):
    norm=re.sub('[^a-z]','',text.lower())
    return all(v in norm for v in ('youdied','respawn','titlescreen'))
def ocr(rgb):
    data=cv2.imencode('.png',rgb[:,:,::-1])[1].tobytes()
    cmd=[r'C:\Program Files\Tesseract-OCR\tesseract.exe','stdin','stdout','--psm','11']
    return subprocess.run(cmd,input=data,capture_output=True,timeout=5,creationflags=0x08000000).stdout.decode(errors='replace')
def death(rgb):
    h,w=rgb.shape[:2]
    area=rgb[:h*4//5,w//5:w*4//5]
    white=cv2.cvtColor((255*(area.min(2)<175)).astype('u1'),cv2.COLOR_GRAY2RGB)
    return death_text(ocr(white)) or death_text(ocr(area))
def snapshot(title='Minecraft'):
    from mc_screen import foreground,grab
    import mss
    ctypes.windll.user32.SetProcessDPIAware()
    h=foreground(title)
    if not h:raise RuntimeError('Minecraft not in foreground')
    with mss.mss() as cam:
        f=grab(cam,h,0,1)
        if not f:raise RuntimeError('Minecraft obstructed')
        return f.pixels.copy()
if __name__=='__main__':
    x=snapshot();save_view('inspection',x)
    print(x.shape,'hud',hud(x),'quest',panel(x),'slots',[hotbar(x,s) for s in range(1,7)])

