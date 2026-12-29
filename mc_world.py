"""Offline and foreground share exactly the same pixel/event codec."""
import os
for name in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS'):os.environ[name]='1'
from pathlib import Path
import time,json,hashlib,struct,shutil,psutil
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from mc_contracts import Frame,MOVES,hotbar,icon
torch.set_num_threads(1)
torch.set_num_interop_threads(1)
PROC=psutil.Process()
if os.name=='nt':PROC.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
ROOT=Path(__file__).resolve().parent
MC=ROOT/'mc_tiny.pt'
DATA=Path('B:/Nexus_Datasets/Minecraft lessons')
KEYS=(87,83,65,68,32,160,162,1,2,4,69,70,81,190,*range(49,58))
assert MOVES[:5]==('advance','back','strafe_left','strafe_right','jump')
NAMES=['motion','stall','target_change','hud_change','held_new_view']
T=8
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def disk():
    return shutil.disk_usage('C:/').free>=30_000_000_000 and shutil.disk_usage('F:/').free>=20_100_000_000
def code(keys,dx,dy,wheel):
    return np.asarray([*keys,dx,dy,wheel],dtype=np.float32)
def features(a):
    v=a.copy()
    v[...,len(KEYS):]=np.tanh(v[...,len(KEYS):]/[35,35,120])
    return v
def pixels(raw):
    # 128x72 RGB to 64x36, averaged 2x2 cells
    return raw.reshape(-1,36,2,64,2,3).mean((2,4),dtype=np.float32).astype('u1')
def evidence(f,a):
    # Input frame sequence t, t+1, t+2. Last frame is delayed verification only.
    x=f.astype(np.float32)/255
    d=np.abs(x[1:]-x[:-1])
    motion=d[:,4:28,9:55].mean((1,2,3))
    target=d[:,14:22,27:37].mean((1,2,3))
    hud=d[:,32:,18:46].mean((1,2,3))
    held=np.abs(x[2:,14:22,27:37]-x[:-2,14:22,27:37]).mean((1,2,3))
    progress=(target[:-1]>.09)&(held>.09)&(target[1:]<.035)
    return np.stack([motion[:-1]>.035,(motion[:-1]<.009)&(a[:-1,:4].max(1)>0),
        target[:-1]>.07,hud[:-1]>.055,progress],1).astype('f')
def windows(f,a,ms):
    if len(f)!=len(a)+1 or len(f)!=len(ms):raise ValueError('alignment')
    delta=np.diff(ms.astype('i8'))
    ok=(delta>=40)&(delta<=230)
    labels=evidence(f,a)
    for j in range(0,len(labels)-T+1,T):
        if not ok[j:j+T+1].all():continue
        yield f[j:j+T],a[j:j+T],labels[j:j+T]
def tensors(rows):
    x,a,y=map(np.stack,zip(*rows))
    return torch.from_numpy(x).permute(0,1,4,2,3).float()/255,torch.from_numpy(features(a)),torch.from_numpy(y)
def nxr(path,n=320):
    with path.open('rb') as fp:
        magic,w,h,fps,k=struct.unpack('<4s4H',fp.read(12))
        if (magic,w,h,fps)!=(b'NXR2',128,72,10) or not 1<=k<=64:return
        vk=struct.unpack(f'<{k}H',fp.read(2*k))
        if len(set(vk))!=k or not set(KEYS)<=set(vk):return
        dtype=np.dtype([('ms','<u4'),('mask','<u8'),('mouse','<i2',3),('rgb','u1',(72,128,3))])
        size=path.stat().st_size-fp.tell()
        if size%dtype.itemsize or size//dtype.itemsize<n:return
        fp.seek(((size//dtype.itemsize-n)//2)*dtype.itemsize,1)
        z=np.fromfile(fp,dtype,count=n)
    if len(z)!=n or np.any(z['mask']>>k):return
    # Recorder samples held + accumulated taps/deltas BEFORE grabbing the destination frame.
    m=z['mask'][1:]
    a=np.column_stack([*((m>>vk.index(key))&1 for key in KEYS),z['mouse'][1:]]).astype('f')
    if not a.any() or np.any(np.diff(z['ms'].astype('i8'))<=0):return
    f=pixels(z['rgb'])
    if f.std()<3:return
    return f,a,z['ms']
class Model(nn.Module):
    def __init__(self):
        super().__init__()
        self.cnn=nn.Sequential(nn.Conv2d(3,16,5,2,2),nn.SiLU(),nn.Conv2d(16,32,3,2,1),nn.SiLU(),
            nn.Conv2d(32,48,3,2,1),nn.SiLU(),nn.AdaptiveAvgPool2d((2,4)),nn.Flatten(),nn.Linear(384,96),nn.SiLU())
        self.gru=nn.GRU(96+len(KEYS)+3,192,batch_first=True)
        self.head=nn.Sequential(nn.Linear(192+len(KEYS)+3,64),nn.SiLU(),nn.Linear(64,len(NAMES)))
    def forward(self,x,a,h=None):
        b,t=a.shape[:2]
        z=self.cnn(x.flatten(0,1)).reshape(b,t,-1)
        out,h=self.gru(torch.cat([z,a],2),h)
        return self.head(torch.cat([out,a],2)),h
def update(net,opt,batch):
    x,a,y=batch
    opt.zero_grad(set_to_none=True)
    loss=F.binary_cross_entropy_with_logits(net(x,a)[0],y)
    loss.backward();nn.utils.clip_grad_norm_(net.parameters(),1.);opt.step()
    return loss.item()
@torch.no_grad()
def restore(path=MC):
    d=torch.load(path,weights_only=True,map_location='cpu')
    assert d['keys']==KEYS and d['names']==NAMES
    net=Model();net.load_state_dict(d['weights']);net.eval()
    assert torch.equal(net(d['x'],d['a'])[0],d['probe'])
    return net,d
@torch.no_grad()
def save(path,net,opt,step,batch):
    x,a=(u[:1].contiguous().clone() for u in batch[:2])
    tmp=path.with_suffix('.saving')
    torch.save(dict(weights=net.state_dict(),optimizer=opt.state_dict(),step=step,keys=KEYS,names=NAMES,
                    x=x,a=a,probe=net(x,a)[0]),tmp)
    restore(tmp);os.replace(tmp,path)
def offline():
    if MC.exists():raise SystemExit('Refusing to replace mc_tiny.pt')
    if not disk() or psutil.virtual_memory().available<5*2**30:raise SystemExit('Low headroom')
    torch.manual_seed(423)
    files=sorted(DATA.glob('*.nxr'))
    train=[];test=[];manifest=[];seen=set()
    for i in np.linspace(0,len(files)-1,96,dtype=int):
        p=files[i]
        src=nxr(p)
        if src is None:continue
        f,a,ms=src
        sig=hashlib.sha256(f.tobytes()).hexdigest()
        if sig in seen:continue
        rows=list(windows(f,a,ms))
        if len(rows)<15:continue
        seen.add(sig)
        group='train' if len(manifest)<48 else 'test'
        (train if group=='train' else test).extend(rows)
        manifest.append(dict(recording=p.name,split=group,first_ms=int(ms[0]),last_ms=int(ms[-1]),median_ms=float(np.median(np.diff(ms.astype('i8')))),
            active=int(a.any(1).sum()),keys=int(a[:,:len(KEYS)].any(1).sum()),mouse=int(a[:,len(KEYS):].any(1).sum()),windows=len(rows),sha=sig))
        if len(manifest)==60:break
    if len(manifest)!=60:raise RuntimeError(f'Insufficient labelled recordings {len(manifest)}')
    (ROOT/'mc_sources.json').write_text(json.dumps(manifest,indent=2))
    x,a,y=tensors(train);testset=tensors(test)
    torch.save(testset,ROOT/'mc_eval.pt')
    net=Model();opt=torch.optim.AdamW(net.parameters(),lr=.002)
    start=time.monotonic();psutil.cpu_percent()
    for i in range(1,481):
        if i%25==1:
            busy=psutil.cpu_percent()>=90
            if not disk() or psutil.virtual_memory().available<4*2**30:raise RuntimeError('Headroom lost')
        j=torch.randint(len(train),(16,))
        loss=update(net,opt,(x[j],a[j],y[j]))
        if busy:time.sleep(.025)
    save(MC,net,opt,i,testset)
    print('train',len(train)*T,'test',len(test)*T,'params',sum(p.numel() for p in net.parameters()),'seconds',round(time.monotonic()-start,2),'peak MB',round(PROC.memory_info().peak_wset/1e6))
@torch.inference_mode()
def evaluate():
    net,d=restore()
    x,a,y=torch.load(ROOT/'mc_eval.pt',weights_only=True,map_location='cpu')
    flat=a.flatten(0,1)
    shuffle=flat[torch.randperm(len(flat),generator=torch.Generator().manual_seed(12))].reshape_as(a)
    def pred(act):return torch.cat([net(xx,aa)[0].sigmoid() for xx,aa in zip(x.split(48),act.split(48))])
    persist=torch.zeros_like(y)
    persist[:,:,1]=a[:,:,:4].amax(-1)
    report=dict(sha256=digest(MC),steps=d['step'],n=int(y.shape[0]*T),events=NAMES,positive=y.sum((0,1)).tolist())
    for name,p in [('learned',pred(a)),('shuffled',pred(shuffle)),('persistence',persist)]:
        e=(p-y).square().mean((0,1))
        tp=((p>=.5)&(y==1)).sum((0,1));fp=((p>=.5)&(y==0)).sum((0,1))
        report[name]=dict(brier=e.tolist(),mean=e.mean().item(),tp=tp.tolist(),fp=fp.tolist())
        print(name,round(e.mean().item(),5),[round(float(v),4) for v in e])
    print('positive',report['positive'],'restored',report['sha256'][:12])
    (ROOT/'mc_results.json').write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    import sys
    if sys.argv[1]=='train':offline()
    elif sys.argv[1]=='evaluate':evaluate()
    else:raise SystemExit('train | evaluate')

