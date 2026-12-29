from shared import *
from dataclasses import replace
import tempfile,unittest,sqlite3

class Acceptance(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.now=100.
        self.scope=Scope('Minecraft','Project Infinity','skyblock-A','0.1')
        self.cap=Capability('shadow',{**{k:k for k in REQUIRE},'questbook':'.','offhand':'F'},'fixture','1')
        self.released=[]
        self.start()
    def start(self):
        self.e=Shadow(self.t.name,self.cap,self.released.append,lambda:self.now)
        self.addCleanup(self.e.db.close)
    def intent(self,text):return Intent(text,'Twitch','owner',self.scope)
    def frame(self,*facts):
        self.now+=.1
        f=Observation(str(self.now),self.scope,self.now,facts)
        self.e.observe(f)
        return f
    def action(self,key,step,before,strategy='initial'):
        self.e.tick()
        return Action(key,self.e.next_seq(key),before.ref,step,self.now,strategy,self.cap.bindings[step])
    def send(self,key,step,*facts,strategy='initial'):
        b=self.frame()
        self.e.record(self.action(key,step,b,strategy),b)
        return self.e.finish(key,self.frame(*facts))
    def test_twitch_correction(self):
        original=self.intent('open questbook')
        k=self.e.submit(original,200)
        new=replace(self.intent('use . for questbook, not R or T'),supersedes=k,channel='voice')
        k2=self.e.submit(new,200)
        self.assertEqual(self.released,[k])
        b=self.frame()
        a=self.action(k2,'questbook',b)
        for bind in ['R','T','']:
            with self.assertRaises(ValueError):self.e.record(replace(a,binding=bind),b)
        self.e.record(a,b)
        self.e.db.close();self.start()
        self.assertFalse(self.e.tick())
        self.assertEqual(self.e.finish(k2,self.frame('quest panel')).state,'verified')
        self.assertEqual(json.loads(self.e.get(k2)['contract'])['intent']['supersedes'],k)
    def test_invalid_correction_does_not_cancel(self):
        i=self.intent('open questbook')
        key=self.e.submit(i,200)
        for invalid in (replace(i,owner='viewer'),replace(i,scope=replace(self.scope,world='B'))):
            with self.assertRaises(ValueError):self.e.submit(replace(invalid,supersedes=key),200)
        with self.assertRaises(ValueError):self.e.submit(replace(i,supersedes=key),99)
        self.assertEqual(self.released,[])
        self.assertTrue(self.send(key,'questbook','quest panel').terminal)
    def test_wrong_capability(self):
        self.cap.bindings['questbook']='T'
        with self.assertRaises(ValueError):self.e.submit(self.intent('open questbook'),200)
    def test_events(self):
        e=Event('a','Twitch','owner',self.scope,'open questbook',99,1.)
        key=self.e.ingest(e,200)
        self.assertEqual(key,self.e.ingest(replace(e,ref='b',channel='voice'),200))
        self.assertIsNone(self.e.ingest(replace(e,ref='c',quality=.5),200))
        self.assertIsNone(self.e.ingest(replace(e,ref='d',original='do not open questbook'),200))
        self.e.db.close();self.start()
        self.assertEqual(key,self.e.ingest(e,200))
        with self.assertRaises(ValueError):self.e.ingest(replace(e,original='No'),200)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM source_events').fetchone()[0],4)
    def test_unknown(self):
        for text in ['','No','never open questbook','get torch']:
            with self.assertRaises(ValueError):self.e.submit(self.intent(text),200)
    def test_offhand_and_default(self):
        for q,s in [('F is off-hand, not get torch','offhand'),('use default skyblock','skyblock default')]:
            k=self.e.submit(self.intent(q),200)
            self.assertTrue(self.send(k,s,REQUIRE[s]).terminal)
    def test_compound(self):
        k=self.e.submit(self.intent('Ultimine grass, collect seeds, plant and harvest'),200)
        for index,step in enumerate(['ultimine grass','collect seeds','plant','harvest']):
            self.assertEqual(self.send(k,step,REQUIRE[step]).terminal,index==3)
    def test_base(self):
        i=self.intent('build a base with 32 chests, usable space and a door')
        k=self.e.submit(i,200)
        self.assertEqual(k,self.e.submit(replace(i,channel='desktop'),201))
        self.send(k,'32 chests','32 accessible chests')
        self.send(k,'usable space','clear interior')
        o=self.send(k,'door','failed door')
        self.assertFalse(o.terminal)
        self.assertEqual(self.e.get(k)['status'],'blocked')
        self.e.control(k,'resume')
        with self.assertRaises(sqlite3.IntegrityError):self.send(k,'door','door opens and closes')
        self.assertTrue(self.send(k,'door','32 accessible chests','clear interior','door opens and closes',strategy='new viewpoint').terminal)
    def test_stale_prediction_cancel(self):
        k=self.e.submit(self.intent('open questbook'),200)
        b=self.frame();a=self.action(k,'questbook',b)
        with self.assertRaises(ValueError):self.e.observe(replace(b,source='prediction'))
        self.e.record(a,b)
        with self.assertRaises(ValueError):self.e.finish(k,b)
        self.e.control(k,'cancel')
        self.assertEqual(self.released,[k])
        with self.assertRaises(ValueError):self.e.finish(k,self.frame('quest panel'))
    def test_stale_before(self):
        k=self.e.submit(self.intent('open questbook'),200)
        b=self.frame();a=self.action(k,'questbook',b)
        self.now+=5
        with self.assertRaises(ValueError):self.e.record(a,b)
    def test_no_speech_wait(self):
        for i in range(8):self.e.narration.put_nowait('busy')
        k=self.e.submit(self.intent('open questbook'),200)
        self.assertTrue(self.send(k,'questbook','quest panel').terminal)
    def test_unknown_evidence(self):
        k=self.e.submit(self.intent('open questbook'),200)
        self.assertEqual(self.send(k,'questbook','different screen').state,'unknown')
if __name__=='__main__':unittest.main()
