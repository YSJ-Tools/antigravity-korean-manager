from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

VERSION = '0.2.0-beta.2'

IDE_REPO = 'AntigravityLanguagePack/AntigravityIDELanguagePack'
DESKTOP_REPO = 'AntigravityLanguagePack/AntigravityLanguagePack'
EXTENSION = 'AntigravityLanguagePack.antigravity-ide-language-pack-ko'
HEADERS = {'User-Agent': f'antigravity-korean-manager/{VERSION}', 'Accept': 'application/vnd.github+json'}


def valid_install(root, kind):
    expected = (('bin/antigravity-ide.cmd',) if kind == 'ide'
                else ('Antigravity.exe', 'resources/app.asar'))
    return all((root / file).is_file() for file in expected)


def detect_install(kind):
    name = 'Antigravity IDE' if kind == 'ide' else 'antigravity'
    default = Path(os.environ['LOCALAPPDATA']) / 'Programs' / name
    candidates = [default]
    if kind == 'ide':
        launcher = shutil.which('antigravity-ide.cmd')
        if launcher:
            candidates.append(Path(launcher).parent.parent)
    for variable in ('ProgramFiles', 'ProgramFiles(x86)'):
        if os.environ.get(variable):
            candidates.append(Path(os.environ[variable]) / name)
    if os.name == 'nt':
        import winreg
        registry_roots = [(winreg.HKEY_CURRENT_USER, 0), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                          (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)]
        for hive, flags in registry_roots:
            try:
                key = winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
                                     0, winreg.KEY_READ | flags)
            except OSError:
                continue
            with key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, index)) as app:
                            display = winreg.QueryValueEx(app, 'DisplayName')[0]
                            if display.casefold() not in {name.casefold(), f'google {name}'.casefold()}:
                                continue
                            location = winreg.QueryValueEx(app, 'InstallLocation')[0]
                            if location:
                                candidates.append(Path(os.path.expandvars(location.strip('"'))))
                    except OSError:
                        continue
    return next((candidate for candidate in candidates if valid_install(candidate, kind)), default)


def select_asset(release, repo):
    pattern = (r'antigravity-ide-language-pack-ko-[\w.\-]+\.vsix' if repo == IDE_REPO
               else r'agy-i18n-[\w.\-]+-windows\.zip')
    matches = [a for a in release['assets'] if re.fullmatch(pattern, a['name'])]
    if len(matches) != 1:
        raise ValueError('일치하는 언어팩 파일을 하나로 특정할 수 없습니다.')
    asset = matches[0]
    if not re.fullmatch(r'sha256:[0-9a-fA-F]{64}', asset.get('digest') or ''):
        raise ValueError('릴리스에 유효한 SHA-256 정보가 없습니다.')
    prefix = f'https://github.com/{repo}/releases/download/'
    if not asset['browser_download_url'].startswith(prefix):
        raise ValueError('언어팩 다운로드 주소가 예상 저장소와 다릅니다.')
    return asset


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for data in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(data)
    return digest.hexdigest()


ORIGINAL_BRIDGE = '40e91e2fa0ce03972930a4102f476c143dea9b71a48b8513176e3c9d0674ffe1'
UPDATE_BRIDGE = Path(__file__).with_name('update_bridge.ps1')


def has_update_fix(pack_dir):
    bridge = pack_dir / 'scripts' / 'repatch-after-update.ps1'
    return bridge.is_file() and sha256(bridge) == sha256(UPDATE_BRIDGE)


def install_update_fix(pack_dir):
    """Install only over the exact supported upstream script."""
    bridge = pack_dir / 'scripts' / 'repatch-after-update.ps1'
    if has_update_fix(pack_dir):
        return True
    if not bridge.is_file() or sha256(bridge) != ORIGINAL_BRIDGE:
        return False
    with tempfile.NamedTemporaryFile(dir=bridge.parent, delete=False) as output:
        staged = Path(output.name)
    try:
        shutil.copyfile(UPDATE_BRIDGE, staged)
        if sha256(staged) != sha256(UPDATE_BRIDGE) or sha256(bridge) != ORIGINAL_BRIDGE:
            return False
        os.replace(staged, bridge)
    finally:
        staged.unlink(missing_ok=True)
    return has_update_fix(pack_dir)


def verify_asset(path, asset):
    if sha256(path) != asset['digest'][7:].lower():
        raise ValueError('SHA-256 검증 실패. 설치를 중단합니다.')


def get_release(repo, folder):
    url = f'https://api.github.com/repos/{repo}/releases/latest'
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as response:
        release = json.load(response)
    asset = select_asset(release, repo)
    path = folder / asset['name']
    with urllib.request.urlopen(urllib.request.Request(asset['browser_download_url'], headers=HEADERS), timeout=60) as response:
        with path.open('wb') as destination:
            while data := response.read(1024 * 1024):
                destination.write(data)
    verify_asset(path, asset)
    return path, release['tag_name']


def unpack_zip(path, destination):
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            name = member.filename.replace('\\', '/')
            target = (destination / name).resolve()
            if not target.is_relative_to(destination.resolve()) or ':' in name:
                raise ValueError('압축 파일에서 잘못된 경로를 발견했습니다.')
        archive.extractall(destination)


def run_hidden(arguments, *, env=None, timeout=180):
    # A windowed PyInstaller build has no console or usable standard streams.
    system = Path(os.environ['SystemRoot']) / 'System32'
    if arguments[0] == 'powershell.exe':
        program = system / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    else:
        program = system / arguments[0]
    return subprocess.run([str(program), *arguments[1:]], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW, text=True,
                          errors='replace', timeout=timeout)


def ide_command(root, *arguments):
    launcher = root / 'bin' / 'antigravity-ide.cmd'
    if not launcher.is_file():
        raise FileNotFoundError('IDE 실행 명령을 찾을 수 없습니다.')
    env = os.environ.copy()
    env['AGY_MANAGER_IDE'] = str(launcher)
    env['AGY_MANAGER_ARGS'] = json.dumps(arguments)
    command = ('$params = @(ConvertFrom-Json $env:AGY_MANAGER_ARGS)\n'
               '& $env:AGY_MANAGER_IDE @params\n'
               'exit $LASTEXITCODE')
    result = run_hidden(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command], env=env)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or 'IDE 명령 실행 실패')
    return result.stdout.strip()


def set_ide_locale(path, locale):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps({'locale': locale}, indent=2) + '\n', encoding='utf-8')
        return
    original = path.read_text(encoding='utf-8-sig')
    token_pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|[{}\[\]:,]|[^\s{}\[\]:,"]+'
    tokens = [m for m in re.finditer(token_pattern, original) if not m[0].startswith(('//', '/*'))]
    if not tokens or tokens[0][0] != '{' or tokens[-1][0] != '}':
        raise ValueError('IDE 표시 언어 설정 파일의 형식이 잘못되었습니다.')
    depth = 0
    edited = None
    for index, match in enumerate(tokens):
        token = match[0]
        if token in ('{', '['):
            depth += 1
        elif token in ('}', ']'):
            depth -= 1
        elif depth == 1 and token == '"locale"' and index + 2 < len(tokens) and tokens[index + 1][0] == ':':
            value = tokens[index + 2]
            if not value[0].startswith('"'):
                raise ValueError('표시 언어 설정이 문자열이 아닙니다.')
            edited = original[:value.start()] + json.dumps(locale) + original[value.end():]
            break
    if edited is None:
        position = tokens[0].end()
        comma = ',' if tokens[1][0] != '}' else ''
        edited = original[:position] + f'\n    "locale": {json.dumps(locale)}{comma}' + original[position:]
    if edited != original:
        backup = path.with_name(path.name + '.agy-ko.bak')
        if not backup.exists():
            shutil.copy2(path, backup)
        temporary = path.with_name(path.name + '.agy-ko.tmp')
        temporary.write_text(edited, encoding='utf-8')
        os.replace(temporary, path)


def desktop_task():
    result = run_hidden(['schtasks.exe', '/Query', '/TN', r'\agy-i18n\AutoHeal'], timeout=20)
    return result.returncode == 0


def desktop_info(asar):
    with asar.open('rb') as source:
        size_marker, header_size = struct.unpack('<II', source.read(8))
        if size_marker != 4 or not 8 <= header_size <= 32 * 1024 * 1024:
            raise ValueError('ASAR 헤더 형식이 예상과 다릅니다.')
        header = source.read(header_size)
        json_size = struct.unpack('<I', header[4:8])[0]
        if json_size > len(header) - 8:
            raise ValueError('ASAR 헤더 길이가 잘못되었습니다.')
        files = json.loads(header[8:8 + json_size])['files']
        def read_entry(entry):
            source.seek(8 + header_size + int(entry['offset']))
            return json.loads(source.read(entry['size']))
        version = read_entry(files['package.json'])['version']
        patch = files.get('agy-i18n', {}).get('files', {})
        marker = read_entry(patch['marker.json']) if 'marker.json' in patch else {}
        install = read_entry(patch['install.json']) if 'install.json' in patch else {}
        return version, marker.get('payloadVersion'), install.get('defaultLocale')


def installed_ide_pack(root):
    extensions = ide_command(root, '--list-extensions', '--show-versions').splitlines()
    return next((line for line in extensions if line.lower().startswith(EXTENSION.lower() + '@')), None)


def snapshot(ide_root, desktop_root):
    data = dict.fromkeys(['ide_version', 'ide_pack', 'desktop_version', 'desktop_pack',
                          'desktop_locale', 'desktop_asar_sha256', 'desktop_recovery_task'])
    if valid_install(ide_root, 'ide'):
        data['ide_pack'] = installed_ide_pack(ide_root)
        data['ide_version'] = ide_command(ide_root, '--version').splitlines()[0]
    if valid_install(desktop_root, 'desktop'):
        asar = desktop_root / 'resources' / 'app.asar'
        data['desktop_version'], data['desktop_pack'], data['desktop_locale'] = desktop_info(asar)
        data['desktop_asar_sha256'] = sha256(asar)
        data['desktop_recovery_task'] = desktop_task()
    if not (data['ide_version'] or data['desktop_version']):
        raise FileNotFoundError('설치된 프로그램을 찾지 못했습니다. 찾기 버튼으로 설치 폴더를 선택하세요.')
    return data


def compare_snapshots(before, after):
    return {
        'IDE 버전 변경': before['ide_version'] != after['ide_version'],
        'IDE 언어팩 확인': bool(after['ide_pack']),
        '데스크톱 버전 변경': before['desktop_version'] != after['desktop_version'],
        '데스크톱 파일 변경': before['desktop_asar_sha256'] != after['desktop_asar_sha256'],
        '데스크톱 한국어 패치 확인': bool(after['desktop_pack']) and after['desktop_locale'] == 'ko',
        '자동 복구 작업 등록 확인': bool(after['desktop_recovery_task']),
    }


def launch_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    window.title('안티그래비티 한글 패치 관리자')
    window.option_add('*Font', '{맑은 고딕} 10')
    style = ttk.Style()
    style.configure('.', font=('맑은 고딕', 10))
    style.configure('TButton', padding=(7, 4))
    frame = ttk.Frame(window, padding=18)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='안티그래비티 한글 패치 관리자', font=('맑은 고딕', 19, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='사용할 앱을 완전히 종료한 뒤 아래에서 해당 앱의 한글팩 설치 버튼을 누르세요.').pack(anchor='w', pady=(3, 18))
    ide = tk.StringVar(value=str(detect_install('ide')))
    desktop = tk.StringVar(value=str(detect_install('desktop')))
    buttons = []
    targets = []
    for label, variable, kind in [('IDE 설치 폴더', ide, 'ide'), ('데스크톱 앱 설치 폴더', desktop, 'desktop')]:
        row = ttk.Frame(frame)
        row.pack(fill='x', pady=(0, 4))
        ttk.Label(row, text=label, font=('맑은 고딕', 11, 'bold')).pack(side='left')
        indicator = ttk.Label(row)
        indicator.pack(side='left', padx=12)
        row = ttk.Frame(frame)
        row.pack(fill='x', pady=(0, 14))
        entry = ttk.Entry(row, textvariable=variable, width=50)
        entry.pack(side='left', fill='x', expand=True, ipady=3)
        buttons.append(entry)

        def browse(value=variable):
            initial = value.get()
            selected = filedialog.askdirectory(initialdir=initial if Path(initial).is_dir() else None)
            if selected:
                value.set(selected)

        browse_button = ttk.Button(row, text='찾기', width=5, command=browse)
        browse_button.pack(side='left', padx=(6, 0))
        buttons.append(browse_button)
        install = ttk.Button(row, text='한글팩 설치 · 갱신')
        install.pack(side='left', padx=(6, 0))
        buttons.append(install)
        targets.append((variable, kind, indicator, install))

    def refresh(*_):
        for variable, kind, indicator, install in targets:
            root = Path(variable.get())
            found = root.is_absolute() and valid_install(root, kind)
            indicator.configure(text='설치 경로 확인됨' if found else '설치 폴더를 선택하세요',
                                foreground='#08684b' if found else '#95540c')
            install.configure(state='normal' if found and not busy else 'disabled')

    busy = False
    for variable in (desktop, ide):
        variable.trace_add('write', refresh)
    refresh()
    panel = ttk.Frame(frame)
    panel.pack(fill='x', pady=(0, 8))
    progress = ttk.Progressbar(frame, mode='indeterminate')
    progress.pack(fill='x', pady=(2, 10))
    status = tk.Text(frame, height=9, width=78, wrap='word', font=('맑은 고딕', 10),
                     state='disabled', padx=10, pady=8, relief='flat')
    status.pack(fill='both', expand=True)

    def log(message):
        status.configure(state='normal')
        status.insert('end', message + '\n')
        status.see('end')
        status.configure(state='disabled')

    def finish():
        nonlocal busy
        busy = False
        progress.stop()
        for button in buttons:
            button.configure(state='normal')
        refresh()

    def close():
        if busy:
            messagebox.showinfo('작업 진행 중', '현재 작업이 끝난 뒤 창을 닫아 주세요.')
        else:
            window.destroy()

    window.protocol('WM_DELETE_WINDOW', close)

    def run(action):
        nonlocal busy
        if busy:
            return
        busy = True
        progress.start()
        roots = Path(ide.get()), Path(desktop.get())
        for button in buttons:
            button.configure(state='disabled')
        def work():
            def report(message):
                window.after(0, log, message)
            try:
                action(*roots, report)
            except urllib.error.URLError as error:
                report(f'언어팩을 받지 못했습니다. 인터넷 연결과 GitHub 접속을 확인하세요. ({error.reason})')
            except subprocess.TimeoutExpired:
                report('작업 시간이 초과됐습니다. 상태 확인 후 다시 시도하세요.')
            except Exception as error:
                report(f'실패: {error}')
            finally:
                window.after(0, finish)
        threading.Thread(target=work, daemon=True).start()

    def install_ide(i, d, report):
        if not valid_install(i, 'ide'):
            raise FileNotFoundError('유효한 IDE 설치 폴더를 지정하세요.')
        report('IDE 한국어 언어팩 다운로드 및 검증 중...')
        with tempfile.TemporaryDirectory(prefix='agy-ko-ide-') as tmp:
            package, version = get_release(IDE_REPO, Path(tmp))
            report(f'검증 완료: {version}')
            ide_command(i, '--install-extension', str(package), '--force')
        extensions = ide_command(i, '--list-extensions')
        if EXTENSION.lower() not in extensions.lower().splitlines():
            raise RuntimeError('IDE에서 한국어 확장 설치를 확인하지 못했습니다. 확장 목록을 확인하세요.')
        set_ide_locale(Path.home() / '.antigravity-ide' / 'argv.json', 'ko')
        if 'ms-ceintl.vscode-language-pack-ko' in extensions.lower():
            report('Microsoft 한국어 언어팩도 설치되어 있습니다. 확장 보기에서 기존 Microsoft 한국어 팩을 제거해 주세요.')
        report('한국어 표시 설정 완료. IDE를 다시 시작하고 에이전트 패널 번역 작업이 완료되면 한 번 더 다시 시작하세요.')

    def install_desktop(i, d, report):
        if not valid_install(d, 'desktop'):
            raise FileNotFoundError('유효한 데스크톱 앱 설치 폴더를 지정하세요.')
        report('데스크톱 한국어 언어팩 다운로드 및 검증 중...')
        with tempfile.TemporaryDirectory(prefix='agy-ko-desktop-') as tmp:
            folder = Path(tmp)
            package, version = get_release(DESKTOP_REPO, folder)
            unpack_zip(package, folder / 'install')
            installers = list((folder / 'install').rglob('scripts/install.ps1'))
            if len(installers) != 1:
                raise ValueError('설치 프로그램을 하나로 특정할 수 없습니다.')
            if not install_update_fix(installers[0].parent.parent):
                report('새 언어팩의 복구 방식이 다릅니다. 원본 자동 복구 기능을 사용합니다.')
            report(f'검증 완료: {version}. 데스크톱 앱이 종료된 상태에서 한국어 설치를 진행합니다.')
            result = run_hidden(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                     '-File', str(installers[0]), '-AppDir', str(d), '-Locale', 'ko',
                                     '-NonInteractive', '-KeepDownloads'], timeout=180)
            if result.returncode:
                raise RuntimeError(f'설치 실패 또는 앱 실행 중 (종료 코드 {result.returncode}). 앱을 종료하고 다시 시도하세요.')
        _, pack, locale = desktop_info(d / 'resources' / 'app.asar')
        if not pack or locale != 'ko':
            raise RuntimeError('데스크톱 앱에서 한국어 패치 적용을 확인하지 못했습니다.')
        report(f'데스크톱 한글팩 {pack} 설치 완료. 앱을 다시 실행하세요.')
        report_update_fix(report)
        if desktop_task():
            report('자동 복구 작업이 등록되어 있습니다.')
        else:
            report('자동 복구 작업을 확인할 수 없습니다. 앱 업데이트 후 상태 확인을 눌러 주세요.')

    def report_update_fix(report):
        folder = Path(os.environ['LOCALAPPDATA']) / 'agy-i18n'
        if has_update_fix(folder):
            report('업데이트 파일 교체 대기 기능 적용됨 · 앱을 닫은 상태로 최대 15분간 확인합니다.')
        else:
            report('업데이트 파일 교체 대기 기능 미적용 · 1.4.6 언어팩은 설치 · 갱신을 눌러 적용하세요.')

    def inspect(i, d, report):
        data = snapshot(i, d)
        if data['ide_version']:
            report(f"IDE {data['ide_version']}  ·  한글팩 {data['ide_pack'].split('@')[-1] if data['ide_pack'] else '미설치'}")
        if data['desktop_version']:
            report(f"데스크톱 {data['desktop_version']}  ·  한글팩 {data['desktop_pack'] or '미설치'}")
            if data['desktop_pack']:
                report_update_fix(report)
                report(f"기본 언어 {data['desktop_locale']}  ·  자동 복구 작업 {'등록됨' if data['desktop_recovery_task'] else '미확인'}")

    def save_snapshot(i, d, report):
        data = snapshot(i, d)
        window.after(0, lambda: save_report(data))

    def save_report(data):
        path = filedialog.asksaveasfilename(defaultextension='.json', filetypes=[('JSON 보고서', '*.json')])
        if path:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
            log('업데이트 검증용 상태 보고서를 저장했습니다.')

    def compare_report():
        path = filedialog.askopenfilename(filetypes=[('JSON 보고서', '*.json')])
        if not path:
            return
        def compare(i, d, report):
            before = json.loads(Path(path).read_text(encoding='utf-8'))
            after = snapshot(i, d)
            for label, value in compare_snapshots(before, after).items():
                report(f'{label}: {"예" if value else "아니요"}')
            report('업데이트 후 실제 메뉴가 한글로 표시되는지 화면에서 확인하세요.')
        run(compare)

    def remove_ide(i, d, report):
        ide_command(i, '--uninstall-extension', EXTENSION)
        set_ide_locale(Path.home() / '.antigravity-ide' / 'argv.json', 'en')
        report('IDE 한국어 팩을 제거하고 영어 표시 설정을 적용했습니다. IDE를 다시 시작하세요.')

    def remove_desktop(i, d, report):
        if not valid_install(d, 'desktop'):
            raise FileNotFoundError('유효한 데스크톱 앱 설치 폴더를 지정하세요.')
        script = Path(os.environ['LOCALAPPDATA']) / 'agy-i18n' / 'scripts' / 'uninstall.ps1'
        if not script.is_file():
            raise FileNotFoundError('설치된 데스크톱 언어팩 제거 프로그램을 찾을 수 없습니다.')
        result = run_hidden(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                 '-File', str(script), '-AppDir', str(d), '-NonInteractive'], timeout=180)
        if result.returncode:
            raise RuntimeError(f'원본 복원 실패 (종료 코드 {result.returncode}). 앱을 완전히 종료하고 다시 시도하세요.')
        report('원본 파일 복원 및 언어팩 제거를 완료했습니다.')

    def confirm_remove(action):
        if messagebox.askyesno('한글팩 제거', '선택한 프로그램의 한글팩을 제거하고 영어 UI로 복원할까요?'):
            run(action)

    for _, kind, _, button in targets:
        installer = install_ide if kind == 'ide' else install_desktop
        button.configure(command=lambda action=installer: run(action))
    for title, action in [('상태 확인', inspect), ('검증 보고서 저장', save_snapshot)]:
        button = ttk.Button(panel, text=title, command=lambda a=action: run(a))
        button.pack(side='left', padx=(0, 5))
        buttons.append(button)
    button = ttk.Button(panel, text='이전 보고서 비교', command=compare_report)
    button.pack(side='left')
    buttons.append(button)
    bottom = ttk.Frame(frame)
    bottom.pack(fill='x', pady=(12, 0))
    ttk.Label(bottom, text=f'YSJ-Tools  ·  {VERSION}', foreground='#546476').pack(side='left')
    for title, action in [('데스크톱 한글팩 제거', remove_desktop), ('IDE 한글팩 제거', remove_ide)]:
        button = ttk.Button(bottom, text=title, command=lambda a=action: confirm_remove(a))
        button.pack(side='right', padx=(6, 0))
        buttons.append(button)

    log('GitHub에서 커뮤니티 언어팩을 내려받아 SHA-256을 확인한 뒤 설치합니다.')
    log('데스크톱 한글팩은 앱 파일을 패치하고 Windows에 자동 복구 작업을 등록합니다.')
    window.update_idletasks()
    window.minsize(window.winfo_reqwidth(), window.winfo_reqheight() - status.winfo_reqheight() // 2)
    window.mainloop()


if __name__ == '__main__':
    launch_gui()
