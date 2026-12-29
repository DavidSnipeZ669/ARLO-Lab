"""Read-only local replay. No game input, status writes or checkpoint updates."""
import mc_player as m,importlib.util,collections,time
import numpy as np,cv2
spec=importlib.util.spec_from_file_location('before','player2/perf/mc_player.py')
before=importlib.util.module_from_spec(spec);spec.loader.exec_module(before)
net,c=m.champion()
x=m.read_proof('3f876913d4-70')
assert x.shape==(1387,2560,3)
buf=cv2.cvtColor(x,cv2.COLOR_RGB2BGRA)
def measure(fn):
    times=[]
    for _ in range(16):
        t=time.perf_counter();fn();times.append(1000*(time.perf_counter()-t))
    return round(np.median(times[3:]),2)
raw=buf[:,:,2::-1]
print('resize raw / packed / convert',measure(lambda:m.small(raw)),measure(lambda:m.small(x)),measure(lambda:cv2.cvtColor(buf,cv2.COLOR_BGRA2RGB)))
def run(mod,frame):
    p=object.__new__(mod.Player)
    p.hist=collections.deque(maxlen=6);p.last=collections.deque(maxlen=6)
    p.net=net;p.timings=[];p.previous=np.zeros(m.D,'f');p.mem={'values':{}};p.goal='Explore island'
    results=[]
    for j in range(32):
        opts=[m.action(str(i),keys=[87] if i%2 else [],mouse=(i*20-j,3),ms=70+i*41,utility=.04*i) for i in range(7)]
        a=p.choose(frame,opts);p.previous=m.code(a);p.last.append(tuple(a['mouse']))
        results.append((a['name'],a['score']))
    print(mod.__name__,np.round(np.percentile(p.timings[6:],[50,95]),2))
    return results
a=run(before,raw);b=run(m,x)
assert all(i==j and abs(s-t)<.0002 for (i,s),(j,t) in zip(a,b))
print('32 choices match')
