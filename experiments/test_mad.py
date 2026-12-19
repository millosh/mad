import unittest,copy,json
from contract import ROOT,validate,Mock,closure
from simulate import SIZES,POLICIES,replay

class Tests(unittest.TestCase):
    def setUp(self):
        self.f=json.loads((ROOT/'fixtures.json').read_text())
        self.b=self.f['bundle']

    def test_schema(self):
        self.assertEqual(self.f['version'],1)
        validate(self.b)
        for case in self.f['changes']:
            with self.subTest(case=case):
                b=copy.deepcopy(self.b)
                m=next(m for m in b['modules'] if m['id']==case['module'])
                m[case['field']]=case['value']
                if case['expected']=='valid': validate(b)
                else:
                    with self.assertRaisesRegex(ValueError,'^'+case['expected']+'$'):
                        validate(b)
        self.b['schema']=2
        with self.assertRaisesRegex(ValueError,'schema'): validate(self.b)

    def test_messages(self):
        mock=Mock(self.b)
        for case in self.f['sequence']:
            q=case['request']
            r=mock.invoke(q,{q['service']} if case['grant'] else set())
            self.assertEqual(json.dumps(r,sort_keys=True),json.dumps(case['expected'],sort_keys=True))
        self.assertEqual(mock.used,2)
        self.assertEqual(mock.items,['item'])

    def test_boot(self):
        rules=dict(net=[['seed'],['catalog']],catalog=[['net']],worker=[['catalog']])
        for workers,seeds,expected in [('AAA','A',(2,2)),('ABC','A',(3,2)),
                                       ('ABC','AB',(3,3)),('ABC','',(3,0))]:
            live=cold=0
            for failed in 'ABC':
                left=set('ABC')-{failed}
                live+=bool(left.intersection(workers))
                cold+='worker' in closure(['seed'] if left.intersection(seeds) else [],rules)
            self.assertEqual((live,cold),expected)

    def test_replay(self):
        for n in SIZES:
            for p in POLICIES:
                with self.subTest(size=n,policy=p):
                    r=replay(n,p)
                    self.assertEqual((r['prompts'],r['decisions'],r['denied']),(1,1,1))
                    self.assertLessEqual(r['peak'],n)
                    self.assertEqual(r['unfinished'],0)
                    self.assertIsNotNone(r['recovery_ticks'])
                    self.assertEqual(r['requests'],r['completed']+r['expired'])
