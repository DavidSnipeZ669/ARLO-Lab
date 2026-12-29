"""ARLO live. Run start-stream.cmd (go live) or preview.cmd (record a minute to a file, nothing goes online).
Create data/stream/stop to end the stream."""
import json,queue,sys,threading,time,traceback
import common as c
from air import Air
from mind import Mind,clean,name,worth
from progress import Progress
from voice import Voice
def game_open(exe):
    import psutil
    return any((p.info['name'] or '').lower()==exe.lower() for p in psutil.process_iter(['name']))
def close_game(exe):
    """Asks Minecraft to close, the same as clicking its X, so it saves the world first."""
    import ctypes,psutil
    ids={p.pid for p in psutil.process_iter(['name']) if (p.info['name'] or '').lower()==exe.lower()};u=ctypes.windll.user32
    def each(h,_):
        n=ctypes.c_ulong();u.GetWindowThreadProcessId(h,ctypes.byref(n))
        if n.value in ids and u.IsWindowVisible(h):u.PostMessageW(h,0x10,0,0)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)(each),0)
class Brain:
    """The stream's own chat model, so talking to viewers never slows ARLO down. It closes with the stream."""
    PORT=8091
    def __init__(s,file):
        import subprocess,mind;s.p=None;f=c.ROOT/file if file else None;x=c.ROOT/'Brain/frontal_cortex/llama/llama-server.exe'
        if not f or not f.is_file() or not x.is_file():return
        import psutil
        for q in psutil.process_iter(['name','cmdline']):      # one left behind by a stream that was cut off
            if q.info['name']=='llama-server.exe' and str(s.PORT) in (q.info['cmdline'] or []):q.kill()
        s.p=subprocess.Popen([str(x),'--host','127.0.0.1','--port',str(s.PORT),'-m',str(f),'-c','4096','-ngl','99','--parallel','2','--no-webui','--jinja'],creationflags=0x08004000,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        import atexit,urllib.request;atexit.register(s.close)
        for _ in range(90):
            try:urllib.request.urlopen(f'http://127.0.0.1:{s.PORT}/health',timeout=2);mind.MODEL=f'http://127.0.0.1:{s.PORT}/v1/chat/completions';return
            except OSError:
                if s.p.poll() is not None:break
                time.sleep(1)
        c.log('The chat model didn\'t start, using the main one');s.close()
    def close(s):
        if s.p and s.p.poll() is None:s.p.kill()
class Show:
    def __init__(s,cfg,to,test=None,login=''):
        s.c=cfg;s.air=Air(cfg['video'],to,test,s.view);s.mind=Mind(cfg['rules']);s.voice=Voice(cfg['voice']);s.mind.warm=s.voice.warm;s.prog=Progress();s.inbox=queue.Queue(200);s.stop=threading.Event();s.chat=None;s.login=login;s.test=test
        s.wait=[];s.line='';s.starts=[];s.event='';s.until=0;s.next=0;s.spoke=time.time();s.new=[];s.over=s.done=False;s.lines=[];s.p=s.prog.read()
    def view(s):
        """What the layout shows right now."""
        now=time.time();talking=now<s.until;v=s.prog.view(s.p,s.c['season']['sandboxPacks']);n=0
        for t0,secs,words in s.starts:
            if now>=t0:n+=min(words,int(words*(now-t0)/max(.1,secs))+1)
        d=s.p['doing'];return dict(v,speech=s.line if talking else '',shown=n,doing='' if d.startswith('Finished') else d,chat=[x[:2] for x in s.lines if now-x[2]<60],event=s.event if talking else '')
    def say(s,t,event=''):
        s.air.mood=s.mind.mood;first=True
        for part,pcm in s.voice.parts(t):
            at=max(time.time(),s.starts[-1][0]+s.starts[-1][1] if s.starts and not first else 0);n=s.air.speak(pcm)
            if first:s.starts=[];s.line=t;s.event=event;first=False
            s.starts.append((at,n,len(part.split())));s.until=at+n+1.2
        s.spoke=s.until;c.log('Says',f'[{s.mind.mood}]:',t,f'({time.time()-s.p["at"]:.0f}s after the game line, speech began {time.time()-(s.starts[0][0] if s.starts else 0):.1f}s ago)')
    def brain(s):
        """Thinking and talking happen here, so a slow answer never freezes the picture."""
        try:s.voice.say('Ready.')                              # load the voice before anyone speaks to it
        except Exception as e:c.log('My voice didn\'t load:',e)
        while not s.stop.is_set():
            try:
                while True:
                    e=s.inbox.get_nowait();w=worth(e,s.login)
                    if e.get('owner') and e['text'].strip().lower()=='!stop':c.log('The channel owner typed !stop');(c.OUT/'stop').write_text('owner');continue
                    if e.get('owner') and e['kind']=='chat' and not e['text'].startswith('!'):
                        from mind import steer
                        told=steer(e,s.p)
                        if told:e['_told']=told;w=3
                    if s.c['chat']['showChat'] and e['text'] and not e['text'].startswith('!') and clean(e['text'],s.c['rules']):s.lines=(s.lines+[(name(e['name'],s.c['rules']),e['text'][:160],time.time())])[-8:]
                    if e['kind']!='chat' or not e['text'].startswith('!'):s.wait.append((w,time.time(),e))
            except queue.Empty:pass
            try:
                now=time.time();s.wait=[x for x in s.wait if x[0]==2 or now-x[1]<45][-60:]
                s.p=p=s.prog.read();s.new=(s.new+s.prog.fresh(p))[-6:]
                if now>=s.until:
                    if now>s.until+3:s.air.mood='calm'
                    paid=next((x for x in s.wait if x[0]==2),None)
                    e=paid or (max(s.wait,key=lambda x:(x[0],x[1])) if s.wait and now>=s.next else None);k=s.c['chat']
                    if e:
                        s.wait.remove(e);t,who=s.mind.reply(e[2],p);n=e[2]['amount']
                        if t:
                            s.say(t,dict(bits=f'{who} sent {n} bits',sub=f'{who} subscribed',gift=f'{who} gifted a sub',gifts=f'{who} gifted {n} subs',raid=f'{who} raided with {n}').get(e[2]['kind'],''));s.next=s.until+k['secondsBetweenReplies']
                            if s.chat and k['replyInChat']:s.chat.say(t if e[0]==2 else f'@{who} {t}')
                    elif (s.new and now-p['at']<3 and now-s.spoke>=k['commentarySeconds']) or now-s.spoke>=k['quietSeconds']:
                        # only what has just started: by the time it speaks, anything older is off the screen
                        t=s.mind.comment(s.new[-1:] if now-p['at']<3 else [],p);s.new=[]
                        if t:c.log(f'Thought for {time.time()-now:.1f}s, game line was {now-p["at"]:.1f}s old');s.say(t)
                        else:s.spoke=now
                    why=s.prog.season_over(p,s.c['season'])
                    if why and not s.over:s.season(p,why)
            except Exception:c.log('Problem while talking:',traceback.format_exc()[-600:])
            s.stop.wait(.2)
    def season(s,p,why):
        s.over=True;nxt=next((x for x in s.c['season']['nextPacks'] if x!=p['pack']),'')
        s.say(f"That's the season {'finished' if why=='complete' else 'over'}. I completed {p['done']} quests in {p['pack']}, and {p['rate'] or 0} percent of my tries worked."+(f' Next up: {" ".join(nxt.split())}.' if nxt else ''))
        c.put(c.OUT/'next-pack.txt',nxt)
        if why=='complete':                       # the pack is done: finish the sentence, then end the stream for good
            d=c.load(c.OUT/'finished.json');d[p['pack']]=time.strftime('%Y-%m-%d %H:%M');c.put(c.OUT/'finished.json',json.dumps(d));time.sleep(max(0,s.until-time.time())+15);s.done=True
        if s.c['season']['closeGame']:
            (c.ROOT/'brain/cerebellum/play-stop').write_text('');time.sleep(20);close_game(s.c['video']['gameWindow'])
    def run(s,seconds=0):
        threading.Thread(target=s.brain,daemon=True).start();t0=time.time();fails=0;exe=s.c['video']['gameWindow'];halt=c.OUT/'stop'
        if halt.exists():halt.unlink()
        s.air.start(bool(s.test) or game_open(exe));began=time.time()
        try:
            while not halt.exists() and not s.done and not(seconds and time.time()-t0>seconds):
                g=bool(s.test) or game_open(exe)
                if not s.air.up():
                    if seconds:break
                    fails=0 if time.time()-began>120 else fails+1
                    if fails>8:c.log('The picture keeps stopping. See data/stream/ffmpeg.log');break
                    time.sleep(min(30,2**fails));s.air.start(g);began=time.time()
                elif g!=s.air.game:time.sleep(4 if g else 0);s.air.start(g);began=time.time()
                time.sleep(1)
        finally:s.stop.set();s.air.stop.set();s.air.end();c.log('Stream ended')
def main():
    cfg=c.settings();mode=sys.argv[1] if len(sys.argv)>1 else 'preview'
    if sys.platform=='win32':      # the PC is always full, and a voice that waits its turn stutters. The sound is little work, so it goes first.
        import psutil;psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
    brain=Brain(cfg['chat'].get('modelFile')) if mode in('preview','dry','live') else None
    if mode=='dry':       # everything runs for a minute, but the video is thrown away. Only a few still pictures are kept to look at.
        s=Show(cfg,'dry');pretend=[('chat','PebbleFan',0,'ARLO what are you doing?'),('chat','Rex',0,'this is boring'),('bits','Ann',100,'for the sapling'),('chat','Dave_99',0,'are you a real person?')]
        def feed():
            for k,n,a,t in pretend:time.sleep(12);s.inbox.put(dict(kind=k,name=n,amount=a,text=t,owner=False))
        threading.Thread(target=feed,daemon=True).start();s.run(66);return
    if mode=='preview':c.log('Recording one minute to data/stream/preview.mp4');Show(cfg,str(c.OUT/'preview.mp4')).run(66);return
    from twitch import Chat,Twitch
    tw=Twitch(cfg['twitch']);who=tw.sign_in()
    if mode=='signin':c.log('Signed in as',who);return
    if mode=='test':       # really sent to Twitch, but in its test mode: nobody can watch, nothing is posted, the title stays
        s=Show(cfg,'rtmps://live.twitch.tv/app/'+tw.key()+'?bandwidthtest=true');out=[]
        def watch():
            while not s.stop.wait(8):
                try:
                    if tw.api('streams?user_id='+tw.uid)['data']:c.log('TEST WENT LIVE, stopping');(c.OUT/'stop').write_text('test');return
                except OSError:pass
        threading.Thread(target=watch,daemon=True).start();s.run(300);return
    if mode!='live':raise SystemExit('Use preview, signin, test or live')
    if cfg['twitch']['setTitle']:tw.title(cfg['twitch']['title'],cfg['twitch']['category'])
    show=Show(cfg,'rtmps://live.twitch.tv/app/'+tw.key(),login=who);show.chat=Chat(tw,show.inbox,show.stop);show.chat.start();c.log('Live on twitch.tv/'+who);show.run()
if __name__=='__main__':main()
