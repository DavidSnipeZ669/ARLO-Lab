"""Deterministic visual sandbox. Public interface reset by seed, render, step."""
import numpy as np
from collections import deque
N=9
TILE=4
# Deliberately non-compass order. Only the simulator uses this mapping.
_MOVES=((0,1),(-1,0),(1,0),(0,-1))
def reachable(wall,start):
    seen={start}; q=deque([start])
    while q:
        y,x=q.popleft()
        for dy,dx in _MOVES:
            p=y+dy,x+dx
            if not wall[p] and p not in seen:
                seen.add(p);q.append(p)
    return seen

class Room:
    def __init__(self,seed):
        r=np.random.default_rng(seed)
        while True:
            self.wall=r.random((N,N))<.23
            self.wall[[0,-1],:]=True;self.wall[:,[0,-1]]=True
            free=np.argwhere(~self.wall)
            if len(free)<20:continue
            self.pos=tuple(free[r.integers(len(free))])
            pool=sorted(reachable(self.wall,self.pos)-{self.pos})
            if len(pool)>=18:break
        self.goal=pool[r.integers(len(pool))]
        self.done=False
    def render(self):
        # RGB. Red rover, green beacon, blue walls. Yellow on contact.
        f=np.zeros((N,N,3),np.uint8)
        f[:,:,2]=self.wall*255
        f[self.goal][1]=255;f[self.pos][0]=255
        return f.repeat(TILE,0).repeat(TILE,1)
    def step(self,action):
        if self.done:raise RuntimeError('terminal episode')
        dy,dx=_MOVES[action]
        p=self.pos[0]+dy,self.pos[1]+dx
        blocked=bool(self.wall[p])
        if not blocked:self.pos=p
        self.done=self.pos==self.goal
        return self.render(),(1. if self.done else -.1 if blocked else -.01),self.done,blocked

def collect(start,count,length=20):
    frames=[];actions=[];events=[];ids=[]
    for seed in range(start,start+count):
        room=Room(seed);r=np.random.default_rng(seed+700000)
        f=[room.render()];a=[];e=[]
        for _ in range(length):
            key=int(r.integers(4))
            view,reward,done,blocked=room.step(key)
            f.append(view);a.append(key);e.append((reward,done,blocked))
            if done:break
        frames.append(np.stack(f+[f[-1]]*(length-len(a))))
        actions.append(a+[-1]*(length-len(a)))
        events.append(e+[(0,False,False)]*(length-len(a)))
        ids.append(seed)
    return dict(rgb=np.stack(frames),actions=np.array(actions),events=np.array(events,np.float32),seeds=np.array(ids))

