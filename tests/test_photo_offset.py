"""S: wrong-world writes, false readiness and deletion after failed restore lose data silently."""
import json
import os
import pytest
from pathlib import Path
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]

FAKE = r'''#!/usr/bin/env -S uv run --no-project python
import json, os, pathlib, sys
args=sys.argv[1:]; p=pathlib.Path(os.environ['PHOTO_FAKE']); cfg=json.loads(p.read_text()); calls=p.with_suffix('.calls')
with calls.open('a') as f: f.write(json.dumps(args)+'\n')
cmd=args[0]; data={}
if cmd=='discover': data={'sessions':[{'url':'ws://localhost:63513/','sessionId':cfg.get('session','world-one')}]}
elif cmd=='doctor': data={'ready':True}
elif cmd=='inspect':
 id=args[1]
 if id=='owner': data={'id':id,'name':'user','parentId':'Root','isActive':True,'components':[{'id':'ur','type':'[FrooxEngine]FrooxEngine.UserRoot'},{'id':'pm','type':'[FrooxEngine]FrooxEngine.PhotoCaptureManager'},{'id':'eq','type':'[FrooxEngine]FrooxEngine.CommonAvatar.AvatarObjectSlot'}], 'children':[{'id':'view','components':[{'type':'[FrooxEngine]FrooxEngine.ViewReferenceController'}]}]}
 elif id=='camera': data={'id':id,'parentId':'preview','components':[{'id':'cam','type':'[FrooxEngine]FrooxEngine.Camera'}],'members':{'Position':{'id':'pos'},'Rotation':{'id':'rot'}}}
 elif id=='replacement': data={'id':id,'parentId':'offset'}
 elif id=='offset': data={'id':id,'parentId':'basis-owned','members':{'Position':{'id':'offset-position'}}}
 elif id=='preview': data={'id':id,'parentId':'photo','components':[]}
 else:
  kind='basis' if id=='basis-owned' else 'bridge'; b=json.loads((pathlib.Path(cfg['bundle'])/'bundle.json').read_text()); data={'id':id,'name':b['names'][kind],'parentId':cfg.get('source_parent','Root') if id==cfg.get('source') else ('preview' if kind=='basis' else 'Root'),'components':[]}
elif cmd=='component' and args[1]=='inspect':
 id=args[2]
 if id.startswith('$component:'):
  key=id.removeprefix('$component:'); doc=json.loads((pathlib.Path(cfg['bundle'])/'bridge.json').read_text()); cs={c['key']:c for n in [doc,*doc['children']] for c in n.get('components',[])}
  if key=='offset': data={'members':{'Value':{'id':'offset-value'}}}
  elif key=='offset-copy': data={'members':{'Source':{'targetId':'offset-value'},'Target':{'targetId':'offset-position'},'WriteBack':{'value':False}}}
  else: data={'members':{'Reference':{'targetId':('bridge-owned' if cs[key]['fields']['Reference']=='$slot:native-root' else cs[key]['fields']['Reference'])}}}
 elif id=='pm' and cfg.get('deployed') and cfg.get('unreadable_after_deploy'): print(json.dumps({'ok':False,'error':{'message':'readback unavailable'}})); sys.exit(1)
 elif id=='pm': data={'id':id,'type':'[FrooxEngine]FrooxEngine.PhotoCaptureManager','members':{**{k:{'targetId':v,'id':k+'-field'} for k,v in {'_cameraRoot':cfg.get('source','camera'),'_camera':'cam','_cameraPos':'pos','_cameraRot':'rot','_previewRoot':'preview'}.items()},'Enabled':{'value':True},'_timerActive':{'id':'timer'}}}
 elif id=='eq': data={'id':id,'members':{'Node':{'value':'Root'},'Equipped':{'id':'equipped'}}}
 else: data={'id':id,'members':{'Enabled':{'value':True}}}
elif cmd=='component' and args[1]=='set':
 cfg['stopped']=True; p.write_text(json.dumps(cfg))
elif cmd=='find': data=[{'id':'unadopted-root'}] if cfg.get('existing') else []
elif cmd=='diff': data={'operations':[]}
elif cmd=='apply':
 if cfg.get('partial') and 'bridge' in args[1]: print(json.dumps({'ok':False,'error':{'message':'partial apply'}})); sys.exit(1)
 manifest=json.loads(pathlib.Path(args[1]).read_text()); kind='basis' if 'basis-root'==manifest['slot']['key'] else 'bridge'; st=pathlib.Path(args[args.index('--state')+1]); st.write_text(json.dumps({'slots':{manifest['slot']['key']:{'id':kind+'-owned'},'basis-slot':{'id':'replacement'},'offset-slot':{'id':'offset'}}})); data={'writes':0}
elif cmd=='observe':
 members={'initial-user.Reference':{'targetId':'local-user'},'cleanup.Value':{'value':not cfg.get('restore_fail')},'status.Value':{'value':'UNINITIALIZED' if cfg.get('failed_ready_after_deploy') and cfg.get('deployed') else 'RESTORE_FAILED' if cfg.get('restore_fail') else ('CONFLICT' if cfg.get('source') else 'RESTORED')},'after-ref.Reference':{'targetId':'camera'},'stop.Value':{'value':cfg.get('stopped',False)},'run.Value':{'value':True},'replacement.Reference':{'targetId':'replacement'}}
 data={'values':{x:{'member':members.get(x.removeprefix('$member:'),{'value':False})} for x in args[1:] if x.startswith('$member:')}}
elif cmd=='flux':
 if args[1]=='deploy-manifest' and cfg.get('failed_ready_after_deploy'):
  cfg['deployed']=True; cfg['source']='replacement'; p.write_text(json.dumps(cfg))
 data={'success':True,'modules':[]}
if cmd=='inspect':
 data.setdefault('position',{'x':0,'y':0,'z':0}); data.setdefault('rotation',{'x':0,'y':0,'z':0,'w':1}); data.setdefault('scale',{'x':1,'y':1,'z':1})
print(json.dumps({'ok':True,'data':data}))
'''


def invoke(tmp_path, monkeypatch, *args):
    env = os.environ.copy()
    p = subprocess.run([sys.executable, '-m', 'scripts.photo_offset', *args], cwd=PROJECT, env=env, capture_output=True, text=True)
    return p, json.loads(p.stdout) if p.stdout.strip() else {}


def setup(tmp_path, monkeypatch):
    executable=tmp_path/'resoloop'; executable.write_text(FAKE); executable.chmod(0o755)
    config=tmp_path/'fake.json'; bundle=tmp_path/'bundle'; config.write_text(json.dumps({'bundle':str(bundle)}))
    monkeypatch.setenv('PHOTO_FAKE',str(config)); monkeypatch.setenv('PATH',str(tmp_path)+os.pathsep+os.environ['PATH'])
    p,r=invoke(tmp_path,monkeypatch,'prepare','--url','ws://localhost:63513','--user-root','owner','--output',str(bundle))
    assert p.returncode==0,(p.stdout,p.stderr)
    return config,bundle


def calls(config):
    return [json.loads(x) for x in config.with_suffix('.calls').read_text().splitlines()]


def mutate(config, **kw):
    d=json.loads(config.read_text()); d.update(kw); config.write_text(json.dumps(d)); config.with_suffix('.calls').write_text('')


def mutations(config):
    return [c for c in calls(config) if c[0] in ('apply',) or c[:2] in (['component','set'],['slot','delete'],['flux','deploy-manifest'])]


def test_connect_verified_target(tmp_path,monkeypatch):
    c,b=setup(tmp_path,monkeypatch)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode==0,(p.stdout,p.stderr)
    assert r['ready'] is True
    assert mutations(c)


def test_connect_foreign_session_does_not_mutate(tmp_path,monkeypatch):
    c,b=setup(tmp_path,monkeypatch); mutate(c,session='foreign')
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode!=0
    assert mutations(c)==[]


def test_partial_apply_is_not_ready(tmp_path,monkeypatch):
    c,b=setup(tmp_path,monkeypatch); mutate(c,partial=True)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode!=0
    assert r['ready'] is False
    assert 'basis-owned' in r['residualRoots']


def test_restore_failure_keeps_basis(tmp_path,monkeypatch):
    c,b=setup(tmp_path,monkeypatch)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b)); assert p.returncode==0
    mutate(c,restore_fail=True)
    p,r=invoke(tmp_path,monkeypatch,'disconnect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode!=0
    assert [x for x in calls(c) if x[:2]==['slot','delete']]==[]
    assert 'basis-owned' in r['residualRoots']


def test_disconnect_yields_third_source_without_overwrite(tmp_path,monkeypatch):
    # S: cleanup may free only our roots after source ownership has passed to a third party.
    c,b=setup(tmp_path,monkeypatch)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b)); assert p.returncode==0
    mutate(c,source='third-party')
    p,r=invoke(tmp_path,monkeypatch,'disconnect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode==0,(p.stdout,p.stderr)
    assert r['ok'] and not r['restored'] and not r['residualRoots']
    assert [x[2] for x in calls(c) if x[:2]==['slot','delete']]==['bridge-owned','basis-owned']
    assert all(x[:3]==['component','set','$component:stop'] for x in calls(c) if x[:2]==['component','set'])


def test_second_bundle_refuses_existing_bridge(tmp_path,monkeypatch):
    # S: independently prepared bundles must not create competing active bridges.
    c,b=setup(tmp_path,monkeypatch)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b)); assert p.returncode==0
    mutate(c,existing=True)
    p,r=invoke(tmp_path,monkeypatch,'prepare','--url','ws://localhost:63513','--user-root','owner','--output',str(tmp_path/'second-bundle'))
    assert p.returncode!=0
    assert mutations(c)==[]
    assert not r['ready']


def test_third_source_inside_own_untracked_child_keeps_basis(tmp_path,monkeypatch):
    # S: a source below our basis remains dependent even when that child is absent from apply state.
    c,b=setup(tmp_path,monkeypatch)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b)); assert p.returncode==0
    mutate(c,source='untracked-child',source_parent='basis-owned')
    p,r=invoke(tmp_path,monkeypatch,'disconnect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode!=0
    assert [x for x in calls(c) if x[:2]==['slot','delete']]==[]
    assert 'basis-owned' in r['residualRoots']


@pytest.mark.parametrize('unreadable', [False, True])
def test_failed_ready_reports_actual_or_unknown_application(tmp_path,monkeypatch,unreadable):
    # S: deployment may connect a real basis before a later validation fails. False must not imply observed restoration.
    c,b=setup(tmp_path,monkeypatch)
    mutate(c,failed_ready_after_deploy=True,unreadable_after_deploy=unreadable)
    p,r=invoke(tmp_path,monkeypatch,'connect','--url','ws://localhost:63513','--bundle',str(b))
    assert p.returncode!=0 and not r['ready']
    assert json.loads(c.read_text())['source']=='replacement'
    assert r['appliedKnown'] is (not unreadable)
    if unreadable:
        assert r['appliedError']
    else:
        assert r['applied'] is True
        assert r['observedSource']=='replacement'
    deploy=next(i for i,x in enumerate(calls(c)) if x[:2]==['flux','deploy-manifest'])
    later=calls(c)[deploy+1:]
    assert all(x[0] in ('discover','inspect','observe') or x[:2]==['component','inspect'] for x in later)
    assert 'basis-owned' in r['residualRoots']
