import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[k]='1'
import psutil,time,sys,json,hashlib,shutil
from pathlib import Path
proc=psutil.Process()
if os.name=='nt':proc.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
import numpy as np
import torch
from torch import nn
import torch.nn.functional as F
from sandbox import N,TILE,Room,collect
torch.set_num_threads(1)
torch.set_num_interop_threads(1)
torch.manual_seed(731)
ROOT=Path(__file__).resolve().parent
WEIGHTS=ROOT/'tiny.pt'
OFF=torch.tensor([y*N+x for y in (-1,0,1) for x in (-1,0,1)])
def stamp(x):return hashlib.sha256(x.read_bytes()).hexdigest()
def gate():
    free=[shutil.disk_usage(d).free for d in ('C:/','F:/')]
    cpu=[psutil.cpu_percent(.5) for _ in range(6)]
    print('CPU samples',cpu,'available RAM MiB',psutil.virtual_memory().available//2**20,'disk GB',[round(v/1e9,1) for v in free],flush=True)
    if min(free[0]-30e9,free[1]-20e9)<0 or psutil.virtual_memory().available<4*2**30:
        raise RuntimeError('disk or RAM reserve')
    if np.mean(cpu)>91:
        # Yield to ordinary workloads and bound duty cycle during contention.
        proc.nice(psutil.IDLE_PRIORITY_CLASS)
        return True
    return False
def tiles(rgb):
    return torch.from_numpy(rgb[...,::TILE,::TILE,:].copy()).float().div_(255).transpose(-1,-2).transpose(-2,-3).contiguous()
def pos(x,c=0):return x[...,c,:,:].flatten(-2).argmax(-1)
def paint(x,p):
    y=x.clone()
    y[...,0,:,:]=F.one_hot(p,N*N).reshape(*p.shape,N,N).float()
    return y
def move(p,idx):
    y=(p//N+idx//3-1).clamp(0,N-1)
    x=(p%N+idx%3-1).clamp(0,N-1)
    return y*N+x
def labels(p,q):return (q//N-p//N+1)*3+(q%N-p%N+1)
class Tiny(nn.Module):
    # Factorized visual dynamics. Static image channels bypass the moving sprite decoder.
    def __init__(self):
        super().__init__()
        self.encoder=nn.Sequential(nn.Conv2d(3,12,2),nn.ReLU(),nn.Conv2d(12,20,2),nn.ReLU())
        self.memory=nn.GRU(24,32,batch_first=True)
        self.motion=nn.Linear(32,9)
    def forward(self,x,a,h=None):
        b,t=a.shape
        p=pos(x).reshape(-1)
        ix=(p[:,None]+OFF).clamp(0,N*N-1)
        crop=x.reshape(-1,3,N*N).gather(2,ix[:,None].expand(-1,3,-1)).reshape(-1,3,3,3)
        z=self.encoder(crop).reshape(b,t,-1)
        z,h=self.memory(torch.cat([z,F.one_hot(a,4).float()],-1),h)
        return self.motion(z),h
    def predict(self,x,a,h=None):
        logits,h=self(x[:,None],a[:,None],h)
        prob=logits[:,0].softmax(-1)
        confidence,k=prob.max(-1)
        p=pos(x);q=move(p,k)
        done=q==pos(x,1)
        blocked=p==q
        reward=torch.where(done,1.,torch.where(blocked,-.1,-.01))
        return paint(x,q),h,confidence,done,blocked,reward
def restore(file=WEIGHTS):
    state=torch.load(file,map_location='cpu',weights_only=True)
    model=Tiny()
    model.load_state_dict(state['model'],strict=True)
    model.eval()
    with torch.no_grad():
        assert torch.equal(model(state['x'],state['a'])[0],state['expected'])
    return model
def save(model,optim,step,x,a):
    model.eval()
    with torch.no_grad():
        y=model(x,a)[0]
    tmp=WEIGHTS.with_suffix('.tmp')
    torch.save(dict(model=model.state_dict(),optimizer=optim.state_dict(),updates=step,x=x,a=a,expected=y),tmp)
    restore(tmp)
    tmp.replace(WEIGHTS)
    print('Restored logits exactly',stamp(WEIGHTS),flush=True)
def train():
    if WEIGHTS.exists():raise SystemExit('Checkpoint exists. Use a fresh --out directory for retraining.')
    busy=gate()
    t=time.perf_counter();start=time.process_time()
    data=collect(1000,450)
    np.savez_compressed(ROOT/'experience.npz',**data)
    a=torch.from_numpy(data['actions']).long();x=tiles(data['rgb'])
    valid=a>=0;target=labels(pos(x[:,:-1]),pos(x[:,1:]))
    model=Tiny();opt=torch.optim.AdamW(model.parameters(),lr=.008)
    g=torch.Generator().manual_seed(732)
    loss_log=[]
    for i in range(1,601):
        it=time.perf_counter()
        j=torch.randint(len(a),(24,),generator=g)
        z,_=model(x[j,:-1],a[j].clamp_min(0))
        loss=F.cross_entropy(z[valid[j]],target[j][valid[j]])
        opt.zero_grad(set_to_none=True);loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(),1.)
        opt.step()
        if i%100==0 or i==1:
            loss_log.append([i,round(loss.item(),6)])
            print(loss_log[-1],flush=True)
        if busy:time.sleep(min(.015,time.perf_counter()-it))
    save(model,opt,i,x[:2,:-1].clone(),a[:2].clamp_min(0))
    record=dict(parameters=sum(p.numel() for p in model.parameters()),episodes=len(a),transitions=int(valid.sum()),
        updates=i,loss=loss_log,device='cpu',torch=str(torch.__version__),threads=torch.get_num_threads(),
        wall_s=time.perf_counter()-t,cpu_s=time.process_time()-start,peak_mib=proc.memory_info().peak_wset/2**20,
        weights=stamp(WEIGHTS),experience=stamp(ROOT/'experience.npz'))
    (ROOT/'training.json').write_text(json.dumps(record,indent=2))
    print(record)
if __name__=='__main__':
    if '--out' in sys.argv:
        ROOT=Path(sys.argv[sys.argv.index('--out')+1]).resolve()
        ROOT.mkdir(exist_ok=True,parents=True);WEIGHTS=ROOT/'tiny.pt'
    if sys.argv[1]=='train':train()
    elif sys.argv[1]=='verify':
        restore();assert stamp(WEIGHTS)==json.loads((ROOT/'training.json').read_text())['weights']
        print('Checkpoint restored. Exact logits and SHA-256 match.')
    elif sys.argv[1]=='evaluate':
        sys.modules['tiny']=sys.modules[__name__]
        from evaluate import run
        run(restore(),ROOT)
    else:raise SystemExit('train | verify | evaluate')



