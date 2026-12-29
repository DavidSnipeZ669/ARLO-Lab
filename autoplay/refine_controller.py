from pathlib import Path
p=Path('mc_autoplay.py')
s=p.read_text().replace('from mc_vision import cv2','from mc_vision import ocr,cv2').replace('190:52}','190:52,27:1}')
s=s.replace("def run(world,armed,intro=False):","""def paused(x):
    labels=ocr(x).lower()
    return 'back to game' in labels and ('save and quit' in labels or 'options' in labels)
def run(world,armed,intro=False,park=False):""")
s=s.replace("if not intro and ledger.e.get(goal)['status']=='verified'", "if not park and not intro and ledger.e.get(goal)['status']=='verified'")
s=s.replace('if h and (armed or pressed(118)):break',"""if armed and h!=armed:raise RuntimeError('Enrolled window changed')
        if h and (armed or pressed(118)):break""")
s=s.replace("if i==4:pulse(k,guard,send)","""if i==4:
                    if hud(frame())!=hud(prior):raise RuntimeError('HUD changed at dispatch')
                    pulse(k,authorize,send)""")
s=s.replace("        from mc_intro import reconcile,complete,layout","""        from mc_intro import reconcile,complete,layout,done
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
        check_death(frame())""")
s=s.replace('            if intro:complete(ledger,frame,authorize,proof,token)\\n            return',"""            if intro and not park:
                if hud(current):
                    ledger.life(alive=True)
                    print('Questbook previously verified. Reopening for review.')
                    k,risk=choose(net,meta,current,[190])
                    f,g,ref=execute(k,'review',current,risk)
                    if not verify_quest(current,f,g):raise RuntimeError('Review not verified')
                complete(ledger,frame,authorize,proof,token)
            if park:pause_game()
            return""")
s=s.replace("    arg.add_argument('--intro',action='store_true')","""    arg.add_argument('--intro',action=argparse.BooleanOptionalAction,default=True)
    arg.add_argument('--park',action='store_true')""")
s=s.replace('run(opt.world,bool(opt.trial_window),opt.intro)',"run(opt.world.strip().casefold() if opt.world!='ARLO Trial 2912 A' else opt.world,opt.trial_window,opt.intro,opt.park)")
s=s.replace("run(opt.world.strip().casefold() if opt.world!='ARLO Trial 2912 A' else opt.world,opt.trial_window,opt.intro,opt.park)", """world=' '.join(opt.world.split()).casefold()
        if not world:raise ValueError('Supply the current singleplayer world label')
        run('ARLO Trial 2912 A' if world=='arlo trial 2912 a' else world,opt.trial_window,opt.intro,opt.park)""")
s=s.replace("        if ledger.e.get(goal)['status'] in ('blocked','verified'):", """        if park and ledger.e.get(goal)['status']!='verified':raise RuntimeError('No completed session to park')
        if ledger.e.get(goal)['status'] in ('blocked','verified'):""")
p.write_text(s)

