"""Read-only observer for one player run. No game access or model writes."""
from pathlib import Path
import time,json,os,collections,statistics,datetime,sys
D=Path(__file__).resolve().parent
R=D.parent
def read(p):
    try:return json.loads(p.read_bytes())
    except (ValueError,OSError):return {}
def utc(at):
    return datetime.datetime.fromtimestamp(at,datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
b=read(D/'start.json')
start=float(sys.argv[1]) if len(sys.argv)>1 else b['at']
run=b['run']
counts=collections.Counter()
actions=collections.Counter()
versions=collections.Counter()
evidence=[]
pending=None
resume=False
last=start
cursor=0
times=collections.deque(maxlen=500)
seen=set()
while True:
    s=read(R/'status.json')
    with (R/'results.jsonl').open('rb') as f:
        f.seek(cursor)
        while line:=f.readline():
            if not line.endswith(b'\n'):break
            cursor=f.tell()
            try:r=json.loads(line)
            except ValueError:continue
            if r.get('at',0)<start:continue
            if r.get('verified_quest','').startswith(run+'-quest'):
                proof=r['verified_quest']
                if proof not in seen:
                    seen.add(proof)
                    evidence.append(f"- {utc(r['at'])} quest proof [{proof}](../../autoplay/proof/{proof}.png)")
            if r.get('run')!=run:continue
            event=r.get('event')
            if event=='suspended':
                pending=r['seq']
                resume=False
            if event=='resumed' and pending is not None:resume=True
            if 'action' not in r:continue
            if resume and r['seq']>pending:
                counts['recoveries']+=1
                evidence.append(f"- {utc(r['at'])} viewport resumed at decision {r['seq']} after interruption at {pending}")
                resume=False
                pending=None
            actions[r['action']['name']]+=1
            versions[r['version'][:12]]+=1
            counts['steps']+=1
            counts['stalls']+=int(r['stall'])
            counts['policy']+=int(bool(r['action'].get('policy_change')))
            times.append(r['latency'])
            if r['reward']>=1:
                last=r['at']
                proof=f"{run}-{r['seq']}"
                evidence.append(f"- {utc(last)} {r['goal']} / {r['feedback']} [before](../../autoplay/proof/{proof}-before.png) [after](../../autoplay/proof/{proof}.png)")
    if s.get('run')!=run:
        if s:break
        time.sleep(3);continue
    trials=[x for p in R.glob('candidate-*.pt.json') if (x:=read(p)).get('at',0)>=start]
    eligible=[x['seq'] for x in trials if x.get('eligible_for_trial')]
    stale=time.time()-s['at']>60
    end=stale or s['mode']=='stopped'
    n=counts['steps']
    body=[
        '# ARLO Skyblock endurance',
        f"From {utc(start)} through {utc(s['at'])} | {run} | {'heartbeat lost' if stale else s['mode']}",
        f"Current objective **{s['goal']}**. Active model {s['model']}.",
        f"New quest count {s['quests']-b['quests']}, gain count {s['verified']-b['verified']}, deaths {s['deaths']-b['deaths']} ({s['deaths']}/10 on save).",
        f"{n} decisions, {counts['stalls']} stalls ({counts['stalls']/max(n,1):.1%}), {counts['policy']} policy changes. {max(0,int(s['at']-last))} s since start or last rewarded action.",
        f"Viewport recoveries followed by resumed decisions {counts['recoveries']}. These do not establish task progress.",
        f"Median inference over last {len(times)} decisions {statistics.median(times or [0]):.1f} ms. System CPU {s['cpu']}%, player RAM {s['ram_mb']} MB, VRAM {s['vram_mb']} MiB.",
        f"New candidate reports {len(trials)}. Eligible for trials {eligible}. Decision counts by model {dict(versions)}. No gameplay improvement inferred from prediction metrics.",
        f"Action mix {dict(actions)}",
        '## Evidence for review',*evidence]
    try:
        tmp=D/'report.tmp'
        tmp.write_text('\n\n'.join(body)+'\n',encoding='utf8')
        os.replace(tmp,D/'report.md')
    except OSError:pass
    if end:break
    time.sleep(10)
