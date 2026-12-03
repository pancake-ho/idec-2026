"""Functional checks on arithmetic, actual DRL updates, cache, resume and source."""
import copy
from pathlib import Path
import tempfile
import unittest
import numpy as np
import torch
from checks import read
from common import ROOT, digest
from audit_source import inspect
from drl.space import Space
from drl.ppo import train as train_ppo
from drl.environment import Environment
from cnn.integer import infer, rne, validate
from cnn.hardware import generate, lane_table, widths
from training import model_from_parent, parity, qat


class ApplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.cfg=read(ROOT/'config.json')
        cls.x=np.random.default_rng(9).integers(0,256,(16,28,28),dtype=np.uint8)

    def parent(self,seed=2026):
        return ROOT/'parents'/('int8_seed'+str(seed))/'weights.pt'

    def test_actual_source_point(self):
        report=inspect()
        self.assertEqual(report['lanes'],49)
        self.assertEqual(report['actual_coefficient_rows']['fc']['nonzero_second_term'],341)
        self.assertEqual(report['actual_coefficient_rows']['conv1']['nonzero_second_term'],0)
        self.assertEqual(report['actual_coefficient_rows']['conv2']['nonzero_second_term'],0)
        self.assertEqual(report['selected_point']['weight_bits'],[4,7,7])

    def test_space_and_states(self):
        space=Space(self.cfg['search_space'])
        self.assertEqual(space.size,216)
        configs={digest(space.config([a,b,c])) for a in range(6) for b in range(6) for c in range(6)}
        self.assertEqual(len(configs),216)
        stats=np.zeros((3,4),np.float32)
        self.assertEqual(space.state([],stats)[0],1)
        self.assertEqual(space.state([5],stats)[1],1)
        self.assertGreater(space.state([5],stats)[3],0)
        with self.assertRaises(ValueError):space.state([0,0,0],stats)

    def test_rne_negative_ties(self):
        x=np.arange(-31,32,dtype=np.int64)
        self.assertTrue(np.array_equal(rne(x,1),np.rint(x/2)))

    def test_three_parents_integer_parity(self):
        x=np.concatenate([self.x[:5],np.zeros((1,28,28),np.uint8),np.full((1,28,28),255,np.uint8)])
        for seed in (2026,2027,2028):
            model=model_from_parent(self.parent(seed),self.cfg['fixed_v28a'],self.x)
            self.assertEqual(sum(p.numel() for p in model.parameters()),401)
            self.assertEqual(parity(model,x)['n'],7)

    def test_search_extremes_and_qat_gradient(self):
        space=Space(self.cfg['search_space'])
        for actions in ([0,0,0],[5,5,5],[2,3,4]):
            model=model_from_parent(self.parent(),space.config(actions),self.x)
            parity(model,self.x[:3])
            model.zero_grad()
            loss=torch.nn.functional.cross_entropy(model(torch.from_numpy(self.x[:4].copy()).float()[:,None]/256),torch.tensor([0,1,2,3]))
            loss.backward()
            self.assertTrue(all(p.grad is not None and bool(torch.isfinite(p.grad).all()) for p in model.parameters()))
            self.assertGreater(float(model.wfc.grad.abs().sum()),0)

    def test_hardware_single_pass_and_widths(self):
        model=model_from_parent(self.parent(),self.cfg['fixed_v28a'],self.x)
        p=model.export_integer()
        with tempfile.TemporaryDirectory() as tmp:
            for backend in ('mul','shift'):
                folder=generate(p,Path(tmp)/backend,backend)
                core=(folder/'v28_dash_core.sv').read_text()
                engine=(folder/'v28_dash_engine.sv').read_text()
                self.assertIn("fc_issue_count < 5'd4",core)
                self.assertNotIn('fc_issue_term',core)
                self.assertIn('scores[rsp_fc_class]<=fc_score_now',core)
                self.assertEqual(engine.count('begin : G_LANE_'),49)
                self.assertIn('b3_h9',engine)
                self.assertIn('p2_a_comb',engine)
                self.assertNotIn('fc_mod16',engine)
            self.assertEqual(len(lane_table(p,0)),12)
            self.assertEqual(len(widths(p)['product_bits']),49)

    def test_tampered_integer_rejected(self):
        model=model_from_parent(self.parent(),self.cfg['fixed_v28a'],self.x)
        p=model.export_integer()
        p['fc_terms']=p['fc_terms'].copy()
        p['fc_terms'][0,0,0]+=3
        with self.assertRaises(ValueError):validate(p)

    def test_ppo_real_updates_and_exact_resume(self):
        space=Space(self.cfg['search_space'])
        options=copy.deepcopy(self.cfg['ppo'])
        options.update(episodes=8,episodes_per_update=4,epochs=2)
        stats=np.zeros((3,4),np.float32)
        def evaluate(config):
            reward=sum(config['weight_bits'])/24-sum(config['prune'])/500
            return dict(id=digest(config),reward=reward)
        with tempfile.TemporaryDirectory() as tmp:
            full=train_ppo(space,stats,evaluate,options,Path(tmp)/'full','fixture')
            calls=0
            def interrupted(config):
                nonlocal calls
                calls+=1
                if calls==5:raise KeyboardInterrupt()
                return evaluate(config)
            with self.assertRaises(KeyboardInterrupt):
                train_ppo(space,stats,interrupted,options,Path(tmp)/'resume','fixture')
            resumed=train_ppo(space,stats,evaluate,options,Path(tmp)/'resume','fixture')
            self.assertEqual(full,resumed)
            self.assertTrue(all(u['parameter_l2_change']>0 for u in full['updates']))
            with self.assertRaises(ValueError):train_ppo(space,stats,evaluate,options,Path(tmp)/'resume','wrong')

    def test_environment_cache_preserves_policy_rng(self):
        d=dict(x=self.x,y=np.arange(len(self.x),dtype=np.int64)%4)
        ctx=dict(parents={2026:self.parent()},calibration=self.x,data={'search':d})
        with tempfile.TemporaryDirectory() as tmp:
            env=Environment(ctx,self.cfg,Path(tmp),'fixture')
            before=torch.get_rng_state().clone()
            a=env(self.cfg['fixed_v28a'])
            self.assertTrue(torch.equal(before,torch.get_rng_state()))
            b=env(self.cfg['fixed_v28a'])
            self.assertEqual(a,b)
            self.assertTrue(torch.equal(before,torch.get_rng_state()))

    def test_qat_resume_keeps_selected_model(self):
        cfg=copy.deepcopy(self.cfg)
        cfg.update(qat_steps=2,qat_eval_every=1,batch_size=4)
        d=dict(x=self.x,y=np.arange(len(self.x),dtype=np.int64)%4,sample_id=np.array([str(i) for i in range(len(self.x))]))
        ctx=dict(parents={2026:self.parent()},calibration=self.x,data={k:d for k in ('train','search','selection','validation')})
        with tempfile.TemporaryDirectory() as tmp:
            a=qat(ctx,cfg['fixed_v28a'],2026,cfg,Path(tmp),'fixture')
            before=(Path(tmp)/'weights.pt').read_bytes()
            b=qat(ctx,cfg['fixed_v28a'],2026,cfg,Path(tmp),'fixture')
            self.assertEqual(before,(Path(tmp)/'weights.pt').read_bytes())
            self.assertEqual(a,b)


if __name__=='__main__':
    unittest.main(verbosity=2)
