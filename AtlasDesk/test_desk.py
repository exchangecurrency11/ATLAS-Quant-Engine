import unittest,tempfile,copy
from unittest.mock import patch
import desk
from desk import *

T=1797847200
class Tests(unittest.TestCase):
    def setUp(self):
        self.feeds={k:(False,'ok') for k in FEEDS}
        self.a=dict(frames={k:dict(c=[100,102,99,101,9],trend=1) for k in TF},
            pending=dict(side='bullish',retestKnownUTC=T,stop=99),occupied=False)
        self.rows={BTC:self.a,ETH:dict(copy.deepcopy(self.a),pending=None),SOL:dict(copy.deepcopy(self.a),pending=None)}
    def test_stop(self):
        self.a['pending']['stop']=103
        decide(self.rows,T,self.feeds)
        self.assertEqual(self.a['verdict'],'BEKLE')
    def test_news(self):
        self.feeds['BTC']=(None,'?')
        decide(self.rows,T,self.feeds)
        self.assertEqual(self.a['verdict'],'BEKLE')
    def test_portfolio(self):
        self.rows[SOL]=copy.deepcopy(self.a)
        decide(self.rows,T,self.feeds)
        self.assertTrue(all(x['verdict']=='BEKLE' for x in self.rows.values()))
    def test_trend(self):
        self.a['frames']['daily']['trend']=-1
        decide(self.rows,T,self.feeds)
        self.assertEqual(self.a['verdict'],'BEKLE')
    def test_costs(self):
        decide(self.rows,T,self.feeds)
        self.assertEqual(self.a['verdict'],'LONG')
        self.assertEqual(backtest([(T,self.a),(T+2*H,self.a)])['gaps'],1)
        self.assertAlmostEqual(backtest([(T,self.a),(T+H,self.a)])['net'],-.011791)
    def test_duplicate(self):
        with self.assertRaises(ValueError):read('{"x":1,"x":1}')
    def test_hourly(self):
        decide(self.rows,T,self.feeds)
        with tempfile.TemporaryDirectory() as d,patch.object(desk,'telegram',return_value=123) as sender:
            db=database(':memory:')
            for i in range(2):notify(db,T,self.rows,'page',Path(d),True)
            self.assertEqual(sender.call_count,1)
            self.assertNotIn('ETH',sender.call_args[0][0])
            db.close()
    def test_routine(self):
        self.a['pending']=None
        decide(self.rows,T,self.feeds)
        with tempfile.TemporaryDirectory() as d,patch.object(desk,'telegram',return_value=123) as sender:
            db=database(':memory:')
            notify(db,T,self.rows,'page',Path(d),True)
            sender.assert_not_called()
            notify(db,T-2*H,self.rows,'page',Path(d),True)
            self.assertIn('ETH',sender.call_args[0][0])
            db.close()
    def test_market(self):
        if not (HOME/'sample').exists():self.skipTest('offline sample only')
        source=Source(T,HOME/'sample')
        for s in PAIRS:self.assertEqual(len(source.asset(s)['history']),5)
    def test_isolation(self):
        if not (HOME/'sample').exists():self.skipTest('offline sample only')
        orig=Source.fetch
        def corrupt(self,path,branch):
            data=orig(self,path,branch)
            return data.replace(b'"1H_matches_daily": 5',b'"1H_matches_daily": 3')
        with tempfile.TemporaryDirectory() as d,patch.object(Source,'fetch',corrupt):
            rows=cycle(Path(d),T,HOME/'sample')
            self.assertEqual([s for s in PAIRS if 'error' in rows[s]],[ETH])
    def test_feed(self):
        with patch('engine.download',return_value=b'<rss><item><title>Critical incident</title><pubDate>Mon, 21 Dec 2026 09:00:00 GMT</pubDate></item></rss>'):
            self.assertTrue(news('BTC',T)[0])
