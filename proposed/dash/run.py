#!/usr/bin/env python3
"""CPU-only V28A + offline DRL application to DASH. No original files are overwritten."""
import os
for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[key] = '2'
import argparse
import fcntl
from datetime import datetime, timezone
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import numpy as np
import torch
from checks import read, sha, require, metrics
from common import ROOT, digest, write_json
from data import prepare
from drl.space import Space
from drl.ppo import train as train_ppo
from drl.environment import Environment
from training import qat, scores_for
from cnn.integer import load as load_integer, infer
from cnn.hardware import generate
from cnn.verify import verify
from contracts import load_split, audit_splits
from reporting import render


def package_check():
    receipt = read(ROOT / 'receipt.json')
    for rel, value in receipt['sha256'].items():
        require(sha(ROOT / rel) == value, 'Package changed: ' + rel)
    return receipt


class Runner:
    def __init__(self, work, state):
        self.work, self.state = work, state
        self.current, self.started = 'preflight', time.monotonic()

    def task(self, name, function):
        folder = self.work / 'tasks' / name
        folder.mkdir(parents=True, exist_ok=True)
        self.current, self.started = name, time.monotonic()
        old = self.state['tasks'].get(name)
        if old and old['status'] == 'COMPLETED':
            for rel, value in old['artifact_sha256'].items():
                require(sha(folder / rel) == value, 'Completed task changed: ' + name + '/' + rel)
            print('REUSE_COMPLETED', name, flush=True)
            return read(folder / 'result.json')
        self.state['tasks'][name] = dict(status='RUNNING')
        write_json(self.work / 'state.json', self.state)
        print('START_TASK', name, flush=True)
        result = function(folder)
        write_json(folder / 'result.json', result)
        hashes = {str(p.relative_to(folder)): sha(p) for p in sorted(folder.rglob('*')) if p.is_file() and not p.is_symlink()}
        self.state['tasks'][name] = dict(status='COMPLETED', artifact_sha256=hashes, seconds=round(time.monotonic()-self.started, 2))
        write_json(self.work / 'state.json', self.state)
        print('COMPLETED_TASK', name, flush=True)
        return result


def search(ctx, cfg, folder, identity, env):
    space = Space(cfg['search_space'])
    fixed = env(cfg['fixed_v28a'])
    ppo = train_ppo(space, env.stats, env, cfg['ppo'], folder / 'ppo', identity)
    # Separate random generator: comparator cannot alter the PPO RNG or selection.
    rng = np.random.default_rng(cfg['random_seed'])
    rows = []
    for episode in range(cfg['random_proposals']):
        actions = [int(rng.integers(space.action_count)) for _ in range(3)]
        config = space.config(actions)
        result = env(config)
        rows.append(dict(episode=episode+1, config=config, reward=result['reward'], candidate_id=result['id']))
        print('RANDOM_EPISODE', episode+1, 'reward', round(result['reward'], 6), flush=True)
    random = dict(history=rows, selected=max(rows, key=lambda x: x['reward']))
    roles = {'fixed_v28a': fixed['config'], 'ppo': ppo['selected']['config'], 'random': random['selected']['config']}
    selected = {role: env.evaluate_selection(env(config)) for role, config in roles.items()}
    return dict(ppo=ppo, random=random, fixed=fixed, roles=roles, selection_fold_ptq_report=selected,
                search_space_size=space.size, unique_evaluated_candidates=len(list(env.folder.glob('*/result.json'))),
                equal_proposal_budget=cfg['ppo']['episodes'] == cfg['random_proposals'],
                proxy='generated lane product-register payload bits; NOT PPA', test_arrays_opened=False)


def freeze(ctx, cfg, work, search_result, trained, folder, identity):
    files, records = {}, {}
    for role, config in search_result['roles'].items():
        records[role] = {}
        for seed in cfg['seeds']:
            name = 'qat_' + digest(config)[:12] + '_seed' + str(seed)
            records[role][str(seed)] = dict(config=config, task=name,
                validation_selection_macro_f1=trained[name]['metrics']['selection']['macro_f1'])
            for file in ('weights.pt', 'weights_int.npz'):
                path = work / 'tasks' / name / file
                files[str(path.relative_to(work))] = sha(path)
    ordered = sorted(cfg['seeds'], key=lambda seed: (records['ppo'][str(seed)]['validation_selection_macro_f1'], seed))
    representative = ordered[len(ordered)//2]
    result = dict(identity=identity, application_role='ppo', representative_seed=representative, roles=records,
                  frozen_files=files, selection='PPO best observed search reward; median PPO CNN seed by validation_selection',
                  test_used=False, test_previously_reported=True, ppa='NOT_MEASURED')
    result['freeze_id'] = digest(result)
    application = folder / 'application'
    application.mkdir(exist_ok=True)
    task = records['ppo'][str(representative)]['task']
    for file in ('weights.pt', 'weights_int.npz'):
        shutil.copy2(work / 'tasks' / task / file, application / file)
    write_json(application / 'application.json', dict(freeze_id=result['freeze_id'], seed=representative,
        classes=['excellent','great','good','poor'], integer_sha256=sha(application/'weights_int.npz'),
        checkpoint_sha256=sha(application/'weights.pt'), input='uint8 N,28,28', output='four signed32 logits and grade',
        host_head=False, DRL_at_runtime=False, config=search_result['roles']['ppo']))
    va = ctx['data']['selection']
    ids = []
    for video in np.unique(va['video_id']):
        for grade in range(4):
            found = np.flatnonzero((va['video_id']==video)&(va['y']==grade))
            if len(found):
                ids.append(int(found[0]))
    np.savez_compressed(application / 'demo_inputs.npz', x=va['x'][ids], sample_id=va['sample_id'][ids], y=va['y'][ids])
    return result


def verify_frozen(work, frozen):
    check = dict(frozen)
    freeze_id = check.pop('freeze_id')
    require(digest(check)==freeze_id, 'Freeze record changed')
    for path, value in frozen['frozen_files'].items():
        require(sha(work/path)==value, 'Frozen model changed: '+path)


def evaluate_test(ctx, cfg, work, frozen, adv, folder):
    verify_frozen(work, frozen)
    path = adv / 'runs/avc4/data/test.npz'
    require(sha(path)==ctx['data_sha256']['test'], 'Test cohort identity differs')
    data = load_split(path, allow_test=True)
    audit = audit_splits(ctx['data']['train'], ctx['data']['validation'], data)
    roles = {}
    for role, records in frozen['roles'].items():
        roles[role] = {}
        for seed, record in records.items():
            p = load_integer(work / 'tasks' / record['task'] / 'weights_int.npz')
            scores = scores_for(p, data, cfg['batch_size'])
            prediction = scores.argmax(1)
            m = metrics(data['y'], prediction)
            m['videos'] = {str(v):metrics(data['y'][data['video_id']==v], prediction[data['video_id']==v]) for v in np.unique(data['video_id'])}
            roles[role][seed] = m
            np.savez_compressed(folder / (role+'_seed'+seed+'.npz'), sample_id=data['sample_id'], y=data['y'], prediction=prediction, scores=scores)
    verify_frozen(work, frozen)
    return dict(roles=roles, freeze_id=frozen['freeze_id'], split_audit=audit,
                test_previously_reported=True, test_used_for_selection=False, ppa='NOT_MEASURED')


def rtl(ctx, work, frozen, role, folder, args):
    verify_frozen(work, frozen)
    seed = str(frozen['representative_seed'])
    params = load_integer(work / 'tasks' / frozen['roles'][role][seed]['task'] / 'weights_int.npz')
    data, ids = ctx['data']['selection'], []
    for video in np.unique(data['video_id']):
        for grade in range(4):
            found = np.flatnonzero((data['video_id']==video)&(data['y']==grade))
            if len(found):
                ids.append(int(found[0]))
    report = verify(params, data['x'][ids], folder, args.iverilog, args.vvp, args.ivl_base)
    report.update(role=role, seed=int(seed), freeze_id=frozen['freeze_id'],
        validation_sample_ids=data['sample_id'][ids].tolist(), host_head=False, original_v28a_MNIST_parity=False)
    return report


def archive(work):
    target = work.parent / 'v28_dash_drl_review.tar.gz'
    temporary = target.with_name(target.name+'.tmp')
    with tarfile.open(temporary, 'w:gz') as tar:
        for base, prefix in [(work, ''), (ROOT, 'tool/')]:
            for p in sorted(base.rglob('*')):
                if not p.is_file() or p.is_symlink() or '__pycache__' in p.parts or p.name=='.lock' or p.name.endswith('.tmp'):
                    continue
                tar.add(p, arcname=prefix+str(p.relative_to(base)), recursive=False)
        log = work.parent/'run.log'
        if log.exists():
            tar.add(log, arcname='run.log')
    os.replace(temporary,target)
    return target


def doctor(adv):
    package_check()
    tools = {}
    for name in ('iverilog','vvp'):
        path = shutil.which(name)
        result = subprocess.run([path,'-V'],capture_output=True,text=True,timeout=15) if path else None
        tools[name] = dict(path=path,version=(result.stdout+result.stderr)[:1000] if result else None)
    import matplotlib
    source = read(ROOT/'parents/manifest.json')
    data = {s:dict(exists=(adv/'runs/avc4/data'/(s+'.npz')).is_file(),
                  expected_sha256=h) for s,h in source['data_sha256'].items()}
    print(__import__('json').dumps(dict(host=platform.node(),python=platform.python_version(),torch=torch.__version__,
        numpy=np.__version__,device='cpu',tools=tools,data=data,package_verified=True),indent=2),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['doctor','run'])
    parser.add_argument('--adv-root',type=Path,default=Path.cwd())
    parser.add_argument('--out',type=Path)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--iverilog',default='iverilog')
    parser.add_argument('--vvp',default='vvp')
    parser.add_argument('--ivl-base',default=os.environ.get('V28_IVL_BASE'))
    args=parser.parse_args()
    adv=args.adv_root.expanduser().resolve()
    if args.command=='doctor':
        doctor(adv)
        return
    require(args.out is not None,'--out is required')
    work=args.out.expanduser().resolve()
    rel=work.relative_to(adv)
    require(len(rel.parts)==3 and rel.parts[0]=='runs' and rel.parts[1].startswith('v28_dash_drl_') and rel.parts[2]=='work','Use runs/v28_dash_drl_*/work')
    require(ROOT not in work.parents and work!=ROOT,'Output overlaps tool')
    if args.resume:
        require((work/'state.json').is_file(),'Resume state missing')
    else:
        work.mkdir(parents=True,exist_ok=False)
    lock=(work/'.lock').open('a')
    fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    state=read(work/'state.json') if args.resume else dict(status='STARTED',tasks={})
    state.pop('error',None)
    state.pop('report_error',None)
    runner=Runner(work,state)
    stop=threading.Event()
    def heartbeat():
        while not stop.wait(30):
            print('RUNNING',runner.current,'seconds',int(time.monotonic()-runner.started),flush=True)
    thread=threading.Thread(target=heartbeat,daemon=True)
    thread.start()
    rc=1
    try:
        package_check()
        require(shutil.which(args.iverilog) and shutil.which(args.vvp),'Activate lab with iverilog/vvp; no expensive training has started')
        import matplotlib
        cfg=read(ROOT/'config.json')
        cpus=sorted(os.sched_getaffinity(0))[:cfg['threads']]
        os.sched_setaffinity(0,set(cpus))
        torch.set_num_threads(len(cpus))
        torch.set_num_interop_threads(1)
        torch.use_deterministic_algorithms(True)
        ctx=prepare(adv,cfg,work)
        identity=digest(dict(receipt=sha(ROOT/'receipt.json'),cfg=cfg,inputs=ctx['inputs'],
            python=platform.python_version(),torch=torch.__version__,numpy=np.__version__))
        if args.resume and state.get('identity') is not None:
            require(state['identity']==identity,'Resume data/runtime/package differs')
        state.update(identity=identity,status='RUNNING',host=platform.node(),started_utc=datetime.now(timezone.utc).isoformat(),
            cpu_affinity=cpus,device='cpu',docker=False,sudo=False,ppa='NOT_MEASURED')
        write_json(work/'state.json',state)
        env=Environment(ctx,cfg,work/'candidates',identity)
        result=runner.task('search',lambda d:search(ctx,cfg,d,identity,env))
        trained={}
        for role, config in result['roles'].items():
            for seed in cfg['seeds']:
                name='qat_'+digest(config)[:12]+'_seed'+str(seed)
                trained[name]=runner.task(name,lambda d,c=config,s=seed:qat(ctx,c,s,cfg,d,identity))
        frozen=runner.task('freeze',lambda d:freeze(ctx,cfg,work,result,trained,d,identity))
        verify_frozen(work,frozen)
        runner.task('test',lambda d:evaluate_test(ctx,cfg,work,frozen,adv,d))
        for role in ('fixed_v28a','ppo','random'):
            runner.task('rtl_'+role,lambda d,r=role:rtl(ctx,work,frozen,r,d,args))
        verify_frozen(work,frozen)
        require(all(sha(p)==value for p,value in ctx['inputs'].items()),'An original input changed')
        state.update(status='COMPLETED_V28A_DASH_DRL_FUNCTIONAL_APPLICATION',original_inputs_unchanged=True,
                     rtl='PASS_ACTUAL_SERVER_SIMULATION',test_used_for_selection=False)
        rc=0
    except (Exception,KeyboardInterrupt) as exc:
        state.update(status='FAILED_OR_INTERRUPTED',error=type(exc).__name__+': '+str(exc))
        (work/'error.log').write_text(traceback.format_exc())
        print('PIPELINE_ERROR',state['error'],flush=True)
    finally:
        stop.set()
        thread.join(timeout=1)
        state['exit_code']=rc
        write_json(work/'state.json',state)
        try:
            render(work,state)
        except Exception as exc:
            state['report_error']=str(exc)
            if rc==0:
                rc=1
                state.update(status='FUNCTIONAL_PASS_REPORT_FAILED',exit_code=rc)
            write_json(work/'state.json',state)
        path=archive(work)
        print('PIPELINE_STATUS',state['status'],flush=True)
        print('REVIEW_ARCHIVE',path,flush=True)
    raise SystemExit(rc)


if __name__=='__main__':
    main()
