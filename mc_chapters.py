"""Visible FTB chapter sidebar. Never invoke chat, editing controls, or links."""
from mc_vision import *
from mc_intro import layout,read_proof
from mc_screen import foreground,gui
from mc_promote import atomic,A
import win32api as api,json
def arrow(x):
    h,w=x.shape[:2]
    region=x[h//2-35:h//2+35,:44]
    mask=(region.min(2)>190).astype('u1')
    n,_,stats,_=cv2.connectedComponentsWithStats(mask)
    for left,top,width,height,area in stats[1:]:
        if not (8<=width<=24 and 10<=height<=32 and 45<=area<400):continue
        sl=mask[top:top+height,left:left+width]
        if sl[:,:width//3].sum()>sl[:,-width//3:].sum()*2:
            return int(left+width//3),int(top+height//2+h//2-35)
    return None
def move(point,guard):
    guard();w=foreground('Singleplayer')
    if not w:raise RuntimeError('Lost foreground')
    target=gui.ClientToScreen(w,point)
    if gui.WindowFromPoint(target)!=w:raise RuntimeError('Covered control')
    api.SetCursorPos(target);time.sleep(.36);guard()
    if api.GetCursorPos()!=target:raise RuntimeError('Mouse moved')
def click(point,guard):
    move(point,guard)
    try:api.mouse_event(2,0,0);time.sleep(.055)
    finally:api.mouse_event(4,0,0)
    time.sleep(.5);guard()
def visit(frame,guard,proof,token,pulse,send,paused,chapter):
    x=frame()
    if chapter=='begin' and baby_dialog(x):
        return finish_read(frame,guard,proof,token)
    if paused(x):
        pulse(27,guard,send);time.sleep(.55);x=frame()
    if hud(x):
        time.sleep(.18)
        if hud(frame())!=hud(x):raise RuntimeError('HUD changed')
        pulse(190,guard,send);time.sleep(.7);x=frame()
    proof('chapters-start',x)
    if not (layout(x) or sidebar(x) or (arrow(x) and not hud(x))):raise RuntimeError('Require chapter list or welcome page')
    point=arrow(x)
    if point:
        move(point,guard);time.sleep(.55);x=frame()
        if arrow(x) and layout(x):click(point,guard);x=frame()
    if not sidebar(x):raise RuntimeError('Chapter menu not recognized')
    move((563,370),guard);time.sleep(.65);x=frame()
    if not sidebar(x):
        p=arrow(x)
        if p is None:raise RuntimeError('Cannot find sidebar toggle')
        move(p,guard);time.sleep(.45);x=frame()
        if not sidebar(x) or match(x[:36,294:335],REF[:36,294:335])<.85:raise RuntimeError('No known pin')
        click((315,18),guard)
        move((563,370),guard);time.sleep(.65);x=frame()
    if not sidebar(x):raise RuntimeError('Pin not retained outside panel')
    ref=proof('pinned',x);print('pinned',ref)
    if not pinned(x):raise RuntimeError('Pin colour not verified')
    if chapter=='pin':return
    if chapter=='index':
        move((151,812),guard)
        for _ in range(4):
            guard();api.mouse_event(0x800,0,0,-120,0);time.sleep(.14)
        move((573,488),guard);time.sleep(.35)
        bottom=frame()
        print('index',proof('index',bottom))
        save_view('chapter-tail',bottom[815:,:338]);return
    if chapter=='tour':
        route=[n for n in TITLES if n!='The Beginning']+['The Beginning']
        return navigate('|'.join(route),frame,guard,proof,token)
    if chapter=='begin':
        navigate('The Beginning',frame,guard,proof,token)
        x=frame();refimg=read_proof('071060599166-chapter2')
        template=refimg[727:856,1093:1215]
        scores=cv2.matchTemplate(x[110:-75,380:-80],template,cv2.TM_CCOEFF_NORMED)
        _,v,_,pt=cv2.minMaxLoc(scores)
        if not selected(x,'The Beginning') or v<.85:raise RuntimeError('Unrecognized starting quest')
        point=(pt[0]+441,pt[1]+174)
        move(point,guard)
        time.sleep(.35)
        hover=frame();print('hover',proof('starting-quest',hover))
        dx,dy=point
        tooltip=ocr(hover[dy-48:dy+40,dx+15:dx+144]).lower()
        if 'baby steps' not in tooltip:raise RuntimeError('Missing Baby Steps tooltip '+tooltip)
        if not selected(hover,'The Beginning'):raise RuntimeError('Selection changed')
        click(point,guard);time.sleep(.28)
        dialog=frame()
        if not baby_dialog(dialog):raise RuntimeError('Quest details unverified')
        return finish_read(frame,guard,proof,token)
    navigate(chapter,frame,guard,proof,token)


REF=read_proof('c1cf30226bb2-sidebar')
def match(x,t):
    if x.shape!=t.shape:return 0.
    return float(cv2.matchTemplate(x,t,cv2.TM_CCOEFF_NORMED)[0,0])
def sidebar(x):
    return x.shape==REF.shape and float(cv2.matchTemplate(x[:44,30:273],REF[5:28,30:273],cv2.TM_CCOEFF_NORMED).max())>.85

def pinned(x):
    if not sidebar(x):return False
    r=x[:35,300:333].astype('i2')
    return ((r[:,:,0]>160)&(r[:,:,1]>125)&(r[:,:,2]<100)).sum()>30

# Visual enrolment from the open, fully expanded Project Infinity book.
GROUPS=[(50,['Welcome','Shop','Useful mods and Items']),
(170,['The Beginning','Nether','End','EndGame','Avaritia']),
(346,['Kill, Kill, KILL!!!!!!','Mob Grinding Utilities','Hostile Neural Networks','Mystical Agriculture','Woot ?!?']),
(522,['Applied Energistics 2','Refined Storage','Sophisticated and Dank','Flux Networks','Mekanism','Nuclear Energy','Powah','Functional storage','SolarFlux Reborn']),
(810,['Masterful Machinery','Packaged','Botania','Botanical Machinery + Extra','Blood Magic','Crazy AE2 Addon','ProjectE','ProjectE Philo Stone','Voidminer','Mekanism Naquadah Reactor','AllTheModium','Extended Crafting','Industrial Foregoing','EnderIO','PneumaticCraft','JustDireThings','Smelters']),
(1322,['Kill Throphies','Epic Challenges','Legendary Challenges'])]
TITLES={name:y+28*i for y,group in GROUPS for i,name in enumerate(group)}
def canonical(name):
    table={k.casefold():k for k in TITLES}
    table.update(ae2='Applied Energistics 2',rs='Refined Storage',start='The Beginning')
    if name.casefold() not in table:raise ValueError('Unknown chapter. Use --list')
    return table[name.casefold()]
def find(im,name):
    if not pinned(im):return None
    y=TITLES[name];x=32 if y<130 else 46
    # Match the rendered glyphs rather than relying on fixed click rows.
    template=REF[y-8:y+8,x:min(x+max(34,len(name)*12+30),328)]
    scores=cv2.matchTemplate(im[30:,x:x+template.shape[1]],template,cv2.TM_CCOEFF_NORMED)[:,0]
    peak=int(scores.argmax());best=float(scores[peak])
    scores[max(0,peak-11):peak+12]=0
    if best>=.83 and best-float(scores.max())>=.04:return peak+38
    if name!='The Beginning':return None
    # Compare glyph shapes, independent of quest completion colour.
    hits=[]
    for threshold in (95,110,125,140,155):
        t=(template.max(2)>threshold).astype('u1')
        if t.sum()<30:continue
        v=(im[30:,x:x+template.shape[1]].max(2)>threshold).astype('u1')
        z=cv2.matchTemplate(v,t,cv2.TM_CCORR_NORMED)[:,0]
        z[~np.isfinite(z)]=0
        k=int(z.argmax());score=float(z[k])
        z[max(0,k-11):k+12]=0
        if score>=.83 and score-float(z.max())>=.04:
            hits.append(k+38)
    for row in hits:
        if sum(abs(row-other)<=3 for other in hits)>=2:return row
    return None
def selected(im,name):
    y=find(im,name)
    if not y or y<42 or y>len(im)-13:return False
    line=im[:,6:331].mean((1,2))
    return bool(max(line[y-15:y-10])>115 and max(line[y+11:y+15])>115)
def reveal(name,frame,guard):
    im=frame()
    y=find(im,name)
    if y is not None:return im,y
    for direction,limit in ((120,12),(-120,24)):
        for _ in range(limit):
            if not pinned(im):return im,None
            move((151,812),guard)
            guard();api.mouse_event(0x800,0,0,direction,0)
            time.sleep(.2)
            move((472,295),guard)
            im=frame();y=find(im,name)
            if y is not None:return im,y
    return im,None

def navigate(chapter,frame,guard,proof,token):
    from mc_promote import A,atomic
    route=[canonical(name) for name in chapter.split('|')]
    state=A/'chapter-goal.json'
    run=dict(route=route,completed=[],status='active',id=token)
    atomic(state,run)
    for index,name in enumerate(route):
        im,y=reveal(name,frame,guard)
        if y is None:
            ref=proof('chapter-missing'+str(index),im)
            run.update(status='blocked',unverified=ref);atomic(state,run)
            raise RuntimeError('Chapter still hidden or ambiguous: '+name+' '+ref)
        prior=im[100:-120,380:-130:4]
        already=selected(im,name)
        if not already:
            if find(frame(),name)!=y:raise RuntimeError('Chapter moved')
            click((78,y),guard)
        move((472,295),guard);time.sleep(.4)
        a=frame();time.sleep(.25);b=frame()
        ref=proof('chapter'+str(index),b)
        delta=float(np.mean(np.abs(prior.astype('i2')-b[100:-120,380:-130:4])>35))
        ok=selected(a,name) and selected(b,name) and (already or delta>.0005)
        if len(route)<=3 or not ok:print(name,'verified',ok,ref,'delta',round(delta,4),flush=True)
        if not ok:
            run.update(status='blocked',unverified=ref);atomic(state,run)
            raise RuntimeError('Chapter readback failed')
        run['completed'].append(dict(name=name,proof=ref,changed=not already));atomic(state,run)
    run['status']='verified';atomic(state,run);atomic(A/'proof'/(token+'-route.json'),run);print('Chapter route verified',len(route))




def baby_dialog(x):
    if x.shape!=REF.shape:return False
    ref=read_proof('6389cac9c13e-begin-dialog')
    if match(x[506:873,1078:1482],ref[506:873,1078:1482])<.92:return False
    text=ocr(x[160:1200,770:1790]).lower()
    return all(t in text for t in ('tasks','rewards','baby steps'))

def finish_read(frame,guard,proof,token):
    x=frame()
    if not baby_dialog(x):raise RuntimeError('Dialog changed')
    ref=proof('begin-dialog',x)
    close=(1470,525)
    if match(frame()[515:536,1460:1481],x[515:536,1460:1481])<.96:
        raise RuntimeError('Close button moved')
    click(close,guard)
    move((472,295),guard)
    a=frame();time.sleep(.3);b=frame()
    after=proof('chapter-return',b)
    if not all(selected(v,'The Beginning') for v in (a,b)):
        raise RuntimeError('Chapter return unconfirmed')
    atomic(A/'proof'/(token+'-read.json'),dict(quest='Welcome / Baby Steps',detail=ref,returned=after,status='read'))
    print('Verified Baby Steps details and pinned return',ref,after)
