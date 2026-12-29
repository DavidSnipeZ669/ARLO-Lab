"""Immutable local candidates, isolated replay scoring and reversible champion pointer."""
from mc_world import *
from mc_stream import chunk
import msvcrt,sys
A=ROOT/'autoplay'
MODELS=A/'models'
POINTER=A/'active.json'
def atomic(path,data):
    tmp=path.with_suffix('.writing')
    with tmp.open('w') as f:
        json.dump(data,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
def load_active():
    meta=json.loads(POINTER.read_text())
    p=MODELS/meta['file']
    if not p.resolve().is_relative_to(MODELS.resolve()) or digest(p)!=meta['sha']:raise ValueError('champion digest mismatch')
    return restore(p)[0],meta
def heldout(skip=0):
    # Bounded metadata read of the tail of the ordered manifest, no archive rescan.
    with (ROOT/'nxr-sessions.json').open('rb') as f:
        f.seek(max(0,os.fstat(f.fileno()).st_size-512000))
        raw=f.read()
    if raw[:1]!=b'[':raw=b'['+raw[raw.index(b'{"active"'):]
    entries=[r for r in json.loads(raw) if r['eval'] and r['n']>=300]
    rows=[];used=set()
    for r in reversed(entries):
        if r['session'] in used:continue
        subset=chunk(r,0,288)
        if len(subset)<5:continue
        used.add(r['session'])
        if len(used)<=skip:continue
        rows+=subset
        if len(used)==skip+6:break
    if len(used)-skip<3:raise ValueError('insufficient independent held-out sessions')
    return tensors(rows),len(used)-skip
@torch.inference_mode()
def evaluate(net,data):
    x,a,y=data
    shuffled=a.flatten(0,1)[torch.randperm(a.numel()//a.shape[-1],generator=torch.Generator().manual_seed(90))].reshape_as(a)
    result={}
    for h in [1,2,3]:
        target=y[:,h-1]
        scores={}
        for name,keys in [('learned',a),('shuffled',shuffled)]:
            # Hold initial view fixed. No future observations supplied.
            probs=net(x[:,:1].expand(-1,h,-1,-1,-1),keys[:,:h])[0][:,-1].sigmoid()
            scores[name]=((probs-target)**2).mean(0).tolist()
        static=torch.zeros_like(target);static[:,1]=a[:,h-1,:4].amax(-1)
        scores['static']=((static-target)**2).mean(0).tolist()
        scores['positive']=target.sum(0).tolist()
        scores['motion_ok']=scores['positive'][0]>=10 and scores['learned'][0]<.95*min(scores['static'][0],scores['shuffled'][0])
        result[str(h)]=scores
    return result
def metadata(p,net,held,n):
    return dict(file=p.name,sha=digest(p),heldout_sessions=n,windows=len(held[0]),scores=evaluate(net,held))
def accepts(base,new):
    for h in ('1','2','3'):
        prev=np.array(base['scores'][h]['learned']);cur=np.array(new['scores'][h]['learned'])
        if not np.isfinite(cur).all() or (cur>prev+.001).any():return False
        if base['scores'][h]['motion_ok'] and not new['scores'][h]['motion_ok']:return False
    return sum(new['scores']['1']['learned'])<.99*sum(base['scores']['1']['learned'])
def room():
    import psutil
    from autoplay.measure import grab
    try:
        return disk() and psutil.virtual_memory().available>=8192*1048576 and psutil.cpu_percent(.6)<65 and 0<grab()<=9817
    except Exception:return False
def run(mode):
    if mode=='rollback':
        old=json.loads((A/'previous.json').read_text())
        if digest(MODELS/old['file'])!=old['sha']:raise ValueError('Invalid rollback digest')
        restore(MODELS/old['file']);atomic(POINTER,old);return
    if mode!='init' and not room():
        print('Deferred at resource gate');return
    held,n=heldout()
    if mode=='init':
        if POINTER.exists():raise RuntimeError('Already enrolled')
        p=MODELS/'archive-001.pt';net,d=restore(p)
        assert digest(p)=='2b49584ea090eb7997feaa54273927537e03e96f3e7098fdf93aa450d2eec2e8'
        assert d['stream']['eval_n']==0
        current=metadata(p,net,held,n)
        atomic(POINTER,current);print(n,len(held[0]),[(h,round(v['learned'][0],4),v['motion_ok']) for h,v in current['scores'].items()]);return
    if mode not in ('promote','evaluate'):raise SystemExit('Expected promote, evaluate or rollback')
    model,current=load_active()
    state=restore(MODELS/current['file'])[1]
    opt=torch.optim.AdamW(model.parameters(),lr=2e-5)
    rows=[]
    for f in sorted((A/'experience').glob('*.npz'),key=lambda f:f.stat().st_mtime_ns)[-96:]:
        with np.load(f,allow_pickle=False) as z:
            if z['sha'].item()!=current['sha']:continue
            if 'eligible' in z and (not z['eligible'].item() or z['point'][0]>=0):continue
            if 'key' not in z and '-task' in f.name:continue
            rows.extend(windows(z['rgb'],z['actions'],z['ms']))
    if not rows:raise RuntimeError('No aligned new windows. Keeping incumbent.')
    for i in range(0,len(rows),8):
        batch=tensors(rows[i:i+8]);update(model,opt,batch)
    p=MODELS/f'candidate-{time.time_ns()}.pt'
    save(p,model,opt,state['step']+(len(rows)+7)//8,batch)
    assert digest(p)!=current['sha']
    challenger=metadata(p,restore(p)[0],held,n)
    challenger['trained_windows']=len(rows)
    baseline=metadata(MODELS/current['file'],restore(MODELS/current['file'])[0],held,n)
    passed=accepts(baseline,challenger)
    independent={}
    if passed:
        other,n2=heldout(skip=6)
        b=metadata(MODELS[current['file']],restore(MODELS[current['file']])[0],other,n2)
        c=metadata(p,restore(p)[0],other,n2)
        independent=dict(baseline=b,candidate=c)
        passed=accepts(b,c) and n==6 and n2==6
    atomic(p.with_suffix('.json'),dict(candidate=challenger,baseline=baseline,independent=independent,passed=passed))
    print('windows',len(rows),'passes',passed,'candidate',p.name)
    if mode=='promote' and passed:
        atomic(A/'previous.json',current);atomic(POINTER,challenger)
    return p.name
if __name__=='__main__':
    with (A/'controller.lock').open('a+b') as l:
        msvcrt.locking(l.fileno(),msvcrt.LK_NBLCK,1)
        run(sys.argv[1])




