import json
from pathlib import Path
import tempfile
import unittest

from mesh_trial import Site, wait, elect
from quorum import choose, Unavailable
from transition_matrix import counts
from functools import partial


class Handoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.nodes = {}
        for k in 'ABC':
            node = Site(Path(temp.name),k)
            self.nodes[k] = node
            self.addCleanup(node.close)
        self.peers = {k:partial(n.request,'old') for k,n in self.nodes.items()}

    def test_order(self):
        for k,node in self.nodes.items():
            self.assertIsNone(node.request('old',2,1,None))
        self.assertEqual(choose(self.peers,1,1,'snapshot'),'snapshot')
        node = self.nodes['A']
        node.crash()
        wait(lambda:node.request('stage') == 'down', 3)
        self.peers.pop('A')
        plan = elect('B',self.peers,'A')
        self.assertEqual(elect('C',self.peers,'A'),plan)
        for key,peer in self.nodes.items():
            self.assertIsNone(peer.request('next',plan,2,2,None))
            self.assertIsNone(peer.request('old',1,99,None))
            if key!='A':
                self.assertFalse(peer.request('install',plan,'unrelated'))
            identity = peer.request('install',plan,'snapshot')
            self.assertEqual(peer.request('install',plan,'snapshot'),identity)
            self.assertFalse(peer.request('install',plan,'other'))
            self.assertIsNone(peer.request('next','wrong',2,2,None))
        self.assertNotEqual(node.new.identity,'A')
        pair = {k:partial(self.nodes[k].request,'next',plan) for k in 'AB'}
        self.assertEqual(choose(pair,2,2,'next'),'next')
        with self.assertRaises(Unavailable):
            choose(self.peers,1,100,'fork')

    def test_reject_bad_identity(self):
        node = self.nodes['C']
        node.crash()
        wait(lambda:node.request('stage') == 'down', 3)
        self.assertFalse(node.request('install',json.dumps(['B','C','C']),'data'))
        self.assertIsNone(node.new)

    def test_intersections(self):
        for f in range(1,6):
            self.assertEqual(counts(f,0)[1],0)
            self.assertEqual(counts(f,1)[1],__import__('math').comb(2*f,f))
            for r in range(1,2*f+2):
                self.assertGreater(counts(f,r)[1],0)
