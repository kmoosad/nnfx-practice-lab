"""One-time administrator upgrade from the verified five-controller installation.

Only the frozen administrator archive imports this module on the host. The controller
update and viewer activation are separate commits. A viewer failure leaves the verified
controller release in place and restores the prior viewer, helpers and privileges.
"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess

from deploy import controller_deploy as host, controller_update as update, dashboard_deploy as dash
from deploy import retire_controller as retirement
from nnfx_practice import qualification as q, retirement as r

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'deploy'
CONTROLLER = Path('/usr/local/sbin/nnfx-controller-deploy')
BACKUP = Path('/usr/local/sbin/nnfx-practice-backup')
FINALISE = Path('/usr/local/sbin/nnfx-practice-finalise')
LINK = Path('/usr/local/lib/nnfx-retirement')
POLICY = Path('/etc/sudoers.d/nnfx-practice-finalise')
RULE = b'codexdev ALL=(root) NOPASSWD: NOSETENV: /usr/local/sbin/nnfx-practice-finalise ""\n'
TMPFILES = Path('/etc/tmpfiles.d/nnfx-practice-disable.conf')
TEMPLATES = tuple(dash.UNIT_FILE.parent / ('nnfx-practice-disable@.' + suffix) for suffix in ('path', 'service'))
IDS = tuple('practice-' + c for c in 'abcde')
SOURCE = 'e5b3c9a8a403e5def7f26a3a2759e99ccd694edebe05ce6ae570c8fad7b84459'
PREVIOUS = 'dashboard-deploy-be5c9a48c066a462aebe66f7'
BASE = 'a84a056cf499cf01daa5dce35a222b8554c85129c4695d87d0cecaae254341e1'
OLD_VIEW = 'c7297e019f4a306153d2c47c32da1d19161df3ce279ad477811366c16ed97876'
PINS = '35bd22af0059f310b57ac1add5dee95e9952e758e8757994b4da56e27e466bf0'
LAUNCHER = 'c16dd0b6b35342557d1aad8c0b4e141fbe982712d0a79b627fd7f3bc9079de12'
OLD_DEPLOYER = '7e4048385743bb7157e8145e5b31c80a1f75e683045b9a4da37cbe16e320003f'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def controller_request(installed, source):
    """Only controller modules may be passed to the pre-existing supervisor."""
    require(update.identity(installed) == BASE and installed.keys() <= source.keys(), 'Unexpected source baseline')
    changed = {k: (ROOT / k).read_text() for k, v in source.items()
               if k not in dash.ALLOWED and installed.get(k) != v}
    raw = json.dumps(dict(base=BASE, files=changed)).encode()
    _, bodies = update.request(raw)
    target = {**installed, **dash.hashes(bodies)}
    require(all(target[k] == v for k, v in source.items() if k not in dash.ALLOWED),
            'Controller update differs from frozen files')
    return raw, target


def compatible(config):
    # Pin the previously implicit empty write exception list before changing the unit.
    require('ReadWritePaths' not in config['security'], 'Viewer may already be upgraded')
    return dict(config, security=dict(config['security'], ReadWritePaths=[]))


def new_config(previous, target, source):
    security = dict(previous['security'], ReadWritePaths=[str(r.REQUESTS)])
    security['InaccessiblePaths'] = sorted([*security['InaccessiblePaths'], '-' + str(q.PLAN_DIRECTORY)])
    return dict(previous, trading_files=target, base_files=source, security=security,
                unit_sha256=dash.digest((FILES / dash.UNIT_FILE.name).read_bytes()))


def stage_view(source):
    destination = dash.RELEASES / ('dashboard-retirement-' + update.identity(source)[:24])
    dash.protected_parents(destination)
    destination.mkdir(mode=0o755)
    destination.chmod(0o755)
    for name, digest in source.items():
        data = (ROOT / name).read_bytes()
        require(dash.digest(data) == digest, 'Frozen dashboard changed')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        for parent in target.parents:
            if parent == destination:
                break
            parent.chmod(0o755)
        host.write_new(target, data, uid=0, gid=0, mode=0o644)
    require(dash.hashes(dash.file_map(destination)) == source, 'Dashboard staging mismatch')
    return destination.name


def check_original(previous):
    require(dash.digest(previous) == LAUNCHER and CONTROLLER.read_bytes() == previous,
            'Unexpected controller launcher')
    for path in (BACKUP, dash.HELPER, dash.CONFIG):
        dash.protected_parents(path)
        dash.protected(path)
    require(dash.digest(dash.CONFIG.read_bytes()) == PINS and dash.digest(dash.HELPER.read_bytes()) == OLD_DEPLOYER
            and BACKUP.read_bytes() == (FILES / BACKUP.name).read_bytes(), 'Host installation differs')
    require(dash.active_release() == PREVIOUS
            and update.identity(dash.hashes(dash.file_map(dash.CURRENT.resolve()))) == OLD_VIEW,
            'Unexpected dashboard release')
    for path in (LINK, POLICY, FINALISE, TMPFILES, *TEMPLATES, r.STATUS, r.REQUESTS):
        dash.protected_parents(path)
        require(not os.path.lexists(path), 'Inspect existing installation before proceeding: ' + str(path))
    config = json.loads(dash.CONFIG.read_bytes())
    dash.verify_host(compatible(config))
    host.check_window()
    registry, _, _ = host.registry_snapshot()
    require(tuple(sorted(registry)) == IDS, 'Expected the five reviewed experiments')
    # The upgraded account check needs directory enumeration, even with the notebooks hidden.
    host.command(*host.WRITER, '--', '/usr/bin/test', '-r', q.PLAN_DIRECTORY)
    host.command(*host.WRITER, '--', '/usr/bin/test', '-x', q.PLAN_DIRECTORY)
    for c in IDS:
        host.service(c)
        q.schedule_controls(c)
        require(host.timer(c)['UnitFileState'] == 'enabled', 'Expected enabled schedules')
    subprocess.run(['/usr/sbin/visudo', '-cf', '-'], input=RULE, check=True)
    host.command('/usr/bin/systemd-analyze', 'verify', *[FILES / p.name for p in TEMPLATES],
                 FILES / dash.UNIT_FILE.name)
    return config


def fresh_file(undo, path, data, mode=0o644):
    host.write_new(path, data, uid=0, gid=0, mode=mode)
    undo.callback(path.unlink, missing_ok=True)


def change(undo, path, data):
    old = path.read_bytes()
    mode = stat.S_IMODE(path.stat().st_mode)
    saved = ROOT / ('previous-' + path.name)
    host.write_new(saved, old, uid=0, gid=0, mode=0o600)
    undo.callback(dash.atomic_file, path, old, mode)
    dash.atomic_file(path, data, mode)


def prepare_view(undo, config):
    # Until the final switch the original viewer has no Disable action.
    viewer = pwd.getpwnam('nnfx-view')
    # Keep the request directory read-only for the viewer until all checks pass.
    r.REQUESTS.mkdir(mode=0o750)
    undo.callback(r.REQUESTS.rmdir)
    os.chown(r.REQUESTS, 0, viewer.pw_gid)
    r.REQUESTS.chmod(0o750)
    r.STATUS.mkdir(mode=0o750)
    undo.callback(r.STATUS.rmdir)
    os.chown(r.STATUS, 0, viewer.pw_gid)
    r.STATUS.chmod(0o750)
    fresh_file(undo, TMPFILES, (FILES / TMPFILES.name).read_bytes())
    # Register last recovery steps first so the original unit and pins are restored before restart.
    undo.callback(dash.command, 'restart', dash.UNIT)
    undo.callback(host.ctl, 'daemon-reload')
    for path in TEMPLATES:
        fresh_file(undo, path, (FILES / path.name).read_bytes())
    change(undo, dash.UNIT_FILE, (FILES / dash.UNIT_FILE.name).read_bytes())
    change(undo, dash.CONFIG, host.encoded(config))
    host.ctl('daemon-reload')
    dash.command('restart', dash.UNIT)
    dash.verify_host(config)


def activate(undo, previous, publish, config, release, schedules):
    """Called only after native supervisor verification under all deployment and notebook locks."""
    dash.verify_host(config)
    require(json.loads(dash.CONFIG.read_bytes()) == config and CONTROLLER.read_bytes() == previous,
            'Concurrent change to the installation')
    registry, _, _ = host.registry_snapshot()
    require(tuple(sorted(registry)) == IDS and not any(r.REQUESTS.iterdir()), 'Unexpected scope or marker')
    for c in IDS:
        raw = q.sealed_bytes(q.PLAN_DIRECTORY / (c + '.json'))
        status = r.public_status(q._document(raw), registry[c])
        require(status['phase'] == 'active', 'Controller changed during upgrade')
        retirement.publish(status)
        undo.callback((r.STATUS / (c + '.json')).unlink, missing_ok=True)
    LINK.symlink_to(ROOT, target_is_directory=True)
    undo.callback(LINK.unlink)
    fresh_file(undo, FINALISE, (FILES / FINALISE.name).read_bytes(), 0o755)
    # Keep the existing backup grant. Point the wrapper at the verified, frozen backup reader.
    (FILES / 'nnfx-backup').chmod(0o700)
    change(undo, BACKUP, (FILES / BACKUP.name).read_bytes().replace(b'/opt/nnfx-practice-backup/', bytes(LINK) + b'/'))
    change(undo, dash.HELPER, (FILES / 'dashboard_deploy.py').read_bytes())
    fresh_file(undo, POLICY, RULE, 0o440)
    host.command('/usr/sbin/visudo', '-c')
    undo.callback(dash.atomic_file, CONTROLLER, previous, 0o755)
    publish()
    for c in IDS:
        consumer = f'nnfx-practice-disable@{c}.service'
        require(dash.properties(consumer, ('FragmentPath', 'DropInPaths', 'ActiveState')) == dict(
            FragmentPath=str(TEMPLATES[1]), DropInPaths='', ActiveState='inactive'), 'Unexpected disable service')
        unit = f'nnfx-practice-disable@{c}.path'
        undo.callback(host.ctl, 'disable', '--now', unit)
        host.ctl('enable', '--now', unit)
        state = dash.properties(unit, ('ActiveState', 'UnitFileState', 'SubState', 'DropInPaths', 'FragmentPath'))
        require(state == dict(ActiveState='active', UnitFileState='enabled', SubState='waiting', DropInPaths='',
                              FragmentPath=str(TEMPLATES[0])),
                'Disable watcher unavailable or modified')
    require(not any(r.REQUESTS.iterdir()), 'Unexpected disable request during installation')
    undo.callback(dash.select_release, dash.active_release())
    dash.select_release(release)
    dash.command('restart', dash.UNIT)
    dash.health()
    dash.verify_host(config)
    require({c: host.timer(c) for c in IDS} == schedules, 'Schedules changed during installation')
    for c in IDS:
        host.service(c)


def upgrade(candidate, previous, publish):
    require(candidate == ROOT == host.TOOLS, 'Unexpected supervisor import location')
    source = update.hashes(ROOT)
    require(update.identity(source) == SOURCE, 'Expected the reviewed retirement release')
    with dash.locked():
        baseline = check_original(previous)
        raw, target = controller_request(baseline['trading_files'], source)
        release = stage_view(source)
        schedules = {c: host.timer(c) for c in IDS}
    # The established supervisor owns its own lock, protected recovery archive and failure policy.
    print('Updating the controller runtime through the installed supervisor.', flush=True)
    subprocess.run([CONTROLLER], input=raw, check=True, cwd='/')
    expected = dict(baseline, trading_files=target)
    config = new_config(baseline, target, source)
    undo = ExitStack()
    try:
        with dash.locked():
            require(json.loads(dash.CONFIG.read_bytes()) == expected and update.hashes(host.CODE) == target
                    and dash.active_release() == PREVIOUS,
                    'Controller upgrade incomplete or dashboard changed')
            dash.verify_host(compatible(expected))
            prepare_view(undo, config)
        # The new supervisor validates both code copies, host fixtures and history before publishing.
        host.verify_installation(lambda: activate(undo, previous, publish, config, release, schedules))
        viewer = pwd.getpwnam('nnfx-view')
        r.REQUESTS.chmod(0o700)
        os.chown(r.REQUESTS, viewer.pw_uid, viewer.pw_gid)
    except BaseException:
        with dash.locked():
            undo.close()
        raise
    undo.pop_all()
    print('Verified all five watchers, unchanged controller schedules, dashboard pages and deployment pins.')
