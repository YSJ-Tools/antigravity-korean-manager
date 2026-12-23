"""Windows에서 복사본으로만 업데이트 순서를 재현합니다. Node.js가 필요합니다."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import manager

ZIP_DIGEST = 'bea30b21ea8bc5b34713e417f24403053b4fc2fdae2559817441f3148e3616d6'
CASES = ['original', 'early', 'late', 'busy', 'locked', 'partial', 'duplicate',
         'replaced', 'cancelled', 'uninstalled', 'unknown', 'no-relaunch']

# Keep the real status/apply CLI. Replace only the app process and launch boundary.
SIMULATOR = r"""
function Get-AppProcesses($AppDir) {
    if (Test-Path -LiteralPath (Join-Path $AppDir 'busy')) { return 1 }
}
function Get-AntigravityExe($AppDir) { return 'test-launch' }
function Get-JsRuntime($AppDir) {
    return @{Path=(Get-Command node.exe).Source; RunAsNode=$false}
}
function Start-AntigravityDetached($AppDir) {
    $file = Join-Path $AppDir 'resources\app.asar'
    $state = Test-AsarPatched $file
    Add-Content -LiteralPath (Join-Path $AppDir 'launches') -Value "patched=$state" -Encoding ASCII
}
"""


def run_case(case, root, source, original, patched):
    case_dir = root / (case + ' 검증')
    app = case_dir / 'app'
    archive = app / 'resources' / 'app.asar'
    archive.parent.mkdir(parents=True)
    pack = case_dir / 'pack'
    shutil.copytree(source, pack)
    scripts = pack / 'scripts'
    if case != 'original':
        assert manager.install_update_fix(pack)
    with (scripts / 'common.ps1').open('a', encoding='utf8') as helper:
        helper.write(SIMULATOR)
    settings = pack / 'settings.json'
    settings.write_text(json.dumps(dict(appDir=str(app), locale='ko', autoUpdate=False)), encoding='utf8')
    initial = manager.sha256(patched)
    log = pack / 'logs' / 'update.log'
    launches = app / 'launches'
    busy = app / 'busy'
    shutil.copyfile(patched, archive)
    if case in ('early', 'busy', 'locked', 'duplicate', 'replaced', 'no-relaunch'):
        shutil.copyfile(original, archive)
    if case == 'partial':
        archive.write_bytes(b'incomplete')
    if case == 'busy':
        busy.touch()

    cmd = ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
           '-File', str(scripts / 'repatch-after-update.ps1'), '-AppDir', str(app), '-DataDir', str(pack),
           '-OldHash', 'unknown' if case == 'unknown' else initial, '-TimeoutMinutes', '1',
           '-Relaunch', '0' if case == 'no-relaunch' else '1']
    env = os.environ.copy()
    # Use Windows PowerShell's own built-in modules, even from a PowerShell 7 host.
    env['PSMODULEPATH'] = str(Path(os.environ['SystemRoot']) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'Modules')
    with ExitStack() as stack:
        if case == 'locked':
            # The bridge must obtain an exclusive read before touching the archive.
            held = stack.enter_context(archive.open('rb'))
        procs = [stack.enter_context(subprocess.Popen(cmd, env=env))
                 for _ in range(2 if case == 'duplicate' else 1)]
        if case in ('original', 'late', 'unknown', 'partial', 'busy', 'locked'):
            time.sleep(16)
            if case != 'original':
                assert not launches.exists(), 'premature launch'
            if case == 'busy':
                assert manager.sha256(archive) == manager.sha256(original)
                busy.unlink()
            elif case == 'locked':
                held.close()
            else:
                if case == 'partial':
                    assert archive.read_bytes() == b'incomplete'
                shutil.copyfile(original, archive)
        elif case == 'replaced':
            deadline = time.monotonic() + 45
            while not log.exists() or 'verified version=' not in log.read_text(encoding='utf-8-sig'):
                if time.monotonic() >= deadline:
                    raise TimeoutError('first verification missing')
                time.sleep(0.1)
            time.sleep(1)
            shutil.copyfile(original, archive)
        elif case == 'uninstalled':
            time.sleep(4)
            settings.unlink()

        for process in procs:
            assert process.wait(timeout=85) == 0

    state = manager.desktop_info(archive)
    events = launches.read_text(encoding='ascii').splitlines() if launches.exists() else []
    print(case, state, events, flush=True)
    trace = log.read_text(encoding='utf-8-sig')
    if case == 'original':
        assert 'unchanged' in trace and not state[1], 'baseline did not reproduce'
    elif case in ('cancelled', 'uninstalled'):
        assert manager.sha256(archive) == initial and not events
        if case == 'cancelled':
            assert 'timeout' in trace
    else:
        assert state[1:] == ('1.4.6', 'ko') and 'verified version=' in trace, trace
        assert events == ([] if case == 'no-relaunch' else ['patched=True']), events
        if case == 'replaced':
            assert trace.count('verified version=') == 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zipfile', type=Path, help='언어팩 1.4.6 Windows ZIP')
    parser.add_argument('original', type=Path, help='패치 전 app.asar')
    parser.add_argument('patched', type=Path, help='같은 버전의 패치된 app.asar')
    parser.add_argument('--cases', nargs='+', choices=CASES, default=CASES)
    args = parser.parse_args()
    if manager.sha256(args.zipfile) != ZIP_DIGEST:
        raise ValueError('언어팩 ZIP 해시 불일치')
    before = manager.desktop_info(args.original)
    after = manager.desktop_info(args.patched)
    if before[1] or after != (before[0], '1.4.6', 'ko'):
        raise ValueError('같은 버전의 원본과 한국어 패치본을 지정하세요.')
    with tempfile.TemporaryDirectory(prefix='ysj-bridge-') as workspace:
        root = Path(workspace)
        manager.unpack_zip(args.zipfile, root / 'source')
        source = next((root / 'source').glob('*/scripts/install.ps1')).parent.parent
        if 'original' in args.cases:
            run_case('original', root, source, args.original, args.patched)
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {case: pool.submit(run_case, case, root, source, args.original, args.patched)
                    for case in args.cases if case != 'original'}
            failures = []
            for case, job in jobs.items():
                try:
                    job.result()
                except Exception as error:
                    print(case, 'FAIL', str(error), flush=True)
                    failures.append(case)
            if failures:
                raise SystemExit('실패한 조건: ' + ', '.join(failures))
    print('PASS', len(args.cases))


if __name__ == '__main__':
    main()
