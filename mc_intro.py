"""Projected Infinity intro page. Accept only the known three-node layout."""
from mc_vision import *
def layout(rgb):
    if panel(rgb)<.8:return []
    h,w=rgb.shape[:2]
    x0=w//2-int(w*.23);y0=int(h*.43)
    roi=rgb[y0:,x0:w-x0]
    gray=cv2.cvtColor(roi,cv2.COLOR_RGB2GRAY)
    circles=cv2.HoughCircles(gray,cv2.HOUGH_GRADIENT,1,max(30,int(w*.052)),param1=80,param2=25,minRadius=max(11,int(w*.014)),maxRadius=int(w*.028))
    if circles is None:return []
    pts=sorted((round(x)+x0,round(y)+y0,round(r)) for x,y,r in circles[0])
    if len(pts)!=3:return []
    (x1,y1,r),(x,y,rr),(x2,y2,r2)=pts
    if max(abs(x-w/2),abs(y1-y),abs(y2-y),abs(x2+x1-2*x))>r*.33:return []
    if not 3.15*r<x-x1<4*r or max(abs(rr-r),abs(r2-r))>r*.2:return []
    return pts
def green(im,point):
    x,y,r=point
    v=im[y-round(1.18*r):y-round(.33*r),x+round(.24*r):x+round(1.2*r)].astype('i2')
    return float(((v[:,:,1]>115)&(v[:,:,1]-v[:,:,2]>65)&(v[:,:,1]-v[:,:,0]>22)).mean())
def done(im,point):return green(im,point)>.055
def fresh(im,point):
    x,y,r=point
    roi=im[y-r//2:y+r//2,x-r//2:x+r//2]
    return green(im,point)<.01 and roi.min(axis=2).max()>200 and np.mean(roi.std(axis=2))<30
def read_proof(ref):
    return cv2.imread(str(ROOT/'proof'/(ref+'.png')))[:,:,::-1].copy()
def reconcile(ledger,goal,current):
    log=ledger.db.execute('SELECT body FROM journal WHERE id=? ORDER BY seq DESC LIMIT 1',(goal,)).fetchone()
    if not log:return False
    import json
    j=json.loads(log[0]);ref=j['after']['ref']
    if j['action']['binding']!='.' or not ref.endswith('-quest-after'):return False
    pre=read_proof(j['before']['ref'])
    post=[read_proof(ref.replace('-after','-confirm')),read_proof(ref),current]
    if not hud(pre) or panel(pre)>.5 or not all(layout(x) and not hud(x) for x in post):return False
    with ledger.e.atomic():
        ledger.db.execute("UPDATE goals SET step=1,proof=? WHERE id=?",(ref,goal))
        ledger.e.mark(goal,'verified','Rechecked both frames and live screen: logo plus three aligned quest nodes')
    return True

def verify_tick(a,b,point):
    return done(a,point) and done(b,point) and panel(a)>.8 and panel(b)>.8
def complete(ledger,frame,guard,proof,token):
    import win32gui as gui,win32api as api
    from mc_screen import foreground
    from mc_promote import atomic,A
    db=ledger.db
    db.execute("CREATE TABLE IF NOT EXISTS intro(world TEXT, node INTEGER, status TEXT, proof TEXT, PRIMARY KEY(world,node))")
    report=[]
    for _ in range(3):
        rgb=frame();pts=layout(rgb)
        if not pts:
            row=db.execute("SELECT node,proof FROM intro WHERE world=? AND status='unknown'",(ledger.world,)).fetchone()
            if not row:break
            i,prev=row
            pts=layout(read_proof(prev.replace('-after','-before')))
            if not pts or not click_task(ledger,frame,guard,proof,token,i,pts[i]):break
            continue
        remaining=[i for i,point in enumerate(pts) if fresh(rgb,point)]
        if not remaining:break
        i=remaining[0];point=pts[i]
        if db.execute('SELECT 1 FROM intro WHERE world=? AND node=?',(ledger.world,i)).fetchone():break
        guard()
        window=foreground('Singleplayer')
        if not window:raise RuntimeError('No singleplayer window')
        x,y,r=point
        target=gui.ClientToScreen(window,(x,y))
        proof('node%d-before'%i,rgb)
        guard();api.SetCursorPos(target);time.sleep(.27)
        hovering=frame()
        if panel(hovering)<.8 or gui.WindowFromPoint(target)!=window or api.GetCursorPos()!=target:break
        if not fresh(hovering,point):break
        db.execute('INSERT INTO intro VALUES(?,?,?,?)',(ledger.world,i,'pending',token))
        guard()
        try:api.mouse_event(2,0,0);time.sleep(.055)
        finally:api.mouse_event(4,0,0)
        time.sleep(.6);guard()
        api.SetCursorPos(gui.ClientToScreen(window,(x,y+int(r*1.7))))
        time.sleep(.32);a=frame();time.sleep(.25);b=frame()
        proof('node%d-confirm'%i,a);ref=proof('node%d-after'%i,b)
        ok=verify_tick(a,b,point)
        db.execute('UPDATE intro SET status=?,proof=? WHERE world=? AND node=?',('verified' if ok else 'unknown',ref,ledger.world,i))
        report.append(dict(node=i,green=[green(rgb,point),green(a,point),green(b,point)],verified=ok,proof=ref))
        atomic(A/'proof'/(token+'-nodes.json'),report)
        if not ok and not click_task(ledger,frame,guard,proof,token,i,point):break
    print('Intro',report)


def detail(im):
    # Read only the visible FTB task dialog. No generic click on arbitrary modals.
    h,w=im.shape[:2]
    if (w,h)!=(2560,1387):return None
    x=im[320:670,1350:1780].astype('i2')
    mask=((x[:,:,0]>180)&(x[:,:,1]<130)&(x[:,:,2]<130)).astype('u1')
    crosses=[(1350+int(l+w//2),320+int(t+h//2)) for l,t,w,h,a in cv2.connectedComponentsWithStats(mask)[2][1:] if 10<=w<=16 and 10<=h<=16 and 70<a<130]
    if len(crosses)!=1:return None
    cx,cy=crosses[0]
    header=ocr(im[cy-28:cy+105,2520-cx:cx+28]).lower()
    if 'task' not in header or 'reward' not in header:return None
    c=cv2.HoughCircles(cv2.cvtColor(im[cy+23:cy+102,930:1235],cv2.COLOR_RGB2GRAY),cv2.HOUGH_GRADIENT,1,27,param1=70,param2=18,minRadius=11,maxRadius=18)
    if c is None or len(c[0])!=1:return None
    x,y,r=c[0,0]
    x=int(x)+930;y=int(y)+cy+23
    if abs(x-(1911-cx*.5))>12 or abs(y-cy-66)>6:return None
    return (x,y),header,(cx,cy)
def click_task(ledger,frame,guard,proof,token,i,point):
    from mc_screen import foreground
    import win32api as api,win32gui as gui
    from mc_promote import A,atomic
    from mc_world import KEYS,evidence
    import json
    window=foreground('Singleplayer')
    before=frame();task=detail(before)
    if not task:return False
    pos,header,close=task
    if ('project infinity','customization','credits')[i] not in header:return False
    row=ledger.db.execute("SELECT status FROM intro WHERE world=? AND node=?",(ledger.world,i)).fetchone()
    if not row or row[0] not in ('pending','unknown'):return False
    target=gui.ClientToScreen(window,pos)
    proof('task%d-before'%i,before)
    guard();api.SetCursorPos(target);time.sleep(.24)
    hovered=frame()
    if not np.array_equal(before[close[1]-6:close[1]+6,close[0]-6:close[0]+6],hovered[close[1]-6:close[1]+6,close[0]-6:close[0]+6]):return False
    if np.mean(np.abs(before[pos[1]-9:pos[1]+9,pos[0]-9:pos[0]+9].astype('f')-hovered[pos[1]-9:pos[1]+9,pos[0]-9:pos[0]+9]))>25:return False
    guard()
    ledger.db.execute('UPDATE intro SET status=? WHERE world=? AND node=?',('task-pending',ledger.world,i))
    f=[];ts=[];a=[]
    for j in range(13):
        start=time.monotonic()
        guard()
        if j==3:
            if api.GetCursorPos()!=target or gui.WindowFromPoint(target)!=window:raise RuntimeError('Pointer changed')
            try:api.mouse_event(2,0,0);time.sleep(.05)
            finally:api.mouse_event(4,0,0)
        v=frame()
        f.append(cv2.resize(v,(64,36),interpolation=cv2.INTER_AREA));ts.append(round(time.monotonic()*1000))
        if j:
            k=np.zeros(len(KEYS)+3,'f')
            if j==3:k[KEYS.index(1)]=1
            a.append(k)
        time.sleep(max(.001,.11-(time.monotonic()-start)))
    f=np.stack(f);a=np.stack(a)
    np.savez_compressed(A/'experience'/(token+'-task%d.npz'%i),rgb=f,ms=ts,actions=a,outcomes=evidence(f,a),sha=ledger.e.cap.version,world=ledger.world)
    guard();api.SetCursorPos(gui.ClientToScreen(window,(1210,714)));time.sleep(.25)
    v=frame();proof('task%d-result'%i,v)
    if detail(v) and detail(v)[2]==close:
        # Close only the verified dialog via its red X.
        target=gui.ClientToScreen(window,close)
        guard();api.SetCursorPos(target);time.sleep(.18);guard()
        if gui.WindowFromPoint(target)!=window or api.GetCursorPos()!=target:return False
        try:api.mouse_event(2,0,0);time.sleep(.05)
        finally:api.mouse_event(4,0,0)
        time.sleep(.4)
    a=frame();time.sleep(.24);b=frame()
    proof('task%d-confirm'%i,a);ref=proof('task%d-after'%i,b)
    success=verify_tick(a,b,point)
    ledger.db.execute('UPDATE intro SET status=?,proof=? WHERE world=? AND node=?',('verified' if success else 'unconfirmed',ref,ledger.world,i))
    print('Task',i,header[:65].strip(),'green',green(a,point),green(b,point),'verified',success,ref)
    return success


