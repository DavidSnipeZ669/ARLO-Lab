"""Bounded Project Infinity controller. No game state, saves, commands or network."""
import sys,uuid,ctypes,msvcrt,contextlib
from mc_promote import A,load_active,atomic
from mc_world import KEYS,torch,psutil,features,evidence
from mc_contracts import icon
from mc_vision import ocr,cv2,np,hud,panel,death,death_text,save_view,time,REFERENCE
from pathlib import Path
import json
sys.path.insert(0,str(A/'executive'))
from shared import Scope,Intent,Capability,Action,Observation,Shadow
STOP=A/'STOP'
U=ctypes.windll.user32
SCANS={**{k:k-47 for k in range(49,58)},190:52,27:1}
def other():
    for p in psutil.process_iter(['name','cmdline']):
        args=p.info['cmdline'] or []
        if p.pid==psutil.Process().pid:continue
        if (p.info['name'] or '').lower().startswith(('python','py.exe')) and args:
            # Only count the program being executed, never a formatter's target.
            for i,arg in enumerate(args[1:],1):
                if arg in ('-m','-c'):
                    if arg=='-m' and args[i+1:i+2] and args[i+1].lower() in ('mc_player','mc_autoplay','pilot','visual_session'):return True
                    break
                if arg.startswith('-'):continue
                if Path(arg).name.lower() in ('pilot.py','play-keeper.py','mc_autoplay.py','mc_player.py','visual_session.py') and '--test' not in args:return True
                break
        if (p.info['name'] or '').lower() in ('nexus-player.exe','nexus-brain.exe') and 'play' in args:return True
    return False
def pressed(v):return bool(U.GetAsyncKeyState(v)&0x8000)
def check(focus,stop,conflict=False):
    if stop or conflict or not focus:raise RuntimeError('Stop, controller conflict or focus lost')
def pulse(v,guard,send,delay=time.sleep):
    guard()
    try:send(v,True);delay(.055)
    finally:send(v,False)
    guard()
def send(v,down):
    U.keybd_event(v,SCANS[v],8|(0 if down else 2),0)
def sampled(rgb):return cv2.resize(rgb,(64,36),interpolation=cv2.INTER_AREA)
def pressed_vector(key):
    a=np.zeros(len(KEYS)+3,'f')
    if key is not None:a[KEYS.index(key)]=1
    return a
@torch.inference_mode()
def choose(net,meta,rgb,choices):
    horizons=0
    for i in range(1,4):
        if not meta['scores'][str(i)]['motion_ok']:break
        horizons=i
    if not horizons:raise RuntimeError('No validated motion forecast')
    x=torch.from_numpy(sampled(rgb)).permute(2,0,1).float()[None,None]/255
    a=np.zeros((len(choices),horizons,len(KEYS)+3),'f')
    for j,k in enumerate(choices):a[j,0]=pressed_vector(k)
    risk=net(x.expand(len(choices),horizons,-1,-1,-1),torch.from_numpy(features(a)))[0].sigmoid()[:,:,0]
    # Prefer the least expected camera disruption among actions satisfying the goal.
    return choices[int(risk.mean(1).argmin())],dict(zip(map(str,choices),risk.tolist()))
class Ledger:
    def __init__(self,root,world,meta):
        root.mkdir(parents=True,exist_ok=True)
        self.scope=Scope('Minecraft','Project Infinity',world,'0.1')
        self.e=Shadow(root,Capability('singleplayer',{'questbook':'.'},'mc',meta['sha']),lambda key:None)
        self.db=self.e.db
        self.db.execute('CREATE TABLE IF NOT EXISTS lives(world TEXT PRIMARY KEY,deaths INTEGER,latched INTEGER)')
        self.db.execute('INSERT OR IGNORE INTO lives VALUES(?,0,0)',(world,))
        self.world=world
    def life(self,dead=False,alive=False):
        with self.e.atomic():
            if dead:self.db.execute('UPDATE lives SET deaths=min(10,deaths+1),latched=1 WHERE world=? AND latched=0',(self.world,))
            elif alive:self.db.execute('UPDATE lives SET latched=0 WHERE world=?',(self.world,))
            return self.db.execute('SELECT deaths FROM lives WHERE world=?',(self.world,)).fetchone()[0]
    def obs(self,ref,facts=()):
        o=Observation(ref,self.scope,time.time(),facts)
        self.e.observe(o);return o
    def quest(self):
        return self.e.submit(Intent('open questbook','desktop','owner',self.scope),time.time()+86400)
def slot_choices(rgb):
    s,current=hud(rgb)
    return [49+j for j in range(9) if j!=current and icon(rgb,s,j).std()>28]
def verify_slot(before,a,b,k):
    old=hud(before);first=hud(a);second=hud(b)
    return bool(old and first and first==second and old[0]==first[0] and old[1]!=first[1] and first[1]==k-49)
def verify_quest(before,a,b):
    from mc_chapters import sidebar
    from mc_intro import layout
    if hud(before) and not hud(a) and not hud(b):
        if (sidebar(a) and sidebar(b)) or (layout(a) and layout(b)):return True
    return bool(hud(before) and not hud(a) and not hud(b) and panel(before)<.55 and min(panel(a),panel(b))>.72)
def paused(x):
    h,w=x.shape[:2]
    crop=x[:int(.65*h),int(.36*w):int(.64*w)]
    labels=ocr(cv2.cvtColor((255*(crop.min(2)<175)).astype('u1'),cv2.COLOR_GRAY2RGB)).lower()
    return 'back to game' in labels and ('save and quit' in labels or 'options' in labels)
def run(world,armed,intro=False,park=False,chapters=False,loop=0):
    from mc_screen import foreground,grab,gui
    import mss
    U.SetProcessDPIAware()
    check(True,STOP.exists(),other())
    net,meta=load_active()
    ledger=Ledger(A/'ledger',world,meta)
    if ledger.life()>=10:raise RuntimeError('World retired at 10 deaths')
    goal=ledger.quest()
    if not chapters and not park and not intro and ledger.e.get(goal)['status']=='verified':print('Goal already verified for',world);return
    print('Focus the enrolled singleplayer world. F7 arms, F8 stops.',flush=True)
    until=time.monotonic()+60
    while True:
        check(True,STOP.exists() or pressed(119))
        h=foreground('Singleplayer')
        if armed and h!=armed:raise RuntimeError('Enrolled window changed')
        if h and (armed or pressed(118)):break
        if time.monotonic()>until:raise RuntimeError('No foreground enrollment')
        time.sleep(.1)
    def guard():
        check(foreground('Singleplayer')==h,STOP.exists() or pressed(119))
    def authorize():
        check(True,False,other())
        guard()
        if ledger.life()>=10 or any(pressed(k) for k in (16,17,18,91,92,1,2,87,65,83,68)):raise RuntimeError('Player input or retired world')
    token=uuid.uuid4().hex[:12]
    out=A/'experience';out.mkdir(exist_ok=True)
    def proof(name,x):
        ref=token+'-'+name;save_view(ref,x);return ref
    with mss.mss() as cam:
        def frame():
            guard();f=grab(cam,h,0,1)
            if not f:raise RuntimeError('Occluded game')
            guard();return f.pixels
        def safe():
            x=frame()
            if not hud(x):
                if death(x) and death(frame()):
                    count=ledger.life(dead=True);raise RuntimeError(f'Death {count}/10. No automatic respawn')
                proof('unknown',x);raise RuntimeError('Unrecognized screen. No input.')
            time.sleep(.12);x=frame()
            if not hud(x):raise RuntimeError('Unstable HUD')
            ledger.life(alive=True)
            return x
        def execute(k,kind,prior,forecast):
            authorize()
            if hud(frame())!=hud(prior):raise RuntimeError('Observation stale')
            rgb=[];ts=[];actions=[]
            for i in range(16):
                start=time.monotonic()
                if i==4:
                    if hud(frame())!=hud(prior):raise RuntimeError('HUD changed at dispatch')
                    pulse(k,authorize,send)
                x=frame();ts.append(round(time.monotonic()*1000));rgb.append(sampled(x))
                if i:actions.append(pressed_vector(k if i==4 else None))
                if i==2 and hud(x)!=hud(prior):raise RuntimeError('Changed before dispatch')
                time.sleep(max(.001,.115-(time.monotonic()-start)))
            f=np.stack(rgb);a=np.stack(actions)
            target=out/(token+'-'+kind+'.npz')
            np.savez_compressed(target,rgb=f,ms=ts,actions=a,outcomes=evidence(f,a),sha=meta['sha'],world=world)
            a1=frame();time.sleep(.2);a2=frame()
            ref=proof(kind+'-after',a2)
            proof(kind+'-confirm',a1)
            check_death(a2)
            return a1,a2,ref
        from mc_intro import reconcile,complete,layout,done
        def pause_game():
            x=frame();pts=layout(x)
            if not pts or not all(done(x,p) for p in pts):raise RuntimeError('Require a completed Welcome page before parking')
            pulse(27,authorize,send);time.sleep(.48)
            safe()
            pulse(27,authorize,send);time.sleep(.7)
            menu=frame();ref=proof('paused',menu)
            if not paused(menu):raise RuntimeError('Pause screen could not be verified '+ref)
            print('Paused on visible game menu',ref)
        def check_death(x):
            if not hud(x) and panel(x)<.6 and death(x) and death(frame()):
                lives=ledger.life(dead=True)
                proof('death',x)
                raise RuntimeError(f'Death {lives}/10. No automatic respawn')
        def story():
            from mc_chapters import visit,sidebar
            x=frame()
            if not layout(x) and sidebar(x):
                visit(frame,authorize,lambda key,x:proof('review-'+key,x),token+'-review',pulse,send,paused,'Welcome')
            complete(ledger,frame,authorize,proof,token)
            x=frame();pts=layout(x)
            if not pts or not all(done(x,p) for p in pts):
                raise RuntimeError('Welcome unfinished or unreadable')
            visit(frame,authorize,proof,token,pulse,send,paused,'The Beginning')
        first=frame()
        check_death(first)
        if loop:
            from mc_loop import play,mapview
            from mc_chapters import visit
            def recover_map():
                visit(frame,authorize,proof,token,pulse,send,paused,'The Beginning')
                return bool(mapview(frame()))
            return play(ledger,frame,authorize,proof,token,loop,meta,recover_map)
        if chapters:
            from mc_chapters import visit
            return visit(frame,authorize,proof,token,pulse,send,paused,chapters)
        if park and not hud(first) and paused(first):
            print('Already paused, menu verified');return
        if park and ledger.e.get(goal)['status']!='verified':raise RuntimeError('No completed session to park')
        if ledger.e.get(goal)['status'] in ('blocked','verified'):
            current=frame()
            if ledger.e.get(goal)['status']=='blocked':
                if not reconcile(ledger,goal,current):raise RuntimeError('Prior action requires new evidence')
                print('Prior questbook goal verified by independent recheck')
            if park:
                pause_game()
            elif intro:
                if hud(current):
                    ledger.life(alive=True)
                    print('Questbook previously verified. Reopening for review.')
                    k,risk=choose(net,meta,current,[190])
                    f,g,ref=execute(k,'review',current,risk)
                    if not verify_quest(current,f,g):raise RuntimeError('Review not verified')
                story()
            return
        x=safe()
        choices=slot_choices(x)
        summary=dict(world=world,snapshot=meta['sha'],deaths=ledger.life(),run=token)
        log=A/'proof'/(token+'.json')
        if choices and ledger.e.get(goal)['status']=='queued':
            k,risk=choose(net,meta,x,choices)
            proof('slot-before',x)
            f,g,_=execute(k,'slot',x,risk)
            summary['slot']=dict(selected=k-48,verified=verify_slot(x,f,g,k),motion=risk)
            atomic(log,summary)
            if not summary['slot']['verified']:raise RuntimeError('Hotbar transition unconfirmed')
        x=safe();before=ledger.obs(proof('quest-before',x))
        ledger.e.tick()
        if ledger.e.get(goal)['status']!='planned':raise RuntimeError('Outstanding attempt needs review')
        k,risk=choose(net,meta,x,[190])
        authorize()
        act=Action(goal,ledger.e.next_seq(goal),before.ref,'questbook',time.time(),'period-'+token,'.')
        # A persisted dispatch intent protects against repeated toggles after a crash.
        ledger.e.record(act,before)
        f,g,ref=execute(k,'quest',x,risk)
        confirmed=verify_quest(x,f,g)
        after=ledger.obs(ref,('quest panel',) if confirmed else ())
        outcome=ledger.e.finish(goal,after)
        summary['quest']=dict(status=outcome.state,ref=ref,match=[panel(f),panel(g)],motion=risk)
        atomic(log,summary);print(summary)
        if not outcome.terminal:raise RuntimeError('Unverified quest panel')
        if intro:story()
def main():
    import argparse
    arg=argparse.ArgumentParser()
    arg.add_argument('--world',default='ARLO Trial 2912 A')
    arg.add_argument('--trial-window',type=int)
    arg.add_argument('--intro',action=argparse.BooleanOptionalAction,default=True)
    arg.add_argument('--chapters',nargs='?',const='pin')
    arg.add_argument('--park',action='store_true')
    arg.add_argument('--test',action='store_true')
    arg.add_argument('--list',action='store_true')
    arg.add_argument('--loop',type=int,nargs='?',const=-1,help='persistent play or a positive number of decision cycles')
    opt=arg.parse_args()
    if opt.list:
        from mc_chapters import TITLES
        print(*TITLES,sep='\n');return
    if opt.test:
        import unittest
        unittest.main(module='test_autoplay',argv=['test'])
        return
    with (A/'controller.lock').open('a+b') as l:
        msvcrt.locking(l.fileno(),msvcrt.LK_NBLCK,1)
        if opt.trial_window:
            from mc_screen import foreground
            if foreground('Singleplayer')!=opt.trial_window:raise RuntimeError('Trial window not foreground')
        world=' '.join(opt.world.split()).casefold()
        if not world:raise ValueError('Supply the current singleplayer world label')
        run('ARLO Trial 2912 A' if world=='arlo trial 2912 a' else world,opt.trial_window,opt.intro,opt.park,opt.chapters,opt.loop)
if __name__=='__main__':main()


