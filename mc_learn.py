"""Read-only shadow learner. Run explicitly with watch. No action output path."""
from mc_world import (ROOT,MC,KEYS,NAMES,restore,save,update,windows,tensors,evidence,
                      features,disk,torch,np,psutil,time,os,json,PROC,digest,DATA,nxr)
import io,tempfile,uuid
from pathlib import Path

LIMIT=2_000_000_000
class Ring:
    def __init__(self,folder,limit=LIMIT):
        self.folder=folder;self.limit=min(limit,LIMIT)
        folder.mkdir(exist_ok=True,parents=True)
        self.files=sorted(folder.glob('mc-*.npz'))
        self.used=sum(p.stat().st_size for p in self.files)
        self.tmp=folder/'mc-writing.part'
        if self.tmp.exists():self.tmp.unlink()
        self.reserve(0)
    def reserve(self,amount):
        if amount>self.limit:raise ValueError('Oversize')
        while self.used+amount>self.limit:
            old=self.files.pop(0);size=old.stat().st_size;old.unlink();self.used-=size
    def put(self,**data):
        b=io.BytesIO();np.savez_compressed(b,**data);size=b.tell()
        if not disk():return False
        self.reserve(size)
        dest=self.folder/f'mc-{time.time_ns()}-{uuid.uuid4().hex[:6]}.npz'
        self.tmp.write_bytes(b.getbuffer());os.replace(self.tmp,dest)
        self.files.append(dest);self.used+=size
        return True

class Guard:
    def __init__(self):
        self.good=0;self.next=0;self.ready=False;self.cpu=100;self.vram=None
        psutil.cpu_percent()
    def sample(self,cpu,vram,ram,space):
        ok=cpu<=70 and vram is not None and 0<vram<=9817 and ram>=6*2**30 and space
        self.good=self.good+1 if ok else 0
        self.ready=self.good>=3
        return self.ready
    def tick(self):
        if time.monotonic()<self.next:return self.ready
        self.next=time.monotonic()+3
        import win32pdh as pdh
        self.cpu=psutil.cpu_percent();self.vram=None
        try:
            q=pdh.OpenQuery()
            try:
                counters=[pdh.AddCounter(q,p) for p in pdh.ExpandCounterPath(r'\GPU Adapter Memory(*)\Dedicated Usage')]
                pdh.CollectQueryData(q)
                self.vram=max(pdh.GetFormattedCounterValue(c,pdh.PDH_FMT_LARGE)[1] for c in counters)/2**20
            finally:pdh.CloseQuery(q)
        except Exception:pass
        return self.sample(self.cpu,self.vram,psutil.virtual_memory().available,disk())

def slot_outcomes(slots,a):
    # -1 unavailable, 0 no confirmed change, 1 observed selection retained on next frame.
    s=np.asarray(slots)
    requested=a[:-1,14:23]
    key=requested.argmax(1)
    valid=(requested.sum(1)==1)&(s[:-2]>=0)&(s[1:-1]>=0)&(s[2:]>=0)&(s[:-2]!=key)
    return np.where(valid,((s[1:-1]==key)&(s[2:]==key)).astype('i1'),-1)

class Shadow:
    def __init__(self,base):
        self.file=base/'mc_shadow.pt'
        if (base/'nxr-sessions.json').exists():
            self.file=base/'mc_watch.pt'
        fallback=base/'mc_shadow.pt' if (base/'mc_shadow.pt').exists() else MC
        self.net,state=restore(self.file if self.file.exists() else fallback)
        self.step=state['step'];self.opt=None
        self.opt_state=state['optimizer'] if self.file.exists() else None
        self.ring=Ring(base/'mc_buffer')
        self.reset()
    def reset(self):
        self.frames=[];self.ms=[];self.slots=[];self.inputs=[];self.pred=[];self.h=None
    @torch.inference_mode()
    def append(self,rgb,at,slot,action):
        if self.ms and (action is None or not 40<=at-self.ms[-1]<=230):raise ValueError('cut required')
        if self.frames:
            # Only the previous image and intervening measured input enter inference.
            x=torch.from_numpy(self.frames[-1]).permute(2,0,1)[None,None].float()/255
            a=torch.from_numpy(features(action))[None,None]
            score,self.h=self.net(x,a,self.h)
            self.pred.append(score[0,0].sigmoid().numpy().copy())
            self.inputs.append(action)
        self.frames.append(rgb);self.ms.append(at);self.slots.append(slot)
    def flush(self,allow):
        if len(self.frames)<3:self.reset();return None
        f=np.stack(self.frames);a=np.stack(self.inputs);ms=np.array(self.ms,dtype='i8')
        y=evidence(f,a);p=np.stack(self.pred)[:-1];brier=((p-y)**2).mean(0)
        stored=self.ring.put(rgb=f,ms=ms,slot=np.array(self.slots),actions=a,keys=np.array(KEYS),events=NAMES,
           scores=p,outcomes=y,slot_verified=slot_outcomes(self.slots,a),brier=brier,updates=self.step)
        self.reset()
        rows=list(windows(f,a,ms))
        if stored and rows and allow:
            if self.opt is None:
                self.opt=torch.optim.AdamW(self.net.parameters(),lr=.00004)
                if self.opt_state is not None:self.opt.load_state_dict(self.opt_state)
            batch=tensors(rows[:8]);self.net.train()
            update(self.net,self.opt,batch);self.step+=1
            save(self.file,self.net,self.opt,self.step,batch)
        return len(y),float(brier.mean()),stored,self.step

def watch(title):
    import cv2,mss,win32gui as gui,ctypes
    from mc_screen import Listener,foreground,grab,read
    ctypes.windll.user32.SetProcessDPIAware()
    cv2.setNumThreads(1)
    if not title.strip():raise ValueError('Window title required')
    guard=Guard();listener=Listener();shadow=None;epoch=seq=0;due=0;report=0
    print('Read-only. Waiting for foreground Minecraft. Ctrl+C stops.',flush=True)
    with mss.mss() as camera:
        try:
            while True:
                if listener.target and time.monotonic()<due and gui.GetForegroundWindow()==listener.target:
                    gui.PumpWaitingMessages();time.sleep(.012);continue
                h=foreground(title)
                if not h or not disk() or psutil.virtual_memory().available<3*2**30:
                    if listener.target:
                        listener.attach(None);shadow.flush(False);guard.good=0;guard.ready=False
                    time.sleep(.65);continue
                if shadow is None:shadow=Shadow(ROOT)
                if listener.target!=h:
                    if listener.target:shadow.flush(False)
                    listener.attach(h);epoch+=1;due=0
                gui.PumpWaitingMessages()
                if time.monotonic()<due:
                    time.sleep(.014);continue
                allow=guard.tick()
                due=time.monotonic()+(.16 if guard.cpu>85 else .10)
                action=listener.interval();seq+=1
                try:frame=grab(camera,h,seq,epoch) if action is not None else None
                except (gui.error,mss.exception.ScreenShotError):frame=None
                if frame is None or foreground(title)!=h:
                    listener.attach(None);shadow.flush(False);continue
                at=round(frame.at*1000)
                if shadow.ms and not 40<=at-shadow.ms[-1]<=230:shadow.flush(False)
                rgb,slot=read(frame)
                shadow.append(rgb,at,slot,action)
                if len(shadow.frames)>=66:
                    result=shadow.flush(allow and guard.tick())
                    if time.monotonic()>report:
                        print('training' if allow else 'training paused', 'CPU',guard.cpu,'VRAM MiB',guard.vram,
                              'scored, Brier, stored, step',result,flush=True)
                        report=time.monotonic()+30
        except KeyboardInterrupt:pass
        finally:
            if listener.target:listener.attach(None)
            if shadow:shadow.flush(False)
            gui.DestroyWindow(listener.window)

def check():
    from mc_screen import Listener,foreground,read,Frame,gui
    g=Guard()
    assert KEYS[14:23]==tuple(range(49,58))
    # Deterministic verifier test only. No fabricated fixture is sent to the model.
    probe=np.zeros((2,len(KEYS)+3));probe[0,15]=1
    assert [slot_outcomes(s,probe)[0] for s in ([0,1,1],[0,1,2],[-1,1,1])]==[1,0,-1]
    assert [g.sample(40,8000,9*2**30,True) for _ in range(3)]==[False,False,True]
    for cpu,vram in [(99,7500),(20,9999),(20,None)]:assert not g.sample(cpu,vram,9*2**30,True)
    g.tick()
    l=Listener();l.attach(None);gui.DestroyWindow(l.window)
    assert read(Frame(0,0,np.zeros((360,640,3),'u1'),False,0))[0].shape==(36,64,3)
    sha=digest(MC)
    with tempfile.TemporaryDirectory(dir=ROOT) as t:
        root=Path(t)
        ring=Ring(root/'limited',900)
        for _ in range(20):ring.put(values=np.arange(100))
        assert 0<sum(p.stat().st_size for p in ring.files)<=900 and len(ring.files)<20
        shadow=Shadow(root)
        entry=json.loads((ROOT/'mc_sources.json').read_text())[0]
        assert entry['split']=='train'
        f,a,ms=nxr(DATA/entry['recording'])
        start=next(i for i in range(len(ms)-66) if ((np.diff(ms.astype('i8')[i:i+66])>=40)&(np.diff(ms.astype('i8')[i:i+66])<=230)).all())
        for allow in (False,True):
            for j in range(start,start+66):shadow.append(f[j],int(ms[j]),-1,None if j==start else a[j-1])
            result=shadow.flush(allow);assert result[0]==64 and result[2] and result[3]==480+int(allow)
        assert Shadow(root).step==481
        with np.load(shadow.ring.files[-1]) as saved:
            assert saved['scores'].shape==saved['outcomes'].shape==(64,5)
            assert np.array_equal(saved['actions'],a[start:start+65])
    assert sha==digest(MC)
    print('PASS offline reader, real replay alignment, guard, eviction, pause, update and reload. VRAM MiB',g.vram)
if __name__=='__main__':
    import argparse,msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['watch','check','stream'])
    parser.add_argument('--title',default='Minecraft')
    parser.add_argument('--nxr-dir',action='append',default=[],help='Additional Minecraft recording directory')
    parser.add_argument('--files',nargs='+',help='Exclusive isolated slice, never discovers other files')
    parser.add_argument('--stop-after',type=int,default=0,help='Pause after N committed chunks')
    args=parser.parse_args()
    if args.mode=='check':check()
    else:
        with (ROOT/'mc_watch.lock').open('a+b') as lock:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            if args.mode=='stream':
                from mc_stream import run
                folder=ROOT/'mc-slice' if args.files else ROOT
                folder.mkdir(exist_ok=True)
                run(args,folder)
            else:watch(args.title)

