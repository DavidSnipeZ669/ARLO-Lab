"""Local, single-writer file executive. No network, shell tools or live imports."""
from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

from evidence import inspect

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = ('queued','active','retrying','complete')
SCHEMA = 1

@dataclass(frozen=True)
class Goal:
    key: str
    outcome: str
    evidence: str
    priority: int
    deadline: float
    source_hash: str
    depends: tuple = ()
    scope: str = 'local-reference'
    constraints: tuple = ('create-only','no-external-effects')
    byte_budget: int = 65536
    step_seconds: float = 10
    schema: int = SCHEMA

    def validate(self):
        if (not re.fullmatch('M[0-9]{1,2}[A-Z]?',self.key) or self.scope!='local-reference'
            or self.schema!=1 or not self.outcome or not self.evidence
            or not re.fullmatch('[0-9a-f]{64}',self.source_hash)
            or type(self.priority)!=int or not 0<=self.priority<=100
            or type(self.byte_budget)!=int or not 0<self.byte_budget<=65536
            or not 0<self.step_seconds<=10 or not 0<self.deadline<1e12
            or tuple(self.constraints)!=('create-only','no-external-effects')):
            raise ValueError("invalid goal contract")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def propose(source, deadline):
    raw=source.read_bytes()
    for m in re.finditer(r'^# (M(\d+)[A-Z]?) (.+)$',raw.decode('utf-8-sig'),re.M):
        if int(m[2])<2 or m[1]=='M6':
            continue
        yield Goal(m[1],m[3].strip(),'read back section and all task IDs',
                   max(1,100-int(m[2])),deadline,digest(raw))


def publish(path,data):
    if path.is_symlink():raise ValueError("link rejected")
    if path.exists():
        if path.read_bytes()!=data:raise ValueError('conflicting existing file')
        return False
    temp=path.parent/('.stage-'+uuid.uuid4().hex)
    try:
        with temp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(temp,path)
    finally:
        temp.unlink(missing_ok=True)
    return True


class Executive:
    goal_type = Goal
    def __init__(self,root=ROOT,clock=time.time):
        self.root=Path(root).resolve()
        self.source=self.root/'roadmap.md'
        self.files=self.root/'reference'
        self.files.mkdir(exist_ok=True)
        self.clock=clock
        for path in (self.files,self.source,self.root/'state.db'):
            if path.resolve()!=path or path.is_symlink():raise ValueError('redirected scope')
        self.db=sqlite3.connect(self.root/'state.db',timeout=10,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS goals(
          id TEXT PRIMARY KEY,contract TEXT,status TEXT,step INTEGER DEFAULT 0,
          retries INTEGER DEFAULT 0,due REAL DEFAULT 0,reason TEXT,proof TEXT);
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY,at REAL,id TEXT,status TEXT,step INTEGER,reason TEXT,
          elapsed_ms REAL,created_bytes INTEGER);
        CREATE TABLE IF NOT EXISTS experiments(
          fingerprint TEXT PRIMARY KEY,id TEXT,reason TEXT,hypothesis TEXT,status TEXT DEFAULT 'queued');
        """)

    def add(self,g):
        g.validate()
        raw=json.dumps(asdict(g),sort_keys=True)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.get(g.key)
            if old and old['contract']!=raw:raise ValueError('goal ID already bound')
            if not old:
                if any(not self.get(x) for x in g.depends):raise ValueError('unknown dependency or cycle')
                self.db.execute("INSERT INTO goals(id,contract,status) VALUES(?,?,'queued')",(g.key,raw))
                self.mark(g.key,'queued','approved goal queued')
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def get(self,key):
        return self.db.execute('SELECT * FROM goals WHERE id=?',(key,)).fetchone()

    def mark(self,key,state,reason,ms=0,size=0):
        self.db.execute('UPDATE goals SET status=?,reason=? WHERE id=?',(state,reason,key))
        r=self.get(key)
        self.db.execute('INSERT INTO events(at,id,status,step,reason,elapsed_ms,created_bytes) VALUES(?,?,?,?,?,?,?)',
                        (self.clock(),key,state,r['step'],reason,ms,size))
        if state in ('blocked','verified'):
            test=('replay failure on a copy with updated evidence' if state=='blocked'
                  else 'compare independent verification after restart')
            fp=digest((r['contract']+state+reason).encode())
            self.db.execute('INSERT OR IGNORE INTO experiments(fingerprint,id,reason,hypothesis) VALUES(?,?,?,?)',
                            (fp,key,reason,test))

    def control(self,key,op):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            r=self.get(key)
            if not r or r['status'] in ('verified','cancelled'):raise ValueError('no open goal')
            if op=='resume' and r['status'] in ('paused','blocked'):
                self.db.execute('UPDATE goals SET retries=0,due=0 WHERE id=?',(key,))
                self.mark(key,'queued','owner resumed from checkpoint')
            elif op in ('pause','cancel'):
                self.mark(key,'paused' if op=='pause' else 'cancelled','owner '+op)
            else:raise ValueError('invalid transition')
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def tick(self,after_publish=None):
        # Only one bounded step under a writer lock. A process crash rolls back
        # the transaction. Previously published output must match before reuse.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            for r in self.db.execute("""SELECT * FROM goals WHERE status IN ('queued','active','complete','retrying')
                ORDER BY json_extract(contract,'$.priority') DESC,due,id""").fetchall():
                g=self.goal_type(**json.loads(r['contract']))
                g.validate()
                if g.deadline<=self.clock():
                    self.mark(g.key,'blocked','deadline expired')
                    continue
                deps=[self.get(k)['status'] for k in g.depends]
                if any(x in ('blocked','cancelled') for x in deps):
                    self.mark(g.key,'blocked','dependency unavailable')
                    continue
                if r['due']>self.clock() or any(x!='verified' for x in deps):continue
                self.step(g,r,after_publish)
                self.db.commit()
                return True
            self.db.commit()
            return False
        except BaseException:
            self.db.rollback()
            raise

    def step(self,g,r,hook):
        key=g.key
        start=time.perf_counter()
        elapsed=lambda:round(1000*(time.perf_counter()-start),3)
        size=0
        try:
            if self.files.resolve()!=self.files or self.source.resolve()!=self.source:
                raise ValueError('scope changed')
            raw=self.source.read_bytes()
            if digest(raw)!=g.source_hash:raise ValueError('source changed')
            if r['step']:inspect(self.source,self.files,key,r['step'])
            if r['step']==2:
                proof=inspect(self.source,self.files,key,2)
                if digest(self.source.read_bytes())!=g.source_hash:raise ValueError('source changed')
                if elapsed()>1000*g.step_seconds:raise TimeoutError('verification over budget')
                self.db.execute('UPDATE goals SET proof=? WHERE id=?',(json.dumps(proof),key))
                self.mark(key,'verified','independent read-back matched',elapsed())
                return
            text=raw.decode('utf-8-sig').replace('\r\n','\n')
            match=re.search(r'^# '+key+r' .*?(?=^# |\Z)',text,re.M|re.S)
            if not match:raise ValueError('missing section')
            section=match[0].rstrip()+'\n'
            path=self.files/(key+('.json' if r['step'] else '.md'))
            data=section.encode()
            if r['step']:
                card=dict(id=key,title=section.splitlines()[0][2:],
                    tasks=re.findall(r'^- ('+key+r'\..*)$',section,re.M),
                    source_line=text.count('\n',0,match.start())+1,sha256=digest(data))
                data=json.dumps(card,ensure_ascii=False,indent=2).encode()
            if len(data)+(len(section.encode()) if r['step'] else 0)>g.byte_budget:
                raise ValueError('byte budget')
            if elapsed()>1000*g.step_seconds:raise TimeoutError('over budget')
            created=publish(path,data)
            size=len(data) if created else 0
            if hook:hook(path)
            inspect(self.source,self.files,key,r['step']+1)
            self.db.execute('UPDATE goals SET step=step+1,due=0,retries=0 WHERE id=?',(key,))
            self.mark(key,'active' if not r['step'] else 'complete',
                      ('created ' if created else 'recovered ')+path.name,elapsed(),size)
        except (ValueError,OSError) as exc:
            n=r['retries']+1
            retry=isinstance(exc,OSError) and n<=3
            self.db.execute('UPDATE goals SET retries=?,due=? WHERE id=?',(n,self.clock()+2**n,key))
            self.mark(key,'retrying' if retry else 'blocked',str(exc)[:240],elapsed(),size)

