import unittest, subprocess, sys, tempfile
from dataclasses import replace
from unittest.mock import patch
from executive import *

class Cases(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        (self.root/'roadmap.md').write_bytes((ROOT/'roadmap.md').read_bytes())
        self.now=time.time()
        self.e=Executive(self.root,lambda:self.now)
        self.addCleanup(self.e.db.close)
        self.a,self.b,*_=propose(self.e.source,self.now+1000)
        self.e.add(self.a)

    def drain(self):
        for _ in range(200):
            if not self.e.tick():return
        self.fail('not idle')

    def test_recover(self):
        code="""import sys,os
from executive import *
e=Executive(Path(sys.argv[1]))
e.tick(lambda path:os._exit(18))
"""
        for step in (0,1):
            result=subprocess.run([sys.executable,'-B','-c',code,str(self.root)],timeout=10,cwd=Path(__file__).parent)
            self.assertEqual(result.returncode,18)
            self.assertEqual(self.e.get('M2')['step'],step)
            path=self.e.files/('M2.json' if step else 'M2.md')
            before=path.stat().st_mtime_ns,path.stat().st_ino
            self.e.tick()
            self.assertEqual(before,(path.stat().st_mtime_ns,path.stat().st_ino))
            self.assertTrue(self.e.get('M2')['reason'].startswith('recovered'))
        self.drain()
        self.assertEqual(self.e.get('M2')['status'],'verified')

    def test_twenty(self):
        goals=list(propose(self.e.source,self.now+1000))[:20]
        for g in goals:self.e.add(g)
        self.drain()
        for g in goals:
            self.assertEqual(self.e.get(g.key)['status'],'verified',dict(self.e.get(g.key)))
            inspect(self.e.source,self.e.files,g.key,2)
        self.assertEqual(len(list(self.e.files.iterdir())),40)
        self.assertFalse(self.e.tick())

    def test_cancel_pause(self):
        self.e.add(replace(self.b,depends=('M2',)))
        self.e.tick()
        self.e.control('M2','pause')
        self.assertFalse(self.e.tick())
        self.e.control('M2','resume')
        self.e.tick()
        self.e.control('M2','cancel')
        self.drain()
        self.assertEqual(self.e.get('M3')['status'],'blocked')
        with self.assertRaises(ValueError):self.e.control('M2','resume')

    def test_tamper(self):
        self.e.tick()
        self.e.tick()
        p=self.e.files/'M2.json'
        p.write_text('{}')
        self.drain()
        self.assertEqual(self.e.get('M2')['status'],'blocked')
        self.assertEqual(p.read_text(),'{}')

    def test_backoff(self):
        with patch('executive.publish',side_effect=PermissionError('busy')):
            for delay in (2,4,8):
                self.assertTrue(self.e.tick())
                self.assertFalse(self.e.tick())
                self.now+=delay
            self.assertTrue(self.e.tick())
            self.assertEqual(self.e.get('M2')['status'],'blocked')
        self.e.control('M2','resume')
        self.drain()
        self.assertEqual(self.e.get('M2')['status'],'verified')

    def test_contract(self):
        for bad in [dict(key='../oops'),dict(scope='live'),dict(depends=('M3',)),dict(priority=True),dict(byte_budget=-1)]:
            with self.assertRaises(ValueError):self.e.add(replace(self.b,**bad))
        self.e.add(replace(self.b,byte_budget=8))
        self.drain()
        self.assertEqual(self.e.get('M3')['status'],'blocked')

    def test_stale(self):
        self.e.source.write_text('changed')
        self.drain()
        self.assertEqual(self.e.get('M2')['status'],'blocked')
        self.assertEqual(list(self.e.files.iterdir()),[])

    def test_expiry(self):
        self.now+=1001
        self.drain()
        self.assertEqual(self.e.get('M2')['status'],'blocked')

    def test_two_workers(self):
        for g in list(propose(self.e.source,self.now+1000))[:10]:self.e.add(g)
        code="from executive import *;import sys;e=Executive(sys.argv[1])\nwhile e.tick():pass"
        workers=[subprocess.Popen([sys.executable,'-B','-c',code,str(self.root)],
                   cwd=Path(__file__).parent,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) for _ in range(2)]
        self.assertEqual([p.wait(20) for p in workers],[0,0])
        self.assertEqual(self.e.db.execute("select count(*) from events where reason like 'created %'").fetchone()[0],20)
        self.assertEqual(self.e.db.execute("select count(*) from goals where status='verified'").fetchone()[0],10)

