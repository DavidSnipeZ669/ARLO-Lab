import json,time
from collections import deque
import numpy as np
import torch
from tiny import tiles,pos,paint,move,stamp,proc
from sandbox import Room,N,TILE,collect
from PIL import Image,ImageDraw,ImageFont

def rate(x):return round(float(x.float().mean()),5)
def metrics(net,data):
    x=tiles(data['rgb']);a=torch.from_numpy(data['actions']).long()
    valid=a>=0
    true=pos(x[:,1:]);base=pos(x[:,:-1])
    results={}
    shuffled=a.clone()
    g=torch.Generator().manual_seed(190)
    shuffled[valid]=a[valid][torch.randperm(int(valid.sum()),generator=g)]
    # Full episodic recurrent history for teacher-forced one-step forecasts.
    for mode,keys in [('learned',a),('shuffled',shuffled),('persistence',a),('free_space',a)]:
        z,_=net(x[:,:-1],keys.clamp_min(0))
        prob,k=z.softmax(-1).max(-1)
        q=move(base,k)
        if mode=='persistence':q=base
        if mode=='free_space':q=move(base,torch.tensor([5,1,7,3])[keys.clamp_min(0)])
        correct=(q==true)[valid]
        result=dict(n=len(correct),exact=rate(correct),rgb_mae=(1-rate(correct))*2/(3*N*N))
        # Every valid five-step window begins from a real frame, with no future image input.
        b,t=torch.where(valid[:,4:])
        v=x[b,t];h=None;terminal=torch.zeros_like(b,dtype=torch.bool)
        for i in range(5):
            action=keys[b,t+i]
            if mode=='persistence':continue
            if mode=='free_space':
                new=paint(v,move(pos(v),torch.tensor([5,1,7,3])[action]))
            else:new,h,*_=net.predict(v,action,h)
            v=torch.where(terminal[:,None,None,None],v,new)
            terminal|=pos(v)==pos(v,1)
        result.update(five_n=len(b),five_exact=rate(pos(v)==true[b,t+4]))
        if mode=='learned':
            conf=prob[valid]
            ece=0.
            for level in range(10):
                bucket=(conf>=level/10)&((conf<(level+1)/10) if level<9 else (conf<=1))
                if bucket.any():ece+=rate(bucket)*abs(rate(correct[bucket])-rate(conf[bucket]))
            result.update(confidence=rate(conf),ece=round(ece,6),uncertain=rate(conf<.8))
            events=torch.from_numpy(data['events'])
            goal=q==pos(x[:,1:],1);hit=q==base
            for name,pred,col in [('goal',goal,1),('blocked',hit,2)]:
                actual=events[:,:,col].bool()
                tp=int((pred&actual&valid).sum())
                result[name]=dict(events=int((actual&valid).sum()),tp=tp,fp=int((pred&~actual&valid).sum()),
                    recall=tp/max(1,int((actual&valid).sum())),precision=tp/max(1,int((pred&valid).sum())))
            reward=torch.where(goal,1.,torch.where(hit,-.1,-.01))
            result['reward_mae']=float((reward-events[:,:,0]).abs()[valid].mean())
        results[mode]=result
    return results

def plan(net,view,mode):
    # Build a graph of imagined one-step outcomes from pixels. No sandbox step calls.
    p=int(pos(view)[0]);goal=int(pos(view,1)[0])
    ids=torch.where(view[0,2].flatten()==0)[0]
    batch=paint(view.expand(len(ids)*4,-1,-1,-1),ids.repeat_interleave(4))
    keys=torch.arange(4).repeat(len(ids))
    if mode=='shuffled':keys=(keys+1)%4
    after,_,certainty,*_=net.predict(batch,keys)
    edges=dict(zip(ids.tolist(),zip(pos(after).reshape(-1,4).tolist(),certainty.reshape(-1,4).tolist())))
    queue=deque([(p,[])]);seen={p}
    while queue:
        node,path=queue.popleft()
        if node==goal:return path
        if node not in edges:continue
        for key,(dest,confidence) in enumerate(zip(*edges[node])):
            if confidence<.8 or dest in seen:continue
            seen.add(dest);queue.append((dest,path+[key]))
    return []

def play(net,seed,mode):
    room=Room(seed);view=tiles(room.render()[None]);rng=np.random.default_rng(seed+100)
    path=[];trace=[];success=False;false=0;times=[]
    for i in range(24):
        if mode=='random':key=int(rng.integers(4))
        else:
            if not path:
                start=time.perf_counter();path=plan(net,view,mode)
                times.append((time.perf_counter()-start)*1000)
            if not path:break
            key=path.pop(0)
        after,_,confidence,done,blocked,reward=net.predict(view,torch.tensor([key]))
        predicted=int(pos(after)[0])
        actual,r,terminal,hit=room.step(key)
        observed=tiles(actual[None])
        # Independent terminal readback from visible red/green overlap and simulator event.
        overlap=bool(np.any((actual[:,:,0]==255)&(actual[:,:,1]==255)))
        success=overlap and terminal and r==1.
        false+=int(bool(done[0]) and not success)
        trace.append((view[0],after[0],observed[0],dict(action=key,predicted=predicted,actual=int(pos(observed)[0]),
            confidence=float(confidence[0]),predicted_goal=bool(done[0]),verified=success,blocked=hit,reward=r)))
        if not torch.equal(observed,after):path=[]
        view=observed
        if terminal:break
    return success,false,trace,times

def sheet(trace,file):
    size=144
    out=Image.new('RGB',(580,48+len(trace)*(size+10)),(18,22,33))
    d=ImageDraw.Draw(out)
    font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',16)
    for i,title in enumerate(['Observed','Predicted','Actual']):d.text((112+i*156,10),title,font=font,fill='white')
    for i,row in enumerate(trace):
        top=43+i*(size+10)
        m=row[-1]
        d.text((10,top+38),f"Step {i+1}\nAction {m['action']}\n"+('GOAL' if m['verified'] else 'Blocked' if m['blocked'] else 'Moved'),font=font,fill='#98f1cf')
        for j,v in enumerate(row[:3]):
            a=v.permute(1,2,0).numpy()
            rgb=np.zeros_like(a,dtype=np.uint8)+[31,39,58]
            for c,color in enumerate([(255,115,96),(85,223,161),(88,110,148)]):rgb[a[:,:,c]>0]=color
            rgb[(a[:,:,0]+a[:,:,1])==2]=[255,216,68]
            out.paste(Image.fromarray(rgb.astype(np.uint8)).resize((size,size),Image.Resampling.NEAREST),(112+156*j,top))
    out.save(file)

@torch.inference_mode()
def run(net,root):
    data=collect(50000,120)
    with np.load(root/'experience.npz') as train:
        assert not set(data['seeds'])&set(train['seeds'])
        layouts={v.tobytes() for v in train['rgb'][:,0,:,:,2]}
        assert not any(v.tobytes() in layouts for v in data['rgb'][:,0,:,:,2])
    scores=metrics(net,data)
    tasks={};example=None
    for mode in ['learned','random','shuffled']:
        wins=fp=0;steps=[];lat=[];records=[]
        for seed in range(90000,90060):
            ok,bad,tr,times=play(net,seed,mode)
            wins+=ok;fp+=bad;lat.extend(times)
            if ok:steps.append(len(tr))
            if mode=='learned' and ok and (example is None or abs(len(tr)-5)<abs(len(example[1])-5)):example=(seed,tr)
            records.append(dict(seed=seed,goal=ok,steps=[r[-1] for r in tr]))
        (root/(mode+'.json')).write_text(json.dumps(records))
        tasks[mode]=dict(wins=wins,trials=60,mean_winning_steps=np.mean(steps) if steps else None,
           false_goal_predictions=fp,planner_p95_ms=float(np.percentile(lat,95)) if lat else None)
    if example:
        sheet(example[1],root/'demo.png')
        (root/'demo.json').write_text(json.dumps(dict(seed=example[0],trace=[r[-1] for r in example[1]]),indent=2))
    s=scores['learned'];m=tasks['learned']
    passed=all(s[k]>max(limit,scores['persistence'][k],scores['shuffled'][k]) for k,limit in [('exact',.90),('five_exact',.75)]) and m['wins']>=48 and m['wins']>tasks['random']['wins'] and not m['false_goal_predictions']
    result=dict(weights=stamp(root/'tiny.pt'),unseen=scores,goals=tasks,passed=passed,peak_mib=proc.memory_info().peak_wset/2**20)
    (root/'evaluation.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))
    if not passed:raise SystemExit(2)

