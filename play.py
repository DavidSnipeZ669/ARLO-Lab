"""Interactive action previews. No connection to ARLO or Minecraft."""
from tiny import torch,restore,tiles,pos,ROOT
from sandbox import Room
from evaluate import plan
import argparse
import tkinter as tk

parser=argparse.ArgumentParser()
parser.add_argument('--seed',type=int,default=90005)
parser.add_argument('--auto',action='store_true')
parser.add_argument('--exit-on-win',action='store_true')
args=parser.parse_args()
net=restore()
root=tk.Tk();root.title('ARLO-WM-Tiny   /   Local visual sandbox')
root.configure(bg='#101723')
canvas=tk.Canvas(root,width=888,height=438,bg='#101723',highlightthickness=0)
canvas.pack()
def text(x,y,value,size=12,color='#f2f5ff'):
    canvas.create_text(x,y,text=value,font=('Segoe UI',size),anchor='nw',fill=color)
def draw(v,left,top,scale):
    for y,row in enumerate(v.permute(1,2,0).tolist()):
        for x,(r,g,b) in enumerate(row):
            col='#ffd854' if r and g else '#ff7360' if r else '#55dfa1' if g else '#586e94' if b else '#202b40'
            a=left+x*scale;c=top+y*scale
            canvas.create_rectangle(a,c,a+scale-1,c+scale-1,fill=col,outline='')
@torch.inference_mode()
def refresh():
    global predictions,route
    canvas.delete('all')
    text(22,12,f'Room {seed}     /     {count} actions',15)
    text(403,14,'Predicted consequences',14)
    draw(view[0],22,60,35)
    text(22,384,message,11,'#98f1cf')
    text(22,410,'0–3  Act       Space  Plan one step       A  Autoplay       R  Reset       N  New room',11)
    if won:
        text(403,130,'Goal verified',24,'#98f1cf')
        text(405,186,'Observed contact and terminal reward agree.')
        return
    route=plan(net,view,'learned')
    predictions,_,conf,goals,hits,_=net.predict(view.expand(4,-1,-1,-1),torch.arange(4))
    for k in range(4):
        x=403+232*(k%2);y=54+174*(k//2)
        draw(predictions[k],x,y,15)
        label='Goal' if goals[k] else 'Blocked' if hits[k] else 'Move'
        text(x+141,y+6,f'Key {k}\n{label}\n{conf[k]:.1%}',11,'#98f1cf' if route and k==route[0] else '#c3cee5')
def reset(s):
    global room,seed,view,won,count,message,auto
    seed=s;room=Room(seed);view=tiles(room.render()[None]);won=False;auto=False;count=0
    message='Red rover   /   Green goal   /   Blue walls'
    refresh()
def act(key):
    global view,won,count,message,auto
    if won:return
    f,reward,terminal,_=room.step(key)
    view=tiles(f[None]);count+=1
    matched=torch.equal(view[0],predictions[key])
    won=bool(terminal and reward==1. and pos(view)[0]==pos(view,1)[0])
    message=f'Action {key}    /    '+('Prediction matched' if matched else 'Prediction missed')+f'    /    Reward {reward:g}'
    print(seed,count,key,matched,won,flush=True)
    refresh()
    if won:
        auto=False
        if args.exit_on_win:root.after(450,root.destroy)
def press(e):
    global auto
    if e.char in ('0','1','2','3'):act(int(e.char))
    elif e.keysym=='space' and not won and route:act(route[0])
    elif e.char.lower()=='a':auto=not auto
    elif e.char.lower()=='r':reset(seed)
    elif e.char.lower()=='n':reset(seed+1)
def tick():
    if auto and not won and route:act(route[0])
    root.after(420,tick)
reset(args.seed);auto=args.auto
root.bind('<Key>',press);root.after(500,tick);root.mainloop()
if args.exit_on_win and not won:raise SystemExit(1)

