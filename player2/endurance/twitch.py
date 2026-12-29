"""Twitch: sign in once with a code, then read chat, bits, subs and raids, and write back."""
import json,queue,re,socket,ssl,threading,time,urllib.error,urllib.parse,urllib.request
import common as c
SCOPES='chat:read chat:edit channel:read:stream_key channel:manage:broadcast'
def _call(url,data=None,head=None,method=None):
    r=urllib.request.Request(url,data=data,headers=head or {},method=method)
    with urllib.request.urlopen(r,timeout=20) as f:b=f.read()
    return json.loads(b) if b else {}
def _form(url,**d):return _call(url,urllib.parse.urlencode(d).encode())
class Twitch:
    def __init__(s,cfg):s.c=cfg;s.id=cfg['clientId'];s.t=c.kept();s.lock=threading.Lock()
    def sign_in(s):
        if not s.id:raise SystemExit('Add the Twitch client ID to stream.yaml first')
        if s.t.get('refresh_token'):
            try:s.renew();return s.who()
            except urllib.error.HTTPError as e:
                if e.code not in(400,401):raise
                c.log('The saved Twitch sign-in has expired')
        d=_form('https://id.twitch.tv/oauth2/device',client_id=s.id,scopes=SCOPES)
        c.log('Open',d['verification_uri'],'and approve the code',d['user_code'])
        end=time.time()+d['expires_in']
        while time.time()<end:
            time.sleep(d.get('interval',5))
            try:s.t=_form('https://id.twitch.tv/oauth2/token',client_id=s.id,scopes=SCOPES,device_code=d['device_code'],grant_type='urn:ietf:params:oauth:grant-type:device_code');break
            except urllib.error.HTTPError as e:
                if e.code!=400 or b'pending' not in e.read():raise
        else:raise SystemExit('The Twitch code ran out. Start again for a new one')
        c.keep(s.t);return s.who()
    def renew(s):
        with s.lock:s.t={**s.t,**_form('https://id.twitch.tv/oauth2/token',client_id=s.id,grant_type='refresh_token',refresh_token=s.t['refresh_token'])};c.keep(s.t)
    def api(s,path,body=None,method=None,again=True):
        try:return _call('https://api.twitch.tv/helix/'+path,json.dumps(body).encode() if body is not None else None,{'Client-Id':s.id,'Authorization':'Bearer '+s.t['access_token'],'Content-Type':'application/json'},method)
        except urllib.error.HTTPError as e:
            if e.code==401 and again:s.renew();return s.api(path,body,method,False)
            raise
    def who(s):u=s.api('users')['data'][0];s.uid=u['id'];s.login=u['login'];return s.login
    def key(s):return s.api('streams/key?broadcaster_id='+s.uid)['data'][0]['stream_key']
    def title(s,title,category):
        g=s.api('search/categories?query='+urllib.parse.quote(category))['data'];g=[x for x in g if x['name'].lower()==category.lower()]
        s.api('channels?broadcaster_id='+s.uid,dict(title=title[:140],**({'game_id':g[0]['id']} if g else {})),'PATCH')
def parse(line):
    """One Twitch chat line -> {kind,name,text,amount} or None. Tested in test_stream.py."""
    m=re.match(r'(?:@(\S+) )?(?::(\S+) )?(\S+)(?: (#\S+))?(?: :(.*))?$',line)
    if not m:return
    tag=dict(x.split('=',1) for x in (m[1] or '').split(';') if '=' in x);cmd=m[3];text=(m[5] or '').strip()
    name=tag.get('display-name') or (m[2] or '').split('!')[0]
    if cmd=='PRIVMSG':
        bits=int(tag.get('bits') or 0);b='broadcaster' in tag.get('badges','')
        return dict(kind='bits' if bits else 'chat',name=name,text=re.sub(r'\bcheer\d+\b','',text,flags=re.I).strip() if bits else text,amount=bits,owner=b)
    if cmd=='USERNOTICE':
        k={'sub':'sub','resub':'sub','subgift':'gift','submysterygift':'gifts','raid':'raid'}.get(tag.get('msg-id'))
        if not k:return
        n=int(tag.get('msg-param-viewerCount') or tag.get('msg-param-mass-gift-count') or tag.get('msg-param-cumulative-months') or 1)
        return dict(kind=k,name=tag.get('msg-param-displayName') or name,text=text,amount=n,owner=False)
class Chat(threading.Thread):
    def __init__(s,tw,inbox,stop):super().__init__(daemon=True);s.tw=tw;s.q=inbox;s.stop=stop;s.s=None;s.last=0
    def run(s):
        wait=2
        while not s.stop.is_set():
            try:
                s.s=ssl.create_default_context().wrap_socket(socket.create_connection(('irc.chat.twitch.tv',6697),20),server_hostname='irc.chat.twitch.tv');s.s.settimeout(330)
                s.raw('CAP REQ :twitch.tv/tags twitch.tv/commands');s.raw('PASS oauth:'+s.tw.t['access_token']);s.raw('NICK '+s.tw.login);s.raw('JOIN #'+s.tw.login);buf=b''
                while not s.stop.is_set():
                    d=s.s.recv(8192)
                    if not d:break
                    buf+=d;*lines,buf=buf.split(b'\r\n')
                    for l in lines:
                        l=l.decode('utf8','replace')
                        if l.startswith('PING'):s.raw('PONG'+l[4:]);continue
                        if 'authentication failed' in l.lower():s.tw.renew();raise OSError('sign-in renewed')
                        if ' 001 ' in l:wait=2;c.log('In chat as',s.tw.login)
                        e=parse(l)
                        if e:
                            try:s.q.put_nowait(e)
                            except queue.Full:pass
            except (OSError,urllib.error.URLError) as e:c.log('Chat dropped, joining again:',e)
            s.stop.wait(wait);wait=min(60,wait*2)
    def raw(s,t):s.s.sendall((t+'\r\n').encode())
    def say(s,t):
        if not s.s or time.time()-s.last<2:return
        s.last=time.time()
        try:s.raw(f'PRIVMSG #{s.tw.login} :'+'ARLO (AI): '+' '.join(t.split())[:400])
        except OSError:pass
