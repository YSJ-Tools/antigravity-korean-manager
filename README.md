# 안티그래비티 한글 패치 관리자

Windows에서 Google Antigravity IDE와 데스크톱 앱용 커뮤니티 한국어 언어팩을 관리하고, 업데이트 전후 상태를 비교하는 베타 도구입니다. Google과 관련 없는 비공식 프로젝트입니다.

## Windows 64비트용 다운로드

**[한글 패치 관리자 EXE 다운로드](https://github.com/YSJ-Tools/antigravity-korean-manager/releases/download/v0.2.0-beta.2/Antigravity-Korean-Manager.exe)** · [베타 배포 정보](https://github.com/YSJ-Tools/antigravity-korean-manager/releases/tag/v0.2.0-beta.2)

Windows 10·11 x64용 단일 실행 파일입니다. Python 설치와 압축 해제 없이 실행할 수 있습니다. 설치할 때 인터넷 연결이 필요합니다.

1. 안티그래비티를 트레이 아이콘까지 완전히 종료하고 `Antigravity-Korean-Manager.exe`를 실행합니다.
2. IDE 또는 데스크톱 앱의 설치 경로를 확인합니다. 다른 위치에 설치했다면 **찾기**로 실행 파일이 있는 폴더를 선택합니다.
3. 원하는 앱 오른쪽의 **한글팩 설치 · 갱신**을 누릅니다. 두 앱을 모두 사용한다면 한 번에 하나씩 설치합니다.
4. 설치가 끝나면 앱을 다시 엽니다. IDE가 에이전트 패널 번역을 적용한 뒤 추가 재시작을 요청할 수 있습니다.

**상태 확인**으로 설치한 버전을 확인할 수 있습니다. 업데이트 전 **검증 보고서 저장**을 누르고, 업데이트 후 **이전 보고서 비교**로 달라진 항목을 확인합니다.

베타 EXE는 코드 서명이 없어 Windows가 게시자를 확인할 수 없다는 메시지를 표시할 수 있습니다. 파일을 확인하려면 실행 파일이 있는 폴더에서 PowerShell을 열고 아래 명령의 결과를 배포 정보와 비교하세요.

```powershell
Get-FileHash .\Antigravity-Korean-Manager.exe -Algorithm SHA256
```

## 기존 데스크톱 사용자

베타 2를 실행한 뒤 데스크톱 앱 줄에서 **한글팩 설치 · 갱신**을 한 번 누르세요. **상태 확인**에서 ‘업데이트 파일 교체 대기 기능 적용됨’을 확인합니다.

언어팩 1.4.6에서 앱 업데이트가 늦어지면 이전 파일을 보고 복구가 종료되는 문제를 수정했습니다. 관리자에서 검증된 원본 복구 스크립트와 일치하는 경우에만 새 스크립트를 설치합니다. 언어팩 자체가 업데이트되면 해당 기능이 교체될 수 있으므로 상태 확인 결과를 참고하세요.

앱 업데이트를 시작한 뒤에는 재시작을 기다려 주세요. 앱이 먼저 열렸거나 트레이에 떠 있으면 완전히 종료해야 복구가 진행됩니다. 파일 교체가 취소되거나 15분 동안 복구 검증에 실패하면 자동 재실행을 중단합니다. 이때는 수동으로 앱을 열 수 있습니다.

## 업데이트 유지 방식

- IDE는 커뮤니티 확장의 자동 업데이트 기능을 사용합니다.
- 데스크톱 언어팩은 앱의 `app.asar` 파일을 수정하고 Windows에 자동 복구 예약 작업을 등록합니다. 앱 업데이트 후 영어로 돌아오면 앱을 트레이까지 종료하고 자동 복구를 기다린 뒤 다시 실행합니다.
- 두 언어팩의 GitHub 릴리스 파일을 내려받고 공개된 SHA-256 값과 일치할 때에만 설치 절차를 실행합니다.
- 관리자에서 설치 상태, 자동 복구 작업 등록 및 앱 버전 변경 여부를 비교합니다. 신규 문구의 번역 범위와 UI 성공 여부는 실제 화면 확인이 필요합니다.

## 원래 언어 복원

- 관리자에서 각 프로그램의 한글팩 제거 버튼을 사용할 수 있습니다. 데스크톱 앱은 먼저 완전히 종료합니다.
- 앱의 표시 언어 설정에서 영어로 바꿀 수도 있습니다.

## 소스 실행 및 EXE 빌드

개발 환경은 Windows x64, Python 3.11과 Tkinter, PyInstaller 6.22.3입니다.

```powershell
python -m unittest -v
python manager.py
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --onefile --windowed --noupx --add-data "update_bridge.ps1:." --name Antigravity-Korean-Manager manager.py
```

실행 파일은 `dist` 폴더에 생성됩니다.

단위 테스트는 릴리스 선택, 무결성 검증, 압축 경로 검증 및 모의 업데이트 상태 비교를 검사합니다. 실제 앱 업데이트 및 한글 화면 검증 결과는 별도로 기록합니다.

[베타 검증 결과](TEST_REPORT.md)

## 언어팩 출처

- [Antigravity IDE Language Pack](https://github.com/AntigravityLanguagePack/AntigravityIDELanguagePack)
- [Antigravity Language Pack](https://github.com/AntigravityLanguagePack/AntigravityLanguagePack)

이 관리자는 해당 프로젝트의 번역 데이터를 포함하지 않고 공개 릴리스에서 다운로드합니다.
