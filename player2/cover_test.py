"""Non-activating visual interruption test, no keyboard or mouse events."""
import win32gui as g,win32con as c,ctypes,time,json
from pathlib import Path
ctypes.windll.user32.SetProcessDPIAware()
status=Path(__file__).with_name("status.json")
def read():return json.loads(status.read_text())
h=g.GetForegroundWindow()
assert g.GetClassName(h)=='GLFW30'
for _ in range(200):
    if read()['mode']=='playing' and read()['steps']>=1:break
    time.sleep(.08)
else:raise TimeoutError('no active controller')
x,y=g.ClientToScreen(h,(1220,673))
w=g.CreateWindowEx(0x08000000|c.WS_EX_TOPMOST|c.WS_EX_TOOLWINDOW,'Static','ARLO guard test',c.WS_POPUP|c.SS_CENTER,x,y,120,40,0,0,0,None)
try:
    g.ShowWindow(w,c.SW_SHOWNOACTIVATE)
    time.sleep(1.5)
    a=read();assert g.GetForegroundWindow()==h and a['mode']=='waiting for unobstructed viewport',a
    time.sleep(1)
    assert read()['steps']==a['steps']
finally:g.DestroyWindow(w)
time.sleep(4)
b=read()
print(a['run'],a['steps'],b['steps'],b['mode'])
assert a['pid']==b['pid'] and b['steps']>a['steps']
