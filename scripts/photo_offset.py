"""One-shot native photo-offset bootstrap. World writes go exclusively through resoloop."""
from __future__ import annotations

import argparse
import json
import os
import signal
from pathlib import Path
import shutil
import subprocess
from typing import Sequence
import uuid

PROJECT = Path(__file__).resolve().parents[1]
CONTENT = PROJECT / 'content/photo-offset'
FLUX = PROJECT / 'flux/photo-offset'


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


class BridgeError(RuntimeError):
    pass


class CLI:
    def __init__(self, url, bundle):
        self.url, self.bundle = url, bundle
        self.logs = bundle / 'calls'
        self.logs.mkdir(exist_ok=True)
        self.index = len(list(self.logs.glob('*.json')))

    def call(self, *args):
        self.index += 1
        argv = ['resoloop', *map(str, args), '--url', self.url, '--json']
        process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
            raise BridgeError(f'CLI timed out: {args[:2]}; process group stopped')
        p = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
        try:
            result = json.loads(p.stdout)
        except ValueError:
            result = {'ok': False, 'error': 'invalid CLI JSON', 'stdout': p.stdout}
        save(self.logs / f'{self.index:04}.json', {'argv': argv, 'exit': p.returncode, 'stderr': p.stderr, 'result': result})
        if p.returncode or not result.get('ok'):
            raise BridgeError(f'CLI failed: {args[:2]} (see calls/{self.index:04}.json)')
        return result['data']

    def session(self):
        matches = [s['sessionId'] for s in self.call('discover')['sessions']
                   if s.get('url', '').rstrip('/') == self.url.rstrip('/') and s.get('sessionId')]
        if len(matches) != 1:
            raise BridgeError('Stable world-session identity unavailable or ambiguous')
        return matches[0]


def one(items, condition):
    selected = [x for x in items if condition(x)]
    if len(selected) != 1:
        raise BridgeError('Required unique runtime target unavailable')
    return selected[0]


def component(slot, typename):
    return one(slot['components'], lambda x: x['type'] == '[FrooxEngine]FrooxEngine.' + typename)


def observe_target(cli, owner, baseline=None, replacement=None, allow_foreign=False):
    root = cli.call('inspect', owner, '--depth', '1')
    ur = component(root, 'UserRoot')
    if not root['isActive']:
        raise BridgeError('User root is inactive')
    pm = component(root, 'PhotoCaptureManager')
    eq = component(root, 'CommonAvatar.AvatarObjectSlot')
    view = one(root['children'], lambda s: any(c['type'] == '[FrooxEngine]FrooxEngine.ViewReferenceController' for c in s['components']))
    photo = cli.call('component', 'inspect', pm['id'])['members']
    equipped = cli.call('component', 'inspect', eq['id'])['members']
    if equipped['Node']['value'] != 'Root':
        raise BridgeError('Equipped link is not the avatar root link')
    standard = baseline or photo['_cameraRoot']['targetId']
    if not allow_foreign and photo['_cameraRoot'].get('targetId') not in (standard, replacement):
        raise BridgeError('Third-party camera source; refusing connection')
    camera = cli.call('inspect', standard, '--depth', '0')
    preview = cli.call('inspect', photo['_previewRoot']['targetId'], '--depth', '0')
    cam = component(camera, 'Camera')
    if (camera['parentId'] != preview['id'] or photo['_camera']['targetId'] != cam['id']
            or photo['_cameraPos']['targetId'] != camera['members']['Position']['id']
            or photo['_cameraRot']['targetId'] != camera['members']['Rotation']['id']):
        raise BridgeError('Standard Camera/output relationship could not be verified')
    return {'owner': owner, 'ownerName': root['name'], 'userRootComponent': ur['id'],
            'photo': pm['id'], 'equipped': eq['id'], 'equippedField': equipped['Equipped']['id'],
            'sourceField': photo['_cameraRoot']['id'], 'baseline': standard,
            'camera': cam['id'], 'position': photo['_cameraPos']['targetId'],
            'rotation': photo['_cameraRot']['targetId'], 'preview': preview['id'],
            'previewParent': preview['parentId'], 'view': view['id'],
            'timer': photo['_timerActive']['id'], 'enabled': photo['Enabled']['value']}


def nodes(document):
    yield document
    for child in document.get('children', []):
        yield from nodes(child)


def components(document):
    return {c['key']: c for n in nodes(document) for c in n.get('components', [])}


def declarations(bundle, info):
    basis = read(CONTENT / 'bridge-basis.template.json')
    bridge = read(CONTENT / 'bridge.template.json')
    basis['ownership']['key'] = 'tools-photo-offset-basis'
    bridge['ownership']['key'] = 'tools-photo-offset-bridge'
    basis['slot'].update(name='ResoLoop_Test_PhotoOffset_Basis', parent=info['preview'])
    bridge['slot'].update(name='ResoLoop_Test_PhotoOffset_Bridge', parent='Root')
    cs = components(bridge)
    refs = {'owner-root': info['owner'], 'equipped-ref': info['equippedField'],
            'source-ref': info['sourceField'], 'baseline': info['baseline'],
            'preview': info['preview'], 'view': info['view'], 'timer': info['timer'], 'replacement': info['baseline']}
    for key, value in refs.items():
        cs[key]['fields'] = {'Reference': value}
    cs['offset-copy']['fields']['Target'] = '$member:offset.Value'
    save(bundle / 'basis.json', basis)
    save(bundle / 'bridge.json', bridge)
    manifest = read(FLUX / 'native-lifecycle.flux.json')
    manifest.update(projectDirectory='source', worldState='bridge-state.json', deployState='deploy-state.json')
    for module in manifest['modules']:
        module['source'] = 'source/' + module['name'] + '.pg'
    save(bundle / 'bridge.flux.json', manifest)
    source = bundle / 'source'
    source.mkdir()
    for name in ['InitialUser', 'NativeMode', 'EquippedSettings', 'SessionController']:
        shutil.copy2(FLUX / f'{name}.pg', source / f'{name}.pg')
    shutil.copy2(FLUX / 'protograph.toml', source / 'protograph.toml')
    return {'basis': basis['slot']['name'], 'bridge': bridge['slot']['name']}


def state_id(bundle, kind, key):
    path = bundle / f'{kind}-state.json'
    return read(path).get('slots', {}).get(key, {}).get('id') if path.exists() else None


def residuals(bundle):
    return [x for kind, key in [('bridge', 'native-root'), ('basis', 'basis-root')]
            if (x := state_id(bundle, kind, key)) and x not in read(bundle / 'bundle.json').get('deleted', [])]


def verify_roots(cli, b):
    for kind, key, parent in [('bridge', 'native-root', 'Root'), ('basis', 'basis-root', b['target']['preview'])]:
        ident = state_id(cli.bundle, kind, key)
        if ident and ident not in b.get('deleted', []):
            root = cli.call('inspect', ident, '--depth', '0')
            if root['id'] != ident or root['name'] != b['names'][kind] or root['parentId'] != parent or ident in ('Root', b['target']['owner'], b['target']['baseline']):
                raise BridgeError('Owned root identity/parent mismatch; do not adopt/delete')
        elif not b.get('deleted'):
            found = cli.call('find', '--name', b['names'][kind], '--exact', '--under', parent, '--direct-children')
            if found:
                raise BridgeError('Unknown existing root; adoption forbidden')


def diff_apply(cli, kind):
    document = cli.bundle / f'{kind}.json'
    state = cli.bundle / f'{kind}-state.json'
    diff = cli.call('diff', document, '--state', state, '--brief')
    previous = state.exists()
    for op in diff.get('operations', []):
        if op['action'] in ('delete', 'recreate') or (not previous and op['action'] not in ('create', 'no-op')):
            raise BridgeError('Unsafe declaration diff; review required')
    cli.call('apply', document, '--state', state)


def values(cli, *names):
    result = cli.call('observe', *['$member:' + n for n in names], '--state', cli.bundle / 'bridge-state.json')['values']
    return {n: result['$member:' + n]['member'].get('targetId', result['$member:' + n]['member'].get('value')) for n in names}


def wire_basis(cli):
    bridge = read(cli.bundle / 'bridge.json')
    cs = components(bridge)
    replacement = state_id(cli.bundle, 'basis', 'basis-slot')
    offset = cli.call('inspect', state_id(cli.bundle, 'basis', 'offset-slot'), '--depth', '0')
    cs['replacement']['fields'] = {'Reference': replacement}
    cs['offset-copy']['fields'] = {'Source': '$member:offset.Value', 'Target': offset['members']['Position']['id'], 'WriteBack': False}
    save(cli.bundle / 'bridge.json', bridge)


def verify_bindings(cli, b):
    bridge = read(cli.bundle / 'bridge.json')
    for key, parent in [('basis-root', b['target']['preview']), ('offset-slot', state_id(cli.bundle, 'basis', 'basis-root')), ('basis-slot', state_id(cli.bundle, 'basis', 'offset-slot'))]:
        slot = cli.call('inspect', state_id(cli.bundle, 'basis', key), '--depth', '0')
        if slot['parentId'] != parent:
            raise BridgeError('Basis hierarchy readback failed')
        expected = {'rotation': {'x': 0, 'y': 0, 'z': 0, 'w': 1}, 'scale': {'x': 1, 'y': 1, 'z': 1}}
        if key != 'offset-slot':
            expected['position'] = {'x': 0, 'y': 0, 'z': 0}
        for attribute, axes in expected.items():
            if any(not abs(slot[attribute][axis] - value) < 0.00001 for axis, value in axes.items()):
                raise BridgeError('Basis transform readback failed; runtime offset is preserved')
    for key in ['owner-root', 'equipped-ref', 'source-ref', 'baseline', 'preview', 'view', 'timer', 'replacement', 'self-root']:
        expected = components(bridge)[key]['fields']['Reference']
        if expected == '$slot:native-root':
            expected = state_id(cli.bundle, 'bridge', 'native-root')
        observed = cli.call('component', 'inspect', '$component:' + key, '--state', cli.bundle / 'bridge-state.json')
        if observed['members']['Reference'].get('targetId') != expected:
            raise BridgeError(f'Binding readback failed: {key}')
    copy = cli.call('component', 'inspect', '$component:offset-copy', '--state', cli.bundle / 'bridge-state.json')['members']
    offset = cli.call('component', 'inspect', '$component:offset', '--state', cli.bundle / 'bridge-state.json')['members']['Value']['id']
    if copy['Source'].get('targetId') != offset or copy['Target'].get('targetId') != components(bridge)['offset-copy']['fields']['Target'] or copy['WriteBack'].get('value') is not False:
        raise BridgeError('Offset ValueCopy binding failed')
    observed = values(cli, 'initial-user.Reference', 'status.Value', 'run.Value', 'stop.Value')
    if not observed['initial-user.Reference'] or observed['status.Value'] not in ('RESTORED', 'APPLIED') or observed['run.Value'] is not True or observed['stop.Value'] is not False:
        raise BridgeError('Native capture/controller not ready')
    photo = cli.call('component', 'inspect', b['target']['photo'])['members']
    current = photo['_cameraRoot'].get('targetId')
    replacement = state_id(cli.bundle, 'basis', 'basis-slot')
    if current not in (b['target']['baseline'], replacement):
        raise BridgeError('Unexpected source after connection')
    return current == replacement


def observe_application(cli, b):
    """Read actual application independently of bootstrap readiness; never recover by writing."""
    if cli.session() != b['sessionId']:
        raise BridgeError('Application unknown: world session differs from bundle')
    replacement = state_id(cli.bundle, 'basis', 'basis-slot')
    if observe_target(cli, b['target']['owner'], b['target']['baseline'], replacement, allow_foreign=True) != b['target']:
        raise BridgeError('Application unknown: prepared target no longer matches')
    photo = cli.call('component', 'inspect', b['target']['photo'])['members']['_cameraRoot']
    if photo['id'] != b['target']['sourceField'] or not photo.get('targetId'):
        raise BridgeError('Application unknown: source identity/target unavailable')
    return bool(replacement and photo['targetId'] == replacement), photo['targetId']


def run(args):
    bundle = Path(args.output if args.command == 'prepare' else args.bundle).resolve()
    if args.command == 'prepare':
        bundle.mkdir(parents=True, exist_ok=False)
    cli = CLI(args.url, bundle)
    result = {'ok': False, 'ready': False, 'applied': False, 'appliedKnown': False, 'restored': False, 'residualRoots': []}
    b = None
    try:
        session = cli.session()
        if args.command == 'prepare':
            if cli.call('doctor').get('ready') is not True:
                raise BridgeError('resoloop doctor is not ready')
            target = observe_target(cli, args.user_root)
            names = declarations(bundle, target)
            b = {'schemaVersion': 1, 'sessionId': session, 'target': target, 'names': names, 'deleted': [], 'phase': 'prepared'}
            save(bundle / 'bundle.json', b)
            verify_roots(cli, b)
            for kind in ('basis', 'bridge'):
                cli.call('validate', bundle / f'{kind}.json')
                cli.call('diff', bundle / f'{kind}.json', '--state', bundle / f'{kind}-state.json', '--brief')
            cli.call('flux', 'validate-manifest', bundle / 'bridge.flux.json')
            result.update(ok=True, appliedKnown=True, observedSource=target['baseline'])
        else:
            b = read(bundle / 'bundle.json')
            if session != b['sessionId']:
                raise BridgeError('World session differs from prepared bundle')
            replacement = state_id(bundle, 'basis', 'basis-slot')
            target = observe_target(cli, b['target']['owner'], b['target']['baseline'], replacement, args.command == 'disconnect')
            if target != b['target']:
                raise BridgeError('User/photo/Camera baseline changed; prepare a new bundle')
            verify_roots(cli, b)
            if args.command == 'connect':
                if b['phase'] == 'disconnected':
                    raise BridgeError('Retired bundle; prepare a fresh bundle')
                diff_apply(cli, 'basis')
                wire_basis(cli)
                diff_apply(cli, 'bridge')
                if b['phase'] != 'ready':
                    cli.call('flux', 'validate-manifest', bundle / 'bridge.flux.json')
                    cli.call('flux', 'deploy-manifest', bundle / 'bridge.flux.json')
                applied = verify_bindings(cli, b)
                b['phase'] = 'ready'
                save(bundle / 'bundle.json', b)
                result.update(ok=True, ready=True, applied=applied, appliedKnown=True, observedSource=state_id(bundle, 'basis', 'basis-slot') if applied else b['target']['baseline'])
            else:
                root = state_id(bundle, 'bridge', 'native-root')
                cleanup_source = b.get('cleanupSource', b['target']['baseline'])
                if root and root not in b['deleted']:
                    cli.call('component', 'set', '$component:stop', 'Value', 'true', '--state', bundle / 'bridge-state.json')
                    flags = values(cli, 'stop.Value', 'cleanup.Value', 'status.Value', 'after-ref.Reference')
                    photo = cli.call('component', 'inspect', b['target']['photo'])['members']
                    cleanup_source = photo['_cameraRoot'].get('targetId')
                    own_slots = {entry['id'] for kind in ('basis', 'bridge') for entry in read(bundle / f'{kind}-state.json')['slots'].values()}
                    standard_restored = flags == {'stop.Value': True, 'cleanup.Value': True, 'status.Value': 'RESTORED', 'after-ref.Reference': b['target']['baseline']} and cleanup_source == b['target']['baseline']
                    yielded = flags['stop.Value'] is True and flags['status.Value'] == 'CONFLICT' and cleanup_source and cleanup_source != b['target']['baseline'] and cleanup_source not in own_slots
                    if yielded:
                        cursor = cleanup_source
                        for _ in range(64):
                            if cursor in own_slots:
                                raise BridgeError('Source still references an owned helper descendant; retained')
                            if cursor == 'Root':
                                break
                            cursor = cli.call('inspect', cursor, '--depth', '0')['parentId']
                        else:
                            raise BridgeError('Source ancestry unverified; helpers retained')
                    if not (standard_restored or yielded):
                        raise BridgeError('Native restoration unconfirmed; helpers retained')
                    verify_roots(cli, b)
                    cli.call('slot', 'delete', root, '--yes')
                    b['cleanupSource'] = cleanup_source
                    b['deleted'].append(root)
                    save(bundle / 'bundle.json', b)
                photo = cli.call('component', 'inspect', b['target']['photo'])['members']
                if photo['_cameraRoot'].get('targetId') != cleanup_source:
                    raise BridgeError('Camera source changed during cleanup; basis retained')
                basis = state_id(bundle, 'basis', 'basis-root')
                if basis and basis not in b['deleted']:
                    verify_roots(cli, b)
                    cli.call('slot', 'delete', basis, '--yes')
                    b['deleted'].append(basis)
                b['phase'] = 'disconnected'
                save(bundle / 'bundle.json', b)
                if observe_target(cli, b['target']['owner'], b['target']['baseline'], allow_foreign=True) != b['target']:
                    raise BridgeError('Protected target changed after cleanup')
                for kind, parent in [('bridge', 'Root'), ('basis', b['target']['preview'])]:
                    if cli.call('find', '--name', b['names'][kind], '--exact', '--under', parent, '--direct-children'):
                        raise BridgeError('Helper removal readback failed')
                final_source = cli.call('component', 'inspect', b['target']['photo'])['members']['_cameraRoot'].get('targetId')
                if final_source != cleanup_source:
                    raise BridgeError('Camera source changed after cleanup')
                result.update(ok=True, restored=cleanup_source == b['target']['baseline'], appliedKnown=True, observedSource=final_source)
    except (BridgeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        result['error'] = str(exc)
        if b is not None and args.command != 'prepare':
            try:
                result['applied'], result['observedSource'] = observe_application(cli, b)
                result['appliedKnown'] = True
            except (BridgeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as observation_error:
                result['appliedError'] = str(observation_error)
        else:
            result['appliedError'] = 'Application was not observed for a verified bundle target'
    if (bundle / 'bundle.json').exists():
        result['residualRoots'] = residuals(bundle)
    save(bundle / f'result-{args.command}-{uuid.uuid4().hex[:8]}.json', result)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['ok'] else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare', 'connect', 'disconnect'):
        p = sub.add_parser(name)
        p.add_argument('--url', required=True)
        if name == 'prepare':
            p.add_argument('--user-root', required=True)
            p.add_argument('--output', required=True)
        else:
            p.add_argument('--bundle', required=True)
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    raise SystemExit(main())
