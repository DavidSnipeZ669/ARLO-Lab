"""Shadow adapters for the M2 scheduler. No game or desktop input."""
from executive import Executive,digest
from dataclasses import dataclass,asdict
from queue import Queue,Full
from contextlib import contextmanager
import json,math,re,time

@dataclass(frozen=True)
class Scope:
    game:str
    pack:str
    world:str
    revision:str

@dataclass(frozen=True)
class Model:
    name:str
    version:str
    schema:int=1

@dataclass(frozen=True)
class Event:
    ref:str
    channel:str
    owner:str
    scope:Scope
    original:str
    at:float
    quality:float
    supersedes:str=''
    schema:int=1

@dataclass(frozen=True)
class Intent:
    original:str
    channel:str
    owner:str
    scope:Scope
    supersedes:str=''
    schema:int=1
    event:str=''
    quality:float=1.

@dataclass(frozen=True)
class Goal:
    key:str
    intent:dict
    objective:str
    constraints:tuple
    steps:tuple
    priority:int
    deadline:float
    depends:tuple=()
    schema:int=1
    def validate(self):
        i=Intent(**self.intent)
        if not (self.schema==i.schema==1 and i.original.strip() and 0<=i.quality<=1 and i.owner and i.channel and
            all(vars(Scope(**i.scope)).values()) and self.objective.strip() and self.steps and
            all(s in REQUIRE for s in self.steps) and set(self.steps)<=set(self.constraints)
            and 0<=self.priority<=100 and math.isfinite(self.deadline)):
            raise ValueError('unknown or empty plan')

@dataclass(frozen=True)
class Observation:
    ref:str
    scope:Scope
    at:float
    facts:tuple
    source:str='screen'
    uncertainty:float=0
    schema:int=1

@dataclass(frozen=True)
class Action:
    goal:str
    sequence:int
    before:str
    executed:str
    at:float
    strategy:str
    binding:str=''
    schema:int=1

@dataclass(frozen=True)
class Outcome:
    state:str
    evidence:str
    reason:str
    rewards:dict
    terminal:bool
    schema:int=1

@dataclass(frozen=True)
class Transition:
    before:Observation
    action:Action
    after:Observation
    outcome:Outcome
    model:str
    schema:int=1

@dataclass(frozen=True)
class Capability:
    name:str
    bindings:dict
    model:str
    version:str
    max_age:float=2.0

@dataclass(frozen=True)
class Belief:
    observed:str
    alternatives:tuple
    uncertainty:float
    model:str

REQUIRE={'questbook':'quest panel','offhand':'offhand changed','ultimine grass':'grass removed',
         'collect seeds':'seeds acquired','plant':'crop planted','harvest':'harvest collected',
         'skyblock default':'skyblock default selected','32 chests':'32 accessible chests',
         'usable space':'clear interior','door':'door opens and closes'}

def interpret(intent):
    # Bounded regression grammar. Unrecognized or ambiguous instructions stay unplanned.
    s=' '.join(intent.original.lower().split())
    rules={
        'open questbook':('questbook',),
        'use . for questbook, not r or t':('questbook',),
        'f is off-hand, not get torch':('offhand',),
        'ultimine grass, collect seeds, plant and harvest':('ultimine grass','collect seeds','plant','harvest'),
        'use default skyblock':('skyblock default',),
        'build a base with 32 chests, usable space and a door':('32 chests','usable space','door')}
    return rules.get(s,())

def goal(intent,deadline,depends=()):
    steps=interpret(intent)
    if not steps:raise ValueError('clarify instruction')
    obj='|'.join(steps)
    key=digest(json.dumps([intent.owner,asdict(intent.scope),obj,intent.supersedes],sort_keys=True).encode())
    return Goal(key,asdict(intent),obj,steps,steps,50,deadline,depends)

def verified(step,before,after,action):
    required=REQUIRE[step]
    if after.source!='screen' or not 0<=after.uncertainty<=.2:return 'unknown'
    if required in before.facts:return 'unknown'
    if required in after.facts:return 'verified'
    return 'failed' if 'failed '+step in after.facts else 'unknown'

class Shadow(Executive):
    goal_type=Goal
    def __init__(self,root,cap,release,clock=time.time):
        super().__init__(root,clock)
        self.cap,self.release=cap,release
        self.narration=Queue(8)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS source_events(ref TEXT PRIMARY KEY,body TEXT,goal TEXT);
        CREATE TABLE IF NOT EXISTS journal(id TEXT,seq INTEGER,body TEXT,PRIMARY KEY(id,seq));
        CREATE TABLE IF NOT EXISTS current(scope TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS used(ref TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS strategies(id TEXT,step INTEGER,name TEXT,PRIMARY KEY(id,step,name));
        """)
    @contextmanager
    def atomic(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:yield
        except BaseException:self.db.rollback();raise
        else:self.db.commit()

    def ingest(self,event,deadline):
        if event.schema!=1 or not event.ref or not 0<=event.quality<=1 or not math.isfinite(event.at) or event.at>self.clock():
            raise ValueError('invalid provenance')
        body=json.dumps(asdict(event),sort_keys=True)
        row=self.db.execute("SELECT body,goal FROM source_events WHERE ref=?",(event.ref,)).fetchone()
        if row:
            if row[0]!=body:raise ValueError('event collision')
            return row[1]
        i=Intent(event.original,event.channel,event.owner,event.scope,event.supersedes,event=event.ref,quality=event.quality)
        key=None
        if event.quality>=.8 and interpret(i):key=self.submit(i,deadline)
        self.db.execute('INSERT INTO source_events VALUES(?,?,?)',(event.ref,body,key))
        return key

    def submit(self,intent,deadline,depends=()):
        g=goal(intent,deadline,depends)
        g.validate()
        if deadline<=self.clock():raise ValueError('expired goal')
        for operation,binding in [('questbook','.'),('offhand','F')]:
            if operation in g.steps and self.cap.bindings.get(operation)!=binding:raise ValueError('binding mismatch')
        if self.get(g.key):return g.key
        if intent.supersedes:
            r=self.get(intent.supersedes)
            if not r:raise ValueError('unknown correction')
            prev=json.loads(r['contract'])['intent']
            if prev['scope']!=asdict(intent.scope) or prev['owner']!=intent.owner:raise ValueError('scope')
            if r['status'] not in ('verified','cancelled'):self.control(intent.supersedes,'cancel')
        self.add(g)
        return g.key

    def step(self,g,r,hook):
        # Called only by the unmodified M2 tick scheduling loop.
        self.mark(g.key,'planned','ready for shadow action')

    def control(self,key,op):
        super().control(key,op)
        if op in ('cancel','pause'):
            self.release(key)
            self.db.execute('DELETE FROM receipts WHERE id=?',(key,))

    def observe(self,o):
        if not isinstance(o,Observation) or o.schema!=1 or o.source!='screen' or not o.ref or not math.isfinite(o.at):raise ValueError('invalid frame')
        scope=json.dumps(asdict(o.scope),sort_keys=True)
        with self.atomic():
            last=self.db.execute('SELECT body FROM current WHERE scope=?',(scope,)).fetchone()
            if last and o.at<=json.loads(last[0])['at']:raise ValueError('out of order')
            self.db.execute('INSERT INTO used VALUES(?)',(o.ref,))
            self.db.execute('INSERT OR REPLACE INTO current VALUES(?,?)',(scope,json.dumps(asdict(o))))

    def latest(self,key,o):
        g=Goal(**json.loads(self.get(key)['contract']))
        row=self.db.execute('SELECT body FROM current WHERE scope=?',(json.dumps(g.intent['scope'],sort_keys=True),)).fetchone()
        if not row or json.loads(row[0])!=json.loads(json.dumps(asdict(o))) or not 0<=self.clock()-o.at<=self.cap.max_age:
            raise ValueError('stale or foreign frame')
        if self.clock()>=g.deadline:raise ValueError('expired')
        return g

    def record(self,a,before):
        with self.atomic():
            g=self.latest(a.goal,before)
            r=self.get(g.key)
            step=g.steps[r['step']]
            binding=self.cap.bindings.get(step)
            if (a.schema!=1 or r['status']!='planned' or not binding or a.binding!=binding or a.executed!=step
                or a.before!=before.ref or not before.at<=a.at<=self.clock() or not a.strategy.strip()
                or not 0<=before.uncertainty<=.2 or a.sequence!=self.next_seq(g.key)):
                raise ValueError('unconfirmed action')
            self.db.execute('INSERT INTO strategies VALUES(?,?,?)',(g.key,r['step'],a.strategy))
            self.db.execute('INSERT INTO receipts VALUES(?,?)',(g.key,json.dumps([asdict(a),asdict(before)])))
            self.mark(g.key,'attempted','await independent observation')
    def next_seq(self,key):
        return self.db.execute('SELECT count(*)+1 FROM journal WHERE id=?',(key,)).fetchone()[0]

    def finish(self,key,after):
        with self.atomic():
            g=self.latest(key,after)
            r=self.get(key)
            if r['status']!='attempted':raise ValueError('no pending action')
            a,b=json.loads(self.db.execute('SELECT body FROM receipts WHERE id=?',(key,)).fetchone()[0])
            a=Action(**a);b['scope']=Scope(**b['scope']);before=Observation(**b)
            if after.at<=a.at or after.ref==a.before:raise ValueError('pre-action evidence')
            state=verified(a.executed,before,after,a)
            end=r['step']+1==len(g.steps)
            if end and state=='verified' and 'door' in g.steps and not all(REQUIRE[x] in after.facts for x in g.steps):
                state='unknown'
            ok=state=='verified'
            outcome=Outcome(state,after.ref,REQUIRE[a.executed],dict(progress=int(ok),failure=-int(state=='failed')),ok and end)
            model=Model(self.cap.model,self.cap.version)
            transition=Transition(before,a,after,outcome,model.name+'@'+model.version)
            self.db.execute('INSERT INTO journal VALUES(?,?,?)',(key,a.sequence,json.dumps(asdict(transition))))
            self.db.execute('DELETE FROM receipts WHERE id=?',(key,))
            if ok:self.db.execute('UPDATE goals SET step=step+1 WHERE id=?',(key,))
            self.mark(key,('verified' if end else 'active') if ok else 'blocked',state)
        try:self.narration.put_nowait(outcome)
        except Full:pass
        return outcome
