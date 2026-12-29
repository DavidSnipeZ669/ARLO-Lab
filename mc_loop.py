"""Visual quest frontier. No command console, file access to the game, or network."""
from mc_chapters import selected,match,read_proof,move,foreground,gui,api,baby_dialog,pinned
from mc_vision import cv2,np,time,ocr,hud,death
from mc_world import KEYS,evidence,disk
from mc_promote import A,atomic
import hashlib,json,ctypes,os
from pathlib import Path
def locate(x,t,box,cut=.84):
    l,u,r,b=box
    y=x[u:b,l:r]
    if any(i<j for i,j in zip(y.shape,t.shape)):return
    _,v,_,(i,j)=cv2.minMaxLoc(cv2.matchTemplate(y,t,cv2.TM_CCOEFF_NORMED))
    if v>=cut:return (l+i+t.shape[1]//2,u+j+t.shape[0]//2)
ref=read_proof('6389cac9c13e-begin-dialog')
tick=ref[579:605,1163:1189]
cross=ref[518:532,1463:1477]
def dialog(x):
    p=locate(x,cross,(1330,100,2000,870),.91)
    if p:
        u,v=p
        if locate(x,ref[547:563,1084:1204],(2560-u-30,v+14,1290,v+51),.72):return p
def nearby(x,p,r=30):
    u,v=p
    return x[v-r:v+r,u-r:u+r]
def mapview(x):
    return pinned(x) and (selected(x,'The Beginning') or locate(x,read_proof('8a367491a432-7-after')[156:183,6:260],(0,80,338,300),.88) is not None)
def small(x):return cv2.resize(x,(64,36),interpolation=cv2.INTER_AREA)
def play(ledger,frame,authorize,proof,token,loop,meta,recover_map=None):
    s=Pilot(ledger,frame,authorize,proof,token,meta)
    s.recover_map=recover_map

    for i in range(loop if loop>0 else 10**9):
        s.index=i
        if not s.step():break

class Session:
    def __init__(self,ledger,frame,guard,proof,token,meta):
        self.ledger,self.frame,self.guard,self.proof,self.token,self.meta=ledger,frame,guard,proof,token,meta
        self.path=A/('quest-'+hashlib.sha256(ledger.world.encode()).hexdigest()[:12]+'.json')
        self.state=json.loads(self.path.read_text()) if self.path.exists() else dict(world=ledger.world,finished=[],failures={},phase='survey')
        self.n=0
    def log(self,event,**info):
        self.state.update(info)
        atomic(self.path,self.state)
        print(event,info,flush=True)
        with (A/'quest-events.jsonl').open('a') as out:out.write(json.dumps(dict(run=self.token,at=time.time(),event=event,**info))+'\n')
    def see(self,tag='screen'):
        x=self.frame()
        if not hud(x) and not pinned(x) and not dialog(x) and death(x) and death(self.frame()):
            self.ledger.life(dead=True);self.log('death',phase='retired' if self.ledger.life()>=10 else 'dead')
            raise RuntimeError('Death detected')
        if hud(x):self.ledger.life(alive=True)
        self.n+=1
        self.log('observe',screen=self.proof(str(self.n)+'-'+tag,x))
        return x
    def act(self,key=1,pt=None,delta=None,hold=.06,require=None,sneak=False,jump=False):
        if not disk():raise RuntimeError('disk reserve')
        if pt:move(pt,self.guard)
        self.guard()
        view=self.frame()
        if require and not require(view):raise RuntimeError('Changed observation')
        self.n+=1
        ident=self.token+'-'+str(self.n).zfill(4)
        self.log('intent',intent=[key,pt,delta,hold],clip=ident)
        times=[];frames=[];acts=[];down=False
        def sample(on=False):
            x=self.frame();times.append(time.monotonic_ns()//1000000);frames.append(small(x))
            if len(frames)>1:
                a=np.zeros(len(KEYS)+3,'f')
                if on and jump:a[KEYS.index(32)]=1
                if on and sneak:a[KEYS.index(160)]=1
                if on and key in KEYS:a[KEYS.index(key)]=1
                if on and delta:a[-3:-1]=delta
                acts.append(a)
            return x
        def release():
            if key in (1,2):api.mouse_event(4 if key==1 else 16,0,0)
            elif key:api.keybd_event(key,api.MapVirtualKey(key,0),10,0)
        sample()
        time.sleep(.08)
        view=sample()
        self.guard()
        if require and not require(view):raise RuntimeError('Stale dispatch')
        if pt:
            w=foreground('Singleplayer');pos=gui.ClientToScreen(w,pt)
            if api.GetCursorPos()!=pos or gui.WindowFromPoint(pos)!=w:raise RuntimeError('Pointer moved')
        enrolled=foreground("Singleplayer")
        start=time.monotonic();stamp=time.monotonic_ns()//1000000
        try:
            if jump:api.keybd_event(32,57,8,0)
            if sneak:api.keybd_event(160,42,8,0);time.sleep(.07)
            if delta:
                for j in range(6):
                    if not foreground('Singleplayer') or (A/'STOP').exists() or api.GetAsyncKeyState(119)<0:raise RuntimeError('Stopped')
                    api.mouse_event(1,*[round(v*(j+1)/6)-round(v*j/6) for v in delta]);time.sleep(.012)
            elif key in (1,2):down=True;api.mouse_event(2 if key==1 else 8,0,0)
            elif key:down=True;api.keybd_event(key,api.MapVirtualKey(key,0),8,0)
            while time.monotonic()-start<hold:
                time.sleep(.025)
                if ctypes.windll.user32.GetAsyncKeyState(119)&32768 or (A/'STOP').exists() or not foreground('Singleplayer'):raise RuntimeError('Stopped')
                if hold>.2 and time.monotonic_ns()//1000000-times[-1]>78:
                    if not hud(sample(True)) or foreground('Singleplayer')!=enrolled:raise RuntimeError('HUD lost')
        finally:
            try:
                if down:release()
            finally:
                if jump:api.keybd_event(32,57,10,0)
                if sneak:api.keybd_event(160,42,10,0)
        end=time.monotonic_ns()//1000000
        sample(True)
        for j in range(9):
            time.sleep(.08);x=sample()
        f=np.stack(frames);a=np.stack(acts)
        dest=A/'experience'/(ident+'.npz')
        with dest.with_suffix('.part').open('wb') as out:
            np.savez_compressed(out,rgb=f,actions=a,ms=times,outcomes=evidence(f,a),sha=self.meta['sha'],world=self.ledger.world,
                                event_ms=[stamp,end],key=key,jump=jump,sneak=sneak,point=pt or [-1,-1],eligible=key in KEYS or bool(delta))
        os.replace(dest.with_suffix('.part'),dest)
        return self.see('after')
def frontier(x):
    # Detect light, unlocked circular quest borders independently of item art.
    a=x[55:1250,360:2240]
    gray=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY)
    mask=((a.max(2)-a.min(2)<15)&(gray>=143)).astype('f')
    template=read_proof('loop-initial')[822:874,1240:1292]
    ring=np.zeros((52,52),'u1');cv2.circle(ring,(26,26),22,1,5)
    resp=cv2.matchTemplate(a,template,cv2.TM_CCOEFF_NORMED,mask=ring)
    resp[~np.isfinite(resp)]=0
    ys,xs=np.where((resp==cv2.dilate(resp,np.ones((31,31),'u1')))&(resp>.68))
    return [(int(i)+386,int(j)+81,round(float(resp[j,i]),3)) for i,j in zip(xs,ys)]

badge=read_proof('b11bf652c6ff-6-after')[574:590,1362:1378]
def checked(x,p):
    a=nearby(x,p,20).astype('i2')
    return ((a[:,:,1]>160)&(a[:,:,1]-a[:,:,0]>45)&(a[:,:,1]-a[:,:,2]>70)).sum()>28
def text(x):
    c=dialog(x)
    if not c:return ''
    u,v=c
    return ' '.join(ocr(x[v-15:1387-v+25,2560-u-12:u+12]).lower().split())
def task_centers(x):
    c=dialog(x)
    if not c:return []
    u,v=c
    l=2560-u-10
    roi=x[v+45:v+88,l:1278].astype('i2')
    mask=((roi.max(2)>90)&(roi.mean(2)>75)).sum(0)>3
    peaks=np.flatnonzero(mask)
    if not len(peaks):return []
    groups=np.split(peaks,np.flatnonzero(np.diff(peaks)>5)+1)
    return [(int(l+(g[0]+g[-1])//2),v+67) for g in groups if len(g)>7]
def green_ground(x):
    a=x[240:500,1000:1510].astype('i2')
    return (a[:,:,1]>a[:,:,2]+25).mean()>.35
def green_center(x):
    a=nearby(x,(1280,693),50).astype('i2')
    return (a[:,:,1]>a[:,:,2]+25).mean()>.6


def label(x):
    roi=x[3:28,1010:1550]
    return ocr(cv2.cvtColor((255*(roi.min(2)<180)).astype('u1'),cv2.COLOR_GRAY2RGB)).lower().strip()


def pebble(x):
    t=read_proof('a2f1e1a883c0-7-after')[1352:1367,1347:1368]
    return locate(x,t,(1096,1343,1464,1387),.85)
def amount(x,slot):
    cx,cy=slot
    t=read_proof('64ef87373481-3-after')[1367:1381,1354:1376]
    return 64 if match(x[1367:1381,cx-3:cx+19],t)>.97 else None


def read_lines(x):
    import subprocess
    a=cv2.resize(((x.min(2)<175)*255).astype('u1'),None,fx=2,fy=2,interpolation=0)
    return subprocess.run([r'C:\Program Files\Tesseract-OCR\tesseract.exe','stdin','stdout','--psm','6'],input=cv2.imencode('.png',a)[1].tobytes(),capture_output=True,timeout=4,creationflags=0x08000000).stdout.decode(errors='replace').lower()


invref=read_proof('ca504fea135e-10-after')
def inventory(x):return match(x[530:561,1282:1440],invref[530:561,1282:1440])>.93
def stack(x):return locate(x,invref[815:843,1337:1368],(1114,689,1446,852),.94)
def complete_node(x,p):
    if locate(nearby(x,p,34),badge,(0,0,68,68),.9):return True
    u,v=p
    red=x[v-30:v,u:u+30].astype('i2')
    if ((red[:,:,0]>230)&(red[:,:,1]<125)&(red[:,:,2]<125)).sum()>90:return True
    region=x[v-34:v-4,u+2:u+33].astype('i2')
    return ((region[:,:,1]>140)&(region[:,:,1]>region[:,:,0]+27)&(region[:,:,1]>region[:,:,2]+75)).sum()>35

import re
marker=read_proof('3c8be974055d-4-after')[585:598,1157:1173]
def tasks_done(x):
    ps=task_centers(x)
    return bool(ps) and all(locate(x,marker,(i-6,j-24,i+27,j+2),.8) for i,j in ps)
def skill(info):
    words=info.lower()
    if all(t in words for t in ('sneak','right click','grass')):return 'collect'
    if re.search(r'\b(logs?|wood|trees?|punch|chop)\b',words):return 'harvest'
    return 'inspect'
def rank(tip):
    t=tip.lower()
    if any(w in t for w in ('optional','locked','dimension','repeatable')):return -1
    return 3 if 'pebble' in t else 2 if skill(t)=='harvest' or 'breaking' in t else 1
class Pilot(Session):
    def close(self,x):
        c=dialog(x)
        if not c:raise RuntimeError('Not a quest dialog')
        return self.act(pt=c,require=lambda v:dialog(v)==c)
    def step(self):
        x=self.see()
        if dialog(x):return self.read(x)
        if mapview(x):return self.select(x)
        if hud(x):return self.world(x)
        if inventory(x):return self.craft(x)
        from mc_chapters import sidebar,layout
        recovery=getattr(self,'recover_map',None)
        if recovery and (sidebar(x) or layout(x)):return recovery()
        self.log('unknown view, no action');return False
    def read(self,x):
        info=text(x)
        if tasks_done(x) and tasks_done(self.frame()):
            pt=self.state.get('point')
            if not pt or self.state.get('phase') not in ('confirm','inspect'):return False
            if self.state.get('requirements') and self.state['phase']=='confirm' and not set(info.split()[:2])&set(self.state['requirements'].split()[:2]):return False
            done=self.state['finished']
            if not any(d['point']==pt for d in done):
                done.append(dict(point=pt,quest=info[:65],proof=self.state['screen'],product=self.state.get('product')))
            self.log('verified',finished=done,phase='survey')
            self.close(x)
            return True
        c=dialog(x)
        if baby_dialog(x):
            p=locate(x,tick,(2560-c[0],c[1]+42,1270,c[1]+100))
            if p and not checked(x,p):
                self.act(pt=p,require=lambda v:dialog(v)==c)
                return True
            if checked(x,(1176,592)):
                self.close(x);self.log('acknowledgment',phase='survey');return True
        tips=[]
        for p in task_centers(x):
            move(p,self.guard)
            h=self.see('requirement')
            tips.append(' '.join(ocr(h[p[1]-55:p[1]+95,p[0]+15:p[0]+425]).split()))
        kind=skill(info+' '+' '.join(tips))
        self.log('read',requirements=info[:550],tasks=tips,plan=kind)
        if self.state['phase']=='confirm' and self.state.get('harvest_recheck') and kind=='harvest':
            self.log('harvest task still incomplete',phase='harvest',harvest_recheck=False,attempt=0)
            return bool(mapview(self.close(x)))
        if kind=='inspect' or self.state['phase']=='confirm':
            self.close(x);return self.fail('unsupported or incomplete')
        self.log('plan',phase=kind,attempt=0)
        return mapview(self.close(x))
    def fail(self,why):
        f=self.state['failures'];k=str(self.state.get('point'))
        f[k]=f.get(k,0)+1
        self.log('replan',reason=why,failures=f,phase='survey')
        return True
    def select(self,x):
        phase=self.state['phase']
        if phase=='confirm':
            pt=tuple(self.state['point'])
            move((510,480),self.guard)
            a=self.frame();time.sleep(.35);b=self.frame()
            if not all(complete_node(v,pt) for v in (a,b)):
                if self.state.get('harvest_recheck'):
                    self.log('completion not verified; continue harvest',phase='harvest',harvest_recheck=False,attempt=0)
                    return True
                return self.fail('missing completion badge')
            self.act(pt=pt,require=mapview);return True
        if phase in ('collect','harvest','inventory'):
            return bool(hud(self.act(190,require=mapview)))
        if locate(x,read_proof('071060599166-chapter2')[727:856,1093:1215],(350,60,2450,1240),.95) and not self.state.get('goal'):
            return self.begin(x)
        options=[]
        for i,j,_ in frontier(x):
            p=[i,j]
            if any(abs(d['point'][0]-i)+abs(d['point'][1]-j)<8 for d in self.state['finished']):continue
            if self.state['failures'].get(str(p),0):continue
            move((i,j),self.guard)
            h=self.frame()
            tip=' '.join(ocr(h[j-50:j+110,i+15:i+460]).split())
            if tip and rank(tip)>0:options.append((rank(tip),tip,p))
        if not options:
            self.log('no recognized objective',phase='waiting')
            return False
        score,tip,p=max(options)
        self.log('select',goal=tip,point=p,phase='inspect',product=None,requirements='',stack_tried=False)
        return bool(dialog(self.act(pt=tuple(p),require=mapview)))
    def begin(self,x):
        pt=locate(x,read_proof('071060599166-chapter2')[727:856,1093:1215],(350,60,2450,1240))
        move(pt,self.guard);i,j=pt
        if 'baby steps' not in ocr(self.frame()[j-48:j+40,i+15:i+144]).lower():return False
        self.log('start',goal='baby steps',phase='inspect')
        self.act(pt=pt,require=mapview);return True


    def world(self,x):
        phase=self.state['phase']
        if phase=='harvest' and self.state.get('attempt',0)>=8 and not self.state.get('canopy_fix_checked'):
            self.log('recheck stalled harvest',phase='confirm',harvest_recheck=True,canopy_fix_checked=True,attempt=0)
            return True
        if phase=='survey' and self.state.get('reason')=='pickup missing' and not self.state.get('recheck'):
            self.log('recheck unmatched inventory',phase='count_logs',recheck=True)
            return bool(inventory(self.act(9,require=hud)))
        if phase in ('survey','confirm','inspect','waiting'):
            self.act(190,require=hud)
            return True
        if phase=='inventory':return bool(inventory(self.act(9,require=hud)))
        if phase=='collect_drop':
            if self.state.get('logs_attempts',0)>=4:
                self.log('check task progress',phase='confirm')
                return True
            if self.state.get('closer') and self.state.get('item') and self.state.get('logs_attempts',0)<4:
                self.log('check quest after harvest',phase='confirm',harvest_recheck=True,logs_attempts=self.state.get('logs_attempts',0)+1)
                return True
            p=trunk(x)
            if grassy_path(x) and p and abs(p[0]-1280)<175 and self.state.get('pickup',0)<3 and p[1]>325:
                self.log('collect drop',pickup=self.state.get('pickup',0)+1)
                self.act(87,sneak=True,hold=1.05,require=lambda v:hud(v) and grassy_path(v))
                return True
            self.log('inspect inventory',phase='count_logs')
            return bool(inventory(self.act(9,require=hud)))
        if phase not in ('collect','harvest'):return False
        from mc_contracts import icon
        s,k=hud(x)
        slots=[j for j in range(9) if icon(x,s,j).std()<22]
        if not slots and phase=='harvest' and is_log(x):slots=[k]
        if not slots:return self.fail('need empty hand')
        if k not in slots:
            x=self.act(49+slots[-1],require=hud)
            if not hud(x) or hud(x)[1]!=slots[-1]:return False
        if phase=='collect':
            p=pebble(x)
            if p and amount(x,p)==64:
                self.log('stack ready',phase='inventory')
                return True
            if 'grass' in label(x) and green_center(x):
                self.act(2,hold=1.25 if p else 3.75,sneak=True,require=lambda v:hud(v) and green_center(v))
                return True
            d=(0,165) if not green_ground(x) else (0,-55) if not green_center(x) else (135,0)
            return self.aim(d)
        target=label(x)
        self.log('target',target=target)
        if is_log(x):
            visible_trunk=trunk(x)
            if self.state.get('approach',0)<2 and visible_trunk and abs(visible_trunk[0]-1280)<130 and grassy_path(x):
                self.log('approach visible trunk',approach=self.state.get('approach',0)+1)
                self.act(87,hold=.72,sneak=True,require=lambda v:hud(v) and is_log(v) and grassy_path(v))
                return True
            y=self.act(1,hold=3.25,require=lambda v:hud(v) and is_log(v))
            self.log('after harvest',after_target=label(y),phase='collect_drop',attempt=0,leaf_clear_attempts=0)
            return True
        p=trunk(x)
        if self.state.get('closer'):
            wood=wood_center(x)
            if wood:
                dx,dy=wood
                return self.aim((int(.43*np.degrees(np.arctan2(dx,490))/.15),int(.44*np.degrees(np.arctan2(dy,490))/.15)))
        if 'leaves' in target and self.state.get('closer'):
            n=self.state.get('leaf_clear_attempts',0)
            if n>=4:
                self.log('canopy search exhausted',phase='confirm',harvest_recheck=False)
                return True
            self.log('clear visible leaves',leaf_clear_attempts=n+1,attempt=0)
            self.act(1,hold=.55,require=lambda v:bool(hud(v)) and 'leaves' in label(v))
            return True
        if not p:return self.aim((0,-45) if self.state.get('closer') else (70,0))
        dx,dy=p[0]-1280,p[1]-693
        if abs(dx)<65 and abs(dy)<70:return self.fail('trunk not confirmed by HUD')
        return self.aim((int(.7*np.degrees(np.arctan2(dx,490))/.15),int(.68*np.degrees(np.arctan2(dy,490))/.15)))
    def aim(self,d):
        a=self.state.get('attempt',0)
        if a>=8:return self.fail('view search exhausted')
        self.log('adjust',attempt=a+1)
        self.act(0,delta=d,require=hud)
        return True
    def craft(self,x):
        if self.state['phase']=='count_logs':
            p=log_slot(x)
            if p:
                move(p,self.guard)
                y=self.see('item')
                tip=ocr(y[p[1]-65:p[1]+120,p[0]+18:p[0]+420])
                if 'log' in tip.lower():
                    self.log('inventory confirmed',item=tip,phase='harvest',attempt=0)
                    self.act(9,require=inventory)
                    return True
            if self.state.get('climbed'):
                v=self.act(9,require=inventory)
                if is_log(v) and not self.state.get('closer'):
                    self.log('close distance',closer=True,phase='collect_drop')
                    self.act(87,sneak=True,hold=.87,require=lambda z:hud(z) and is_log(z))
                    return True
                return self.fail('pickup missing')
            v=self.act(9,require=inventory)
            if hud(v) and grassy_path(v) and trunk(v) and abs(trunk(v)[0]-1280)<110:
                self.log('crouch stalled, step up',climbed=True,phase='collect_drop',pickup=2)
                self.act(87,jump=True,hold=.47,require=lambda z:hud(z) and grassy_path(z))
                return True
            return False
        p=stack(x)
        if not p or self.state.get('stack_tried'):return False
        move(p,self.guard)
        if 'pebble' not in ocr(self.frame()[p[1]-65:p[1]+160,p[0]+18:p[0]+455]).lower():return False
        if 'cobblestone' not in self.state.get('requirements',''):return False
        self.log('compress stack',stack_tried=True)
        y=self.act(75,pt=p,require=inventory)
        if stack(y) or not inventory(y):return False
        t=ocr(y[p[1]-55:p[1]+75,p[0]+18:p[0]+420]).lower()
        if 'cobblestone' not in t:return False
        self.log('product',phase='confirm',product=t)
        return bool(hud(self.act(9,require=inventory)))

def trunk(x):
    rgb=x[:960:4,:2100:4].astype('i2')
    r,g,b=rgb.transpose(2,0,1)
    mask=((r>g+5)&(g>b+6)&(r<171)&(b<100)).astype('u1')
    mask[:30,260:400]=0
    n,ids,boxes,centers=cv2.connectedComponentsWithStats(cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((4,4),'u1')))
    cand=[(area,i) for i,(l,t,w,h,area) in enumerate(boxes) if i and area>480 and h>w*.65]
    if not cand:return None
    i=max(cand)[1];l,t,w,h,_=boxes[i]
    return (int(centers[i][0]*4),int((t+h*.62)*4))
def is_log(x):
    rgb=nearby(x,(1280,693),36).astype('i2')
    r,g,b=rgb.transpose(2,0,1)
    return bool(re.search(r'\blog\b',label(x))) and ((r>g+2)&(g>b+3)).mean()>.55


def grassy_path(x):
    a=x[840:1160:4,1060:1500:4].astype('i2')
    return ((a[:,:,1]>a[:,:,2]+25)&(a[:,:,1]>a[:,:,0])).mean()>.85

def log_slot(x):
    t=read_proof('0732cb2e0402-7-screen')[632:660,1162:1190]
    t2=read_proof('42b248b786ce-8-after')[812:832,1372:1400]
    return locate(x,t2,(1116,690,1445,846),.9) or locate(x,t,(1116,690,1445,846),.78)


def wood_center(x):
    a=x[95:1120:4,100:2230:4].astype('i2')
    r,g,b=a.transpose(2,0,1)
    mask=((r>g+5)&(g>b+5)&(r<165)&(b<96)).astype('u1')
    n,ids,boxes,centers=cv2.connectedComponentsWithStats(mask)
    candidates=[(area,i) for i,(l,t,w,h,area) in enumerate(boxes) if i and area>600 and h>10]
    if candidates:
        i=max(candidates)[1]
        return centers[i][0]*4-1180,centers[i][1]*4-598
