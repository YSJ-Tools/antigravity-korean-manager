from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

IDE_REPO = 'AntigravityLanguagePack/AntigravityIDELanguagePack'
DESKTOP_REPO = 'AntigravityLanguagePack/AntigravityLanguagePack'
EXTENSION = 'AntigravityLanguagePack.antigravity-ide-language-pack-ko'
HEADERS = {'User-Agent': 'antigravity-korean-manager/0.1', 'Accept': 'application/vnd.github+json'}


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


def ide_command(root, *arguments):
    launcher = root / 'bin' / 'antigravity-ide.cmd'
    if not launcher.is_file():
        raise FileNotFoundError('IDE 실행 명령을 찾을 수 없습니다.')
    env = os.environ.copy()
    env['AGY_MANAGER_IDE'] = str(launcher)
    env['AGY_MANAGER_ARGS'] = json.dumps(arguments)
    command = '& $env:AGY_MANAGER_IDE @(ConvertFrom-Json $env:AGY_MANAGER_ARGS); exit $LASTEXITCODE'
    result = subprocess.run(['powershell.exe', '-NoProfile', '-Command', command], env=env,
                            capture_output=True, text=True, errors='replace', timeout=180)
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
    result = subprocess.run(['schtasks.exe', '/Query', '/TN', r'\agy-i18n\AutoHeal'],
                            capture_output=True, text=True, errors='replace', timeout=20)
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


def snapshot(ide_root, desktop_root):
    asar = desktop_root / 'resources' / 'app.asar'
    extensions = ide_command(ide_root, '--list-extensions', '--show-versions')
    installed = next((line for line in extensions.splitlines()
                      if line.lower().startswith(EXTENSION.lower() + '@')), None)
    version, pack_version, locale = desktop_info(asar)
    return {'ide_version': ide_command(ide_root, '--version').splitlines()[0],
            'ide_pack': installed, 'desktop_version': version,
            'desktop_pack': pack_version, 'desktop_locale': locale,
            'desktop_asar_sha256': sha256(asar), 'desktop_recovery_task': desktop_task()}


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

    window = tk.Tk()
    window.title('안티그래비티 한글 패치 관리자')
    window.geometry('760x570')
    window.minsize(640, 480)
    frame = ttk.Frame(window, padding=18)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='안티그래비티 한글 패치 관리자', font=('맑은 고딕', 19, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='IDE 및 데스크톱 앱의 한글 언어팩 설치와 업데이트 후 복구 확인').pack(anchor='w', pady=(3, 18))
    ide = tk.StringVar(value=str(detect_install('ide')))
    desktop = tk.StringVar(value=str(detect_install('desktop')))
    for label, variable in [('IDE 설치 폴더', ide), ('데스크톱 앱 설치 폴더', desktop)]:
        ttk.Label(frame, text=label).pack(anchor='w')
        row = ttk.Frame(frame)
        row.pack(fill='x', pady=(3, 10))
        ttk.Entry(row, textvariable=variable).pack(side='left', fill='x', expand=True)
        def browse(value=variable):
            selected = filedialog.askdirectory(initialdir=value.get())
            if selected:
                value.set(selected)
        ttk.Button(row, text='찾기', command=browse).pack(side='left', padx=(6, 0))
    panel = ttk.Frame(frame)
    panel.pack(fill='x', pady=8)
    status = tk.Text(frame, height=12, wrap='word', font=('맑은 고딕', 10))
    status.pack(fill='both', expand=True)
    buttons = []

    def log(message):
        status.insert('end', message + '\n')
        status.see('end')

    def run(action):
        roots = Path(ide.get()), Path(desktop.get())
        for button in buttons:
            button.configure(state='disabled')
        def work():
            def report(message):
                window.after(0, log, message)
            try:
                action(*roots, report)
            except Exception as error:
                report(f'실패: {error}')
            finally:
                window.after(0, lambda: [b.configure(state='normal') for b in buttons])
        threading.Thread(target=work, daemon=True).start()

    def install_ide(i, d, report):
        if not valid_install(i, 'ide'):
            raise FileNotFoundError('유효한 IDE 설치 폴더를 지정하세요.')
        report('IDE 한국어 언어팩 다운로드 및 검증 중...')
        with tempfile.TemporaryDirectory(prefix='agy-ko-ide-') as tmp:
            package, version = get_release(IDE_REPO, Path(tmp))
            report(f'검증 완료: {version}')
            report(ide_command(i, '--install-extension', str(package), '--force'))
        set_ide_locale(Path.home() / '.antigravity-ide' / 'argv.json', 'ko')
        extensions = ide_command(i, '--list-extensions')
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
            report(f'검증 완료: {version}. 데스크톱 앱이 종료된 상태에서 한국어 설치를 진행합니다.')
            result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                     '-File', str(installers[0]), '-AppDir', str(d), '-Locale', 'ko',
                                     '-NonInteractive', '-KeepDownloads'], timeout=180)
            if result.returncode:
                raise RuntimeError(f'설치 실패 또는 앱 실행 중 (종료 코드 {result.returncode}). 앱을 종료하고 다시 시도하세요.')
        report('설치 완료. 상태 확인을 누르고 앱을 실행하세요.')

    def inspect(i, d, report):
        data = snapshot(i, d)
        labels = ['IDE 버전', 'IDE 언어팩', '데스크톱 버전', '데스크톱 언어팩 버전', '설정된 기본 언어', '데스크톱 파일 SHA-256', '자동 복구 작업']
        for label, value in zip(labels, data.values()):
            report(f'{label}: {value if value is not None else "미확인"}')

    def save_snapshot(i, d, report):
        data = snapshot(i, d)
        report(json.dumps(data, ensure_ascii=False, indent=2))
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
        report(ide_command(i, '--uninstall-extension', EXTENSION))
        set_ide_locale(Path.home() / '.antigravity-ide' / 'argv.json', 'en')
        report('IDE 한국어 팩을 제거하고 영어 표시 설정을 적용했습니다. IDE를 다시 시작하세요.')

    def remove_desktop(i, d, report):
        if not valid_install(d, 'desktop'):
            raise FileNotFoundError('유효한 데스크톱 앱 설치 폴더를 지정하세요.')
        script = Path(os.environ['LOCALAPPDATA']) / 'agy-i18n' / 'scripts' / 'uninstall.ps1'
        if not script.is_file():
            raise FileNotFoundError('설치된 데스크톱 언어팩 제거 프로그램을 찾을 수 없습니다.')
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                 '-File', str(script), '-AppDir', str(d), '-NonInteractive'], timeout=180)
        if result.returncode:
            raise RuntimeError(f'원본 복원 실패 (종료 코드 {result.returncode}). 앱을 완전히 종료하고 다시 시도하세요.')
        report('원본 파일 복원 및 언어팩 제거를 완료했습니다.')

    def confirm_remove(action):
        if messagebox.askyesno('한글팩 제거', '선택한 프로그램의 한글팩을 제거하고 영어 UI로 복원할까요?'):
            run(action)

    for title, action in [('IDE 패치 설치·갱신', install_ide), ('데스크톱 패치 설치·갱신', install_desktop),
                          ('상태 확인', inspect), ('검증 보고서 저장', save_snapshot)]:
        button = ttk.Button(panel, text=title, command=lambda a=action: run(a))
        button.pack(side='left', padx=(0, 5))
        buttons.append(button)
    button = ttk.Button(panel, text='이전 보고서 비교', command=compare_report)
    button.pack(side='left', padx=(0, 5))
    buttons.append(button)
    remove_panel = ttk.Frame(frame)
    remove_panel.pack(before=status, fill='x', pady=(0, 8))
    for title, action in [('IDE 한글팩 제거', remove_ide), ('데스크톱 한글팩 제거', remove_desktop)]:
        button = ttk.Button(remove_panel, text=title, command=lambda a=action: confirm_remove(a))
        button.pack(side='left', padx=(0, 5))
        buttons.append(button)

    log('공개 언어팩의 자동 업데이트 및 복구 기능을 사용합니다. 새 문구는 언어팩 번역 갱신이 필요할 수 있습니다.')
    window.mainloop()


if __name__ == '__main__':
    launch_gui()
