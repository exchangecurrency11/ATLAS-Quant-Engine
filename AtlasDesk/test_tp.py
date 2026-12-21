import test_desk
from test_desk import T
import unittest
from targets import *
from engine import decide

class TargetTests(unittest.TestCase):
    def test_short(self):
        self.assertEqual(plan(100,102,'SHORT')['targets'],[98,96,94])
    def test_collision(self):
        p=plan(100,98,'LONG')
        x=simulate(p,[dict(t=0,o=100,h=109,l=97,c=104)],bps=0)
        self.assertEqual((x['hits'],x['net']),(0,-1))
    def test_scale(self):
        p=plan(100,102,'SHORT')
        self.assertEqual(simulate(p,[dict(t=0,o=100,h=101,l=93,c=94)],bps=0)['net'],2)
    def test_timeout(self):
        p=plan(100,98,'LONG')
        bars=[dict(t=i*3600,o=100,h=101,l=99,c=101) for i in range(24)]
        self.assertIsNone(simulate(p,bars[:23]))
        self.assertEqual(simulate(p,bars,bps=0)['net'],.5)
    def test_reprice(self):
        t=test_desk.Tests()
        t.setUp()
        decide(t.rows,T,t.feeds)
        self.assertEqual(t.a['plan']['targets'],[103,105,107])
        self.assertEqual(track([(T,t.a),(T+3600,t.a)])[0]['actual']['targets'],[101,102,103])
    def test_partial(self):
        x=simulate(plan(100,99,'LONG'),[dict(t=0,o=100,h=102,l=100,c=101),dict(t=3600,o=101,l=98,h=101,c=99)],bps=0)
        self.assertEqual(x['hits'],2)
        self.assertAlmostEqual(x['net'],2/3)
    def test_veto(self):
        t=test_desk.Tests()
        t.setUp()
        t.a['pending']=None
        decide(t.rows,T,t.feeds)
        self.assertNotIn('plan',t.a)
