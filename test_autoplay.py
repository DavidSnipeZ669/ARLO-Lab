import unittest,tempfile
from mc_autoplay import *
from mc_promote import accepts
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net,cls.meta=load_active()
        cls.hud=cv2.imread(str(A/'proof/inspection.png'))[:,:,::-1].copy()
    def test_screens(self):
        self.assertIsNotNone(hud(self.hud))
        self.assertFalse(verify_quest(self.hud,self.hud,self.hud))
        self.assertFalse(verify_quest(self.hud,REFERENCE,self.hud))
        self.assertTrue(verify_quest(self.hud,REFERENCE,REFERENCE))
    def test_plan(self):
        choices=slot_choices(self.hud)
        key,probs=choose(self.net,self.meta,self.hud,choices)
        self.assertIn(key,choices)
        self.assertFalse(verify_slot(self.hud,self.hud,self.hud,key))
        self.assertEqual(len(probs[str(key)]),3)
        self.assertFalse(accepts(self.meta,self.meta))
    def test_stop(self):
        for args in [(False,False),(True,True),(True,False,True)]:
            sent=[]
            with self.assertRaises(RuntimeError):pulse(190,lambda:check(*args),lambda *args:sent.append(args))
            self.assertFalse(sent)
        sent=[]
        with self.assertRaises(KeyboardInterrupt):pulse(190,lambda:None,lambda k,d:sent.append(d),lambda _:(_ for _ in ()).throw(KeyboardInterrupt()))
        self.assertEqual(sent,[True,False])
    def test_intro(self):
        from mc_intro import layout,read_proof,fresh,verify_tick
        start=read_proof('fc522bfe7e3c-quest-after')
        self.assertTrue(verify_quest(self.hud,start,start))
        self.assertEqual(len(layout(start)),3)
        self.assertFalse(layout(self.hud))
        for point in layout(start):
            self.assertTrue(fresh(start,point))
            self.assertFalse(verify_tick(start,start,point))
        for point in layout(REFERENCE):
            self.assertFalse(fresh(REFERENCE,point))
            self.assertTrue(verify_tick(REFERENCE,REFERENCE,point))
    def test_real_screens(self):
        from mc_intro import read_proof,detail,layout,verify_tick
        game=read_proof('1e7bb48ef0e6-paused')
        self.assertTrue(paused(game))
        self.assertIsNone(hud(game))
        self.assertIsNone(detail(game))
        self.assertFalse(death(game))
        pts=layout(read_proof('fc522bfe7e3c-quest-after'))
        for i,run in enumerate(('7955a29847e7','7e9da6baef39','7e9da6baef39')):
            name=run+'-task'+str(i)
            self.assertTrue(detail(read_proof(name+'-before')))
            a,b=read_proof(name+'-after'),read_proof(name+'-confirm')
            self.assertTrue(verify_tick(a,b,pts[i]))
        self.assertTrue(verify_slot(read_proof('fc522bfe7e3c-slot-before'),read_proof('fc522bfe7e3c-slot-confirm'),read_proof('fc522bfe7e3c-slot-after'),50))
    def test_death(self):
        self.assertTrue(death_text('You Died! Respawn Title Screen'))
        self.assertFalse(death_text('Respawn'))
        with tempfile.TemporaryDirectory() as d:
            l=Ledger(Path(d),'test',self.meta)
            key=l.quest()
            for n in range(1,12):
                l.life(alive=True);l.life(dead=True)
                self.assertEqual(l.life(dead=True),min(n,10))
            l.db.close();l=Ledger(Path(d),'test',self.meta)
            self.assertEqual(l.quest(),key);self.assertEqual(l.life(),10);l.db.close()

    def test_chapter_border(self):
        from mc_chapters import selected,pinned,read_proof,TITLES,find
        self.assertFalse(pinned(read_proof('fc522bfe7e3c-quest-after')))
        view=read_proof('af2f5b91bc11-chapter40')
        self.assertTrue(pinned(view))
        self.assertTrue(selected(view,'Legendary Challenges'))
        self.assertFalse(selected(view,'Epic Challenges'))
        self.assertEqual(len({find(view,k) for k in TITLES if find(view,k)}),42)
        self.assertTrue(verify_quest(read_proof('fc522bfe7e3c-slot-after'),view,view))
    def test_rollback_isolated(self):
        from unittest.mock import patch
        import mc_promote as m
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.multiple(m,A=root,POINTER=root/'active.json'):
                m.atomic(m.POINTER,{'file':'simulated-replacement'})
                m.atomic(root/'previous.json',self.meta)
                m.run('rollback')
                self.assertEqual(m.load_active()[1],self.meta)
                m.atomic(root/'previous.json',dict(self.meta,sha='bad'))
                with self.assertRaises((AssertionError,ValueError)):m.run('rollback')
                self.assertEqual(m.load_active()[1],self.meta)
    def test_dialog(self):
        from mc_chapters import baby_dialog,read_proof
        self.assertTrue(baby_dialog(read_proof('6389cac9c13e-begin-dialog')))
        self.assertFalse(baby_dialog(read_proof('6389cac9c13e-chapter0')))
