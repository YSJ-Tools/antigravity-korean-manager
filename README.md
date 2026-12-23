# 안티그래비티 한글 패치 관리자

Windows에서 Google Antigravity IDE와 데스크톱 앱용 커뮤니티 한국어 언어팩을 관리하고, 업데이트 전후 상태를 비교하는 베타 도구입니다. Google과 관련 없는 비공식 프로젝트입니다.

## 실행

Python 3.10 이상과 Tkinter가 포함된 Windows용 Python 설치가 필요합니다.

```powershell
python manager.py
```

1. 사용자별 설치 위치, PATH, Windows 프로그램 설치 정보에서 설치 폴더를 자동 탐색합니다. 다른 드라이브에 설치한 경우 직접 선택할 수 있습니다.
2. IDE 패치를 설치하면 기존 설정을 보존하면서 표시 언어를 한국어로 설정합니다. IDE를 다시 시작합니다.
3. 데스크톱 앱을 완전히 종료한 뒤 데스크톱 패치를 설치합니다. 한국어가 기본 언어로 선택됩니다.
4. 업데이트 전 검증 보고서를 저장합니다. 공식 업데이트가 완료되면 이전 보고서와 비교하고 실제 화면에서 한국어를 확인합니다.

## 업데이트 유지 방식

- IDE는 커뮤니티 확장의 자동 업데이트 기능을 사용합니다.
- 데스크톱 앱은 커뮤니티 언어팩의 업데이트 브리지와 자동 복구 예약 작업을 사용합니다.
- 두 언어팩의 GitHub 릴리스 파일을 내려받고 공개된 SHA-256 값과 일치할 때에만 설치 절차를 실행합니다.
- 관리자에서 설치 상태, 자동 복구 작업 등록 및 앱 버전 변경 여부를 비교합니다. 신규 문구의 번역 범위와 UI 성공 여부는 실제 화면 확인이 필요합니다.

## 원래 언어 복원

- 관리자에서 각 프로그램의 한글팩 제거 버튼을 사용할 수 있습니다. 데스크톱 앱은 먼저 완전히 종료합니다.
- 앱의 표시 언어 설정에서 영어로 바꿀 수도 있습니다.

## 테스트

```powershell
python -m unittest -v
```

단위 테스트는 릴리스 선택, 무결성 검증, 압축 경로 검증 및 모의 업데이트 상태 비교를 검사합니다. 실제 앱 업데이트 및 한글 화면 검증 결과는 별도로 기록합니다.

[베타 검증 결과](TEST_REPORT.md)

## 언어팩 출처

- [Antigravity IDE Language Pack](https://github.com/AntigravityLanguagePack/AntigravityIDELanguagePack)
- [Antigravity Language Pack](https://github.com/AntigravityLanguagePack/AntigravityLanguagePack)

이 관리자는 해당 프로젝트의 번역 데이터를 포함하지 않고 공개 릴리스에서 다운로드합니다.
