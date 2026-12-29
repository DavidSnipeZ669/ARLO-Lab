"""CPU-only session-split NXR2 stream. No source writes."""
import os,json,struct,hashlib,signal,time
from pathlib import Path
from mc_world import (ROOT,DATA,MC,KEYS,NAMES,T,restore,update,windows,tensors,
                      torch,np,psutil,PROC,disk,pixels,digest)
DT=np.dtype([('ms','<u4'),('mask','<u8'),('mouse','<i2',3),('rgb','u1',(72,128,3))])
OWNER=DATA.parent/'Minecraft'
CHUNK=1024
MAX=256_000_000
def signature(p):
    s=p.stat()
    return [s.st_size,s.st_mtime_ns]
def source(p):
    if any(x.lower().startswith('hf-') for x in p.parts):return 'import'
    if p.parent==OWNER:return 'owner'
    if DATA in p.parents:return 'lessons'
    return 'additional'
def inspect(p,stat):
    sha=hashlib.sha256()
    with p.open('rb') as f:
        head=f.read(12)
        magic,w,h,fps,k=struct.unpack('<4s4H',head)
        if magic!=b'NXR2' or (w,h)!=(128,72) or not 1<=k<=64 or not 1<=fps<=120:
            raise ValueError('unsupported NXR2 header')
        table=f.read(2*k);vk=struct.unpack(f'<{k}H',table)
        if len(set(vk))!=k or not set(KEYS[:4])<=set(vk):raise ValueError('unmapped actions')
        offset=f.tell();n,tail=divmod(stat[0]-offset,DT.itemsize)
        if tail or n<T+2:raise ValueError('short or truncated')
        sha.update(head+table)
        used=sum(1<<vk.index(key) for key in KEYS if key in vk)
        last=None;active=valid=0
        for i in range(0,n,256):
            raw=f.read(min(256,n-i)*DT.itemsize)
            if len(raw)!=min(256,n-i)*DT.itemsize:raise ValueError('short read')
            sha.update(raw)
            z=np.frombuffer(raw,DT)
            if (z['mask']>>k).any():raise ValueError('bad input mask')
            ms=z['ms'].astype('i8')
            if i==0:first=int(ms[0])
            delta=np.diff(ms if last is None else np.r_[last,ms])
            if (delta<=0).any():raise ValueError('nonmonotonic timestamps')
            last=int(ms[-1]);valid+=int(((delta>=40)&(delta<=230)).sum())
            if not i:z=z[1:]
            active+=int((((z['mask']&used)!=0)|z['mouse'].any(1)).sum())
        if not active or valid<T+1:raise ValueError('no usable actions or timing')
        if signature(p)!=stat:raise ValueError('recording changed')
    return dict(path=str(p),stat=stat,origin=source(p),sha=sha.hexdigest(),n=n,offset=offset,
                keys=vk,fps=fps,active=active,first=first,last=last)
def candidates(args):
    if args.files:
        yield from map(Path,args.files);return
    for root in [DATA,OWNER,*map(Path,args.nxr_dir)]:
        if not root.is_dir():raise SystemExit(f'Missing dataset directory {root}')
        for base,_,names in os.walk(root,onerror=lambda e:print('directory skipped',e)):
            for name in names:
                if Path(name).suffix.lower() in ('.nxr','.mp4','.avi','.mkv','.webm','.ts'):
                    yield Path(base)/name
def index(args,folder):
    log=folder/'nxr-index.jsonl'
    cache={}
    if log.exists():
        if log.stat().st_size>MAX:raise SystemExit('index cap')
        with log.open('rb+') as f:
            while True:
                at=f.tell();line=f.readline()
                if not line:break
                if not line.endswith(b'\n'):f.truncate(at);break
                row=json.loads(line);cache[row['path']]=row
    rows=[];seen=set();skipped=0
    with log.open('ab') as f:
        for p in candidates(args):
            p=p.resolve()
            if p in seen:continue
            seen.add(p)
            try:st=signature(p)
            except OSError as e:print('unreadable',p,e);continue
            r=cache.get(str(p))
            if not r or st!=r['stat']:
                try:
                    if p.suffix.lower()!='.nxr':raise ValueError('video only')
                    r=inspect(p,st)
                except (OSError,ValueError,struct.error) as e:
                    r=dict(path=str(p),stat=st,skip=str(e))
                line=(json.dumps(r)+'\n').encode()
                if f.tell()+len(line)>MAX:raise SystemExit('256 MB index cap reached')
                f.write(line);f.flush()
                if f.tell()//1_000_000 != (f.tell()-len(line))//1_000_000: print("Index:", f.tell()//1_000_000, "MB", flush=True)
            if 'skip' in r:skipped+=1
            else:rows.append(r)
    # Group adjacent timestamped rotations before deduplication, including duplicate aliases.
    prior={r['recording'] for r in json.loads((ROOT/'mc_sources.json').read_text()) if r['split']=='train'}
    seen={};groups={};end={};current={}
    for r in sorted(rows,key=lambda r:r['path']):
        p=Path(r['path']);key=(str(p.parent),r['origin'])
        if p.stem.isdecimal() and len(p.stem)==10:
            stamp=int(p.stem)
            if stamp>end.get(key,0)+120:current[key]=r['sha']
            end[key]=max(end.get(key,0),stamp+r['last']/1000)
            session=current[key]
        else:session=str(p.parent) # conservative for unknown naming
        groups.setdefault(session,[]).append(r)
    # Connect duplicate recordings across sessions so neither can cross the split.
    parent={g:g for g in groups}
    def root(g):
        while parent[g]!=g:g=parent[g]
        return g
    for g,rs in groups.items():
        for r in rs:
            other=seen.setdefault(r['sha'],g);parent[root(g)]=root(other)
    eligible={root(g) for g in groups}
    for g,rs in groups.items():
        if any(Path(r['path']).name in prior for r in rs):eligible.discard(root(g))
    if not eligible or len({root(g) for g in groups})<2:raise SystemExit('Need independent held-out sessions')
    trial=set(sorted(eligible)[-max(1,len(eligible)//5):])
    plan=[];done=set()
    for g,rs in groups.items():
        for r in rs:
            if r['sha'] in done:continue
            done.add(r['sha']);r['session']=root(g);r['eval']=root(g) in trial;plan.append(r)
    plan.sort(key=lambda r:(r['eval'],r['path']))
    print('unique',len(plan),'duplicates',len(rows)-len(plan),'skipped',skipped,'eval',sum(r['eval'] for r in plan),flush=True)
    return plan

def chunk(r,start,count):
    p=Path(r['path'])
    if signature(p)!=r['stat']:raise RuntimeError(f'Source changed {p}')
    with p.open('rb') as f:
        f.seek(r['offset']+start*DT.itemsize)
        z=np.fromfile(f,dtype=DT,count=count+2)
    if len(z)!=count+2:raise RuntimeError('Source truncated')
    m=z['mask'][1:];vk=r['keys']
    bits=[(m>>vk.index(v))&1 if v in vk else np.zeros_like(m) for v in KEYS]
    a=np.column_stack([*bits,z['mouse'][1:]]).astype('f')
    # No interpolation across missing frames. Two read-only context frames overlap.
    return list(windows(pixels(z['rgb']),a,z['ms']))
def score(net,batch,state):
    x,a,y=batch
    rng=torch.Generator().manual_seed(47+state['chunks'])
    perm=a.flatten(0,1)[torch.randperm(a.shape[0]*T,generator=rng)].reshape_as(a)
    static=torch.zeros_like(y);static[:,:,1]=a[:,:,:4].amax(-1)
    with torch.no_grad():
        for name,v in [('learned',net(x,a)[0].sigmoid()),('shuffled',net(x,perm)[0].sigmoid()),('persistence',static)]:
            state[name]+=(v-y).square().sum().item()
    state['eval_n']+=y.shape[0]*T

def commit(path,net,opt,lr,state,batch):
    x,a=[v[:1].clone() for v in batch[:2]]
    tmp=path.with_suffix('.saving')
    with torch.no_grad(),tmp.open('wb') as f:
        torch.save(dict(weights=net.state_dict(),optimizer=opt.state_dict(),scheduler=lr.state_dict(),
            stream=state,step=state['step'],keys=KEYS,names=NAMES,x=x,a=a,probe=net(x,a)[0]),f)
        f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def run(args,folder=ROOT):
    if not disk():raise SystemExit('Disk reserve')
    if os.name=='nt':PROC.nice(psutil.IDLE_PRIORITY_CLASS)
    path=folder/'mc_shadow.pt'
    plan=index(args,folder)
    payload=json.dumps(plan,sort_keys=True).encode()
    if len(payload)>MAX*2:raise SystemExit('Manifest cap')
    fingerprint=hashlib.sha256(payload+digest(MC).encode()).hexdigest()
    net,d=restore(path if path.exists() else MC)
    opt=torch.optim.AdamW(net.parameters(),lr=.00015)
    lr=torch.optim.lr_scheduler.StepLR(opt,step_size=25000,gamma=.92)
    if path.exists():
        if 'stream' not in d or d['stream']['manifest']!=fingerprint:
            raise SystemExit('Existing shadow or dataset differs. Preserve it and restore the original manifest before continuing.')
        opt.load_state_dict(d['optimizer']);lr.load_state_dict(d['scheduler']);state=d['stream']
    else:
        state=dict(manifest=fingerprint,file=0,frame=0,chunks=0,step=d['step'],train_n=0,eval_n=0,
                   learned=0.,shuffled=0.,persistence=0.,loss=0.)
    (folder/'nxr-sessions.json').write_bytes(payload)
    start=state['chunks'];print('resume',start,'file/frame',state['file'],state['frame'],flush=True)
    stop=[]
    previous=signal.signal(signal.SIGINT,lambda *_:stop.append(True))
    batch=(d['x'],d['a'])
    try:
        while state['file']<len(plan):
            if stop or not disk() or psutil.virtual_memory().available<4*2**30:break
            r=plan[state['file']];i=state['frame']
            count=min(CHUNK,(r['n']-2-i)//T*T)
            rows=chunk(r,i,count)
            for j in range(0,len(rows),16):
                batch=tensors(rows[j:j+16])
                if r['eval']:
                    net.eval();score(net,batch,state)
                else:
                    net.train();loss=update(net,opt,batch);lr.step()
                    state['step']+=1;state['train_n']+=len(batch[0])*T;state['loss']=loss
            state['frame']+=count;state['chunks']+=1
            if state['frame']+T+2>r['n']:state['file']+=1;state['frame']=0
            commit(path,net,opt,lr,state,batch)
            if state['chunks']%100==0:print('chunks',state['chunks'],'file',state['file'],flush=True)
            if args.stop_after and state['chunks']-start>=args.stop_after:break
    finally:signal.signal(signal.SIGINT,previous)
    n=state['eval_n']*len(NAMES)
    report=dict(state,complete=state['file']==len(plan),brier={k:state[k]/n for k in ('learned','shuffled','persistence')} if n else {})
    (folder/'nxr-results.json').write_text(json.dumps(report,indent=2))
    print('complete',report['complete'],'chunks',state['chunks'],'train/eval',state['train_n'],state['eval_n'],'Brier',report['brier'])
    return report

