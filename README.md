# SOLIDWORKS · SmartCAD 표준 환경

솔리드웍스와 스마트캐드(SmartCAD)의 **표준 환경을 한곳에서 관리**하는 저장소입니다.
설정을 백업·복원하는 GUI/CLI 도구(`swconfig`)와 수동 설정 절차, 도면 템플릿·폰트·라이브러리 자산을 함께 담고 있어
새 PC도 몇 번의 클릭으로 팀 표준에 맞출 수 있습니다.

- SOLIDWORKS 팀 표준: [`backups/standard/`](backups/standard)
- SmartCAD 팀 표준: [`SmartCAD/backups/standard/`](SmartCAD/backups/standard)
- 두 표준 모두 git 으로 공유하며, 나머지 백업은 각 PC 에만 남습니다.
- GUI 문구와 소스는 영어, 문서는 한국어로 작성합니다.

## 목차

1. [개요](#1-개요)
2. [저장소 구성](#2-저장소-구성)
3. [새 PC 셋업](#3-새-pc-셋업)
4. [SW Config 화면](#4-sw-config-화면)
5. [자동 설정 상세](#5-자동-설정-상세)
6. [SOLIDWORKS 수동 설정](#6-solidworks-수동-설정)
7. [SmartCAD 설정](#7-smartcad-설정)
8. [템플릿·폰트·라이브러리](#8-템플릿폰트라이브러리)
9. [CLI 레퍼런스](#9-cli-레퍼런스)
10. [개발·문제 해결](#10-개발문제-해결)

---

## 1. 개요

| 목적 | 방법 |
| --- | --- |
| 표준 환경 통일 | 팀 표준 백업(레지스트리 설정 전체)을 복원 — 옵션·파일 위치·툴바·템플릿이 한 번에 적용됩니다 |
| 새 PC 셋업 | 저장소 클론 → `swconfig.bat` → **Quick Setup** 클릭 한 번으로 일괄 적용 (3장) |
| 설정 버전 관리 | 모든 설정을 JSON 으로 백업해 git 으로 이력 관리, 필요하면 즉시 되돌림 |
| 자산 공유 | 템플릿·폰트·설계 라이브러리·재질·로고를 저장소에서 직접 사용 |

`swconfig` 는 SOLIDWORKS 의 사용자 설정(`HKEY_CURRENT_USER\Software\SolidWorks`)을 통째로 다룹니다.
옵션 값이 하나도 빠지지 않으며, 다른 PC 로 옮길 때 설치 경로·사용자 폴더·SOLIDWORKS 버전 차이를 자동으로 조정합니다.

---

## 2. 저장소 구성

| 경로 | 내용 |
| --- | --- |
| `Solidworks/` | `swconfig` 소스 (GUI + CLI, Python 3.12+) |
| `backups/standard/` | **SOLIDWORKS 팀 표준** (git 관리) |
| `SmartCAD/backups/standard/` | **SmartCAD 팀 표준** (git 관리) |
| `templates/` | 도면·파트·어셈블리 템플릿, BOM/수정표/특성표, 시트 형식 |
| `LIB/` | 설계 라이브러리(공용 부품) |
| `Fonts_TrueType/` | SOLIDWORKS·SmartCAD 용 폰트 (사용자 폰트로 설치) |
| `Fonts_AutoCAD/` | AutoCAD 계열 글꼴(SHX 등) — SmartCAD 글꼴 검색 경로로 사용 |
| `Materials/` | 재질 라이브러리(`.sldmat`)와 KS 재질 자료 |
| `Logo/` | 하이젠 CI·로고 (PNG/SVG/DXF/PDF) |
| `한화에어로스페이스_도면양식/` | 고객사 도면 양식과 작성 지침 |
| `img/` | 이 문서의 스크린샷 |
| `tests/` | pytest 테스트 |
| `swconfig.bat` | GUI 실행 런처 |
| `pyproject.toml`, `uv.lock` | uv 기반 Python 프로젝트 설정 |

> `backups/` 는 `.gitignore` 대상이며 `backups/standard/` 만 예외로 git 에 포함됩니다.
> SmartCAD 도 `SmartCAD/backups/*` 를 제외하고 `SmartCAD/backups/standard/` 만 포함합니다.

---

## 3. 새 PC 셋업

> SOLIDWORKS 를 새로 설치한 PC 를 팀 표준에 맞추는 순서입니다.
> 대부분 관리자 권한이 필요 없고, SOLIDWORKS 설치·제거 작업만 UAC 를 요구합니다.

**전체 흐름 (권장 — 원클릭)** — 클론 → `swconfig.bat` → **⚡ Quick Setup** 화면 이동 → **Run Quick Setup** → 우측 결과 요약 확인

> 개별 단계로 나눠 진행하거나 경로를 수동으로 확인·수정하려면 아래 [3.5](#35-설치-상태-확인--dashboard) ~ [3.9](#39-smartcad-설정) 절차를 따릅니다.

### 3.1 준비

| 항목 | 확인 |
| --- | --- |
| Windows | 10 / 11 (64-bit) |
| SOLIDWORKS | 설치 완료 (최초 실행 전이라도 Restore 시 자동 실행·종료로 초기화) |
| SmartCAD | 사용하는 경우 설치 후 **최소 1회 실행·종료** 완료 — 없으면 SmartCAD 복원만 건너뜁니다 |
| Git / Git LFS | 저장소 클론 및 `.dwg`/`.sld*` 등 LFS 파일 다운로드용 (`git lfs install`) |
| uv | Python 3.12 환경 자동 준비 (없으면 `swconfig.bat` 가 설치 안내) |

`swconfig.bat` 는 `.venv` 가 있으면 그것을 쓰고, 없으면 `uv` 로 실행합니다.
uv 가 없다면 [uv 설치 안내](https://docs.astral.sh/uv/)를 따라 설치한 뒤 다시 실행하세요.

### 3.2 저장소 클론

```powershell
cd D:\github
git clone https://github.com/mech-higenmotor/SOLIDWORKS.git
```

`D:\github\SOLIDWORKS` 를 권장합니다. 팀 표준 백업과 템플릿 경로가 이 위치를 기준으로 만들어져 있지만,
다른 곳에 두어도 복원할 때 경로가 자동으로 조정됩니다.

### 3.3 도구 실행

`D:\github\SOLIDWORKS\swconfig.bat` 를 더블클릭합니다. (콘솔에서는 `uv run swconfig`)

첫 실행은 uv 가 가상환경을 준비하므로 조금 걸릴 수 있습니다.

### 3.4 원클릭 일괄 셋업 — Quick Setup (권장)

좌측 사이드바 `About` 버튼 위의 **⚡ Quick Setup** 을 클릭해 화면을 연 뒤, 우측 상단의 **Run Quick Setup** 버튼을 누르면 중간 확인 팝업 없이 아래 4단계를 자동으로 일괄 수행합니다. (사이드바의 `Quick Setup` 버튼은 오동작을 막기 위해 화면 전환만 수행합니다.)

![Quick Setup 화면](img/swconfig_quick_setup.png)

| 순서 | 작업 | 기준·자동화 내용 |
| --- | --- | --- |
| 1 | **Backup** | 복원 시작 전 현재 PC 의 **SOLIDWORKS 및 SmartCAD 기존 설정을 자동 백업**(`Before Quick Setup`) |
| 2 | **SOLIDWORKS** | `backups/standard` 팀 표준 복원 — 최초 미실행 자동 초기화, 경로 자동 재매핑·수정, 복원 후 경로 검증 |
| 3 | **Add Fonts** | `Fonts_TrueType\` 의 모든 폰트를 현재 Windows 사용자 폰트 폴더에 복사·등록 (관리자 권한 불필요) |
| 4 | **SmartCAD** | `SmartCAD/backups/standard` 팀 표준 복원 — 미설치 시 자동 건너뜀(`Skipped`), 구버전 잔재물 정리, 활성 프로파일을 현재 사용자 ID 로 치환, 복원 후 경로 검증 |

- **실시간 진행 현황**: 우측 `Setup Progress` 카드의 진행률 바·단계별 배지(`Running` / `Done` / `Warning` / `Skipped` / `Failed`)와 하단 `Live Progress` 영역에서 진행 상황을 실시간으로 확인할 수 있습니다.
- **완료 결과 요약**: 모든 단계가 끝나면 우측 하단이 `Result Summary` 로 전환되어 전체 결과, 사전 백업 경로, 단계별 적용 건수·경고/오류 및 다음 조치 사항을 한눈에 정리해 줍니다.
- **단계 격리**: 실행 중인 앱(`SLDWORKS.exe` / `SmartCAD.exe`)이 있거나 한 단계가 실패해도 나머지 단계를 끝까지 수행하고 결과 요약에 조치 방법을 안내합니다. (다시 실행하려면 상단의 **Run Quick Setup** 버튼을 누르세요.)

### 3.5 설치 상태 확인 — Dashboard

![SW Config 대시보드](img/swconfig_dashboard.png)

- `SOLIDWORKS`, `Install path`, `ProgramData`, `User` 값을 확인합니다.
- 값이 비어 있으면 SOLIDWORKS 설치 여부를 확인한 뒤 화면을 다시 엽니다.

### 3.6 되돌림용 백업 (권장)

`Backup` → `Back up name` 에 이름(예: `initial setup`) 입력 → **Create backup now**.

![백업 화면](img/swconfig_backup.png)

현재 PC 설정이 `backups\<시각>\` 에 저장됩니다. 복원이 잘못되어도 이 백업으로 되돌릴 수 있습니다.

### 3.7 팀 표준 복원

`Restore` → 목록 맨 위 **★ TEAM STANDARD** 선택 → **Load** → `Scope`(`All settings`)와 `Target version`(`Auto`) 확인 → 경로 표 확인 → **Run restore**.

![복원 화면](img/swconfig_restore.png)

- `Path Adjustment` 는 백업 PC 의 경로를 이 PC 경로로 바꾼 결과입니다. `Same` 이면 그대로, `Needs review`/`Missing target` 이면 조치가 필요합니다.
- 경로가 맞지 않으면 행을 더블클릭해 직접 고치거나 **Find and Edit target path automatically** 로 이 PC 를 검색해 후보를 받습니다.
- **메이저 버전 차이가 2버전 이상**(예: 2026 표준 → 2024 이하 PC)이면 호환성 문제를 막기 위해 최신 버전 설치를 권유하는 팝업을 띄우고 복원을 중단합니다.
- **여러 버전이 누적·잔여 설치된 PC**에서는 최신 설치 버전만 남기고 과거 버전을 정리할지 묻는 3지 선택 팝업(`정리 후 복원` / `정리 없이 복원` / `취소`)이 표시됩니다. 정리를 선택하면 자동 백업·제거·환경 재탐지 후 복원을 이어서 진행합니다.
- **설치 후 아직 한 번도 실행하지 않은 SOLIDWORKS**는 복원 직전 자동으로 실행해 초기 사용자 설정(`HKCU`)을 생성한 뒤 종료하고 복원을 진행합니다.
- 복원 직전 현재 설정을 `Pre-restore backup` 으로 자동 백업하고, 복원 후 경로 검증(`Path check`)과 필요 시 권장 확인 사항 팝업(비경로 UI 언어, 기본 더미 경로 `c:\import.xls`, OneDrive `Documents` 안내)을 표시합니다.
- SOLIDWORKS 가 실행 중이면 경고 후 계속 여부를 묻습니다. 종료하고 복원하는 것을 권장합니다(종료 시 설정이 덮어써질 수 있음).
- 복원 후 SOLIDWORKS 를 다시 시작하면 옵션·파일 위치·툴바가 반영됩니다.

### 3.8 폰트 설치

`More` → `Add Fonts` → **Add fonts**.

![폰트 설치 화면](img/swconfig_fonts.png)

- `Fonts_TrueType\` 의 폰트를 현재 Windows 사용자 폰트 폴더에 복사·등록합니다. 관리자 권한이 필요 없습니다.
- SOLIDWORKS 가 이미 실행 중이었다면 재시작해야 폰트 목록에 반영됩니다.

### 3.9 SmartCAD 설정

`More` → `SmartCAD` → 목록의 **★ TEAM STANDARD** 선택 → **Restore selected**.

![SmartCAD 화면](img/swconfig_smartcad.png)

- SmartCAD 가 설치되어 있지 않으면 복원을 시작하지 않고 알림 후 중단합니다.
- 새 PC 에서 SmartCAD 를 한 번도 실행하지 않은 경우, 먼저 1회 실행 후 종료하여 `ProgramData`(플롯 스타일·가상 프린터)가 생성된 상태에서 복원하는 것을 권장합니다.
- SmartCAD 가 실행 중이면 파일 잠금 때문에 복원을 중단합니다. 종료 후 다시 실행하세요.
- `Recent File List`, `Setup`, 대화상자 좌표(`Settings\Dialogs`), 프린터 드라이버 바이너리(`PrinterSettings*`), `CuiBackup`, `_LASTUSEDPATH`, 루트 `installed` 등 PC 종속 항목은 복원 시 자동으로 제외됩니다.
- 활성 프로파일 이름(예: `dhkma`)과 해당 `.CUI`/`.xml`·`CUIPATH`·레지스트리 `Profiles\<프로파일>` 키는 **복원 대상 PC 의 Windows 사용자 ID** 로 자동 치환됩니다.
- 복원 시 **과거 미설치 버전의 잔재물**(Roaming/Local/ProgramData 의 삭제된 구버전 폴더, `HKCU\Software\SOFTLOID\SmartCAD*` 잔여 키)과 이전 프로파일 잔여 파일·키(`.CUI`/`.xml`/`.tmp`/`.bak`)를 자동으로 청소합니다. (현재 실제로 설치된 다른 버전은 삭제하지 않습니다.)
- 복원 시 `Fonts_TrueType\` 의 TrueType 폰트를 **자동으로 설치(`Add Fonts`)** 하며, 영문 Windows 등 `'맑은 고딕'`이 없는 환경에서는 UI/플롯 스탬프 글꼴을 설치된 `'Noto Sans KR'`로 자동 대체하고, 영문판 SmartCAD(`Lang\ENG`만 존재)에서는 `UILANG`/`Profiles\ENG`/`HELPPREFIX` 를 자동 조정합니다.
- 복원 후 경로 존재 여부를 자동 점검해 누락된 경로가 있으면 `System Log` 에 경고합니다.
- 복원 후 SmartCAD 를 다시 시작하면 프로파일·옵션·템플릿·폰트가 적용됩니다.

### 3.10 결과 확인

1. `Check Options` → **Verify against backup** 으로 섹션별 차이를 확인합니다.
2. SOLIDWORKS 를 실행해 `도구 > 옵션`, 파일 위치, 기본 템플릿, 툴바, 설계 라이브러리를 확인합니다.
3. 자동 복원으로 채워지지 않은 항목이 있으면 [6장](#6-solidworks-수동-설정)을 참고해 점검합니다.

### 3.11 (선택) 버전·데이터 정리

- 이전 SOLIDWORKS 버전이 쌓여 있으면 Dashboard → **Organize SOLIDWORKS**.
- `C:\SOLIDWORKS Data (1)`, `(2)` … 중복 폴더가 있으면 **Organize SOLIDWORKS Data path**.
- 두 기능 모두 실행 전 자동 백업과 확인 절차가 있습니다. ([5.6](#56-설치-버전데이터-폴더-정리))

---

## 4. SW Config 화면

tkinter/ttk 기반 GUI 이며, `GIT4SW` 프로젝트와 같은 스타일(clam 테마, `#059669` 포인트, 사이드바 + 카드 + 하단 `System Log`)을 씁니다.

### 4.1 실행

| 방법 | 명령 |
| --- | --- |
| 더블클릭 | [`swconfig.bat`](swconfig.bat) |
| 콘솔 | `uv run swconfig` |
| 모듈 | `python -m Solidworks` |
| 스크립트 | `.venv\Scripts\python.exe -m Solidworks` |

### 4.2 화면 구성

| 화면 | 하는 일 |
| --- | --- |
| 📊 Dashboard | 설치된 SOLIDWORKS 버전·경로·저장소·최근 백업 요약, 버전 정리(Organize) |
| 💾 Backup | 현재 설정 전체를 `backups\<시각>\` 에 저장 |
| ♻️ Restore | 백업 선택 → 경로 자동 조정 확인 → 미리보기 → 실행 |
| ⚙️ Check Options | **읽기 전용** 점검: 옵션 섹션 커버리지, 버전별 현황, 백업 대비 섹션 비교 |
| 🔤 More → Add Fonts | `Fonts_TrueType\` 폰트를 사용자 폰트로 설치 |
| 📐 More → SmartCAD | SmartCAD 프로필·레지스트리 백업/복원, 팀 표준 |
| ⚡ Quick Setup | 기존 설정 자동 백업 후 SOLIDWORKS·SmartCAD 팀 표준 복원 + Add Fonts 를 프롬프트 없이 일괄 수행·결과 요약 |
| ℹ️ About | 기능 요약과 버전 |

`Check Options` 는 읽기 전용입니다. 실제 백업·복원은 `Backup` / `Restore` 화면에서 수행합니다.

![시스템 옵션 점검 화면](img/swconfig_options.png)

하단 `System Log` 에 모든 작업이 시각·색상과 함께 남습니다. 문제가 생기면 이 로그를 먼저 확인하세요.

---

## 5. 자동 설정 상세

### 5.1 백업 형식

```
backups/20261126-161026/
    manifest.json    만든 시각, 이름, 원본 PC 환경(설치 경로/SOLIDWORKS Data/ProgramData/사용자/버전), 통계
    registry.json    HKCU\Software\SolidWorks 전체 (타입 보존)
```

- `registry.json` 은 `{"path", "values": {"이름": {"type", "data"}}, "keys": {...}}` 트리입니다.
  `REG_SZ`/`REG_EXPAND_SZ`/`REG_DWORD`/`REG_QWORD`/`REG_MULTI_SZ`/`REG_BINARY` 를 그대로 보존합니다.
- 기본적으로 **PC 종속 항목은 제외**합니다: 최근 파일·폴더 목록, 라이선스, 보안, 진단, 시작 프로그램,
  창 배치(`MainFrm`), 도킹 레이아웃. 필요하면 백업 화면의 체크박스(`Exclude PC-specific entries`)를 해제합니다.
- `manifest.json` 의 `stats` 에 전체 키·값 수가, `options`(및 `options.by_version`)에 버전별 시스템 옵션 커버리지(섹션 수/값 수)가 기록됩니다.
- `backups/` 는 git 에서 제외되고 **`backups/standard/` 만 포함**됩니다.
  다른 PC 로 옮길 때는 폴더째 압축해 복사해도 됩니다.

### 5.2 복원과 경로 조정

백업 값 안의 절대 경로를 **원본 PC 루트 → 대상 PC 루트** 로 다시 씁니다.

| 규칙 | 예 |
| --- | --- |
| 저장소 | `D:\github\SOLIDWORKS` → `C:\work\SOLIDWORKS` |
| SOLIDWORKS 설치 | `C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS` → 이 PC 의 설치 폴더 |
| SOLIDWORKS 설치 루트 | `C:\Program Files\SOLIDWORKS Corp` → 이 PC 의 상위 폴더 (`SOLIDWORKS CAM` 등 형제 제품 경로 포함) |
| ProgramData | `C:\ProgramData\SolidWorks` → 이 PC 의 ProgramData |
| SOLIDWORKS Data | `C:\SOLIDWORKS Data\` → 이 PC 의 `Toolbox Data Location` (`sw_data` 없는 구버전 백업에서도 자동 추론, 후행 `\` 보존) |
| 사용자 폴더 | `C:\Users\dhkima` → `C:\Users\<새 사용자>` |
| 버전 차이 | `SOLIDWORKS 2026`, `SOLIDWORKS CAM 2026`, `SOLIDWORKS Inspection 2026`, `swxauto2026`, `MenuVersion` 등 (레지스트리 키·애드인 키·경로 모두) |
| UI 언어 폴더 | `...\lang\korean\...` → 대상 PC 에 `korean` 이 없으면 설치된 `english`(또는 단일 언어 폴더)로 자동 폴백 |

- `;` 및 `*` 구분 경로 목록(`PreviousSelectedSWSTDList` 등)은 구성 요소별로 변환합니다.
- `CURRENT_USER`·`%ProgramData%`·`$(...)` 같은 플레이스홀더는 실존 여부 경고(`Needs review` / `Path check`)에서 제외합니다.
- 풀리지 않은 경로는 **Needs review**, 변환했지만 이 PC 에 없는 경로는 **Missing target** 으로 표시합니다.
- 복원 실행 전 현재 설정을 자동 백업하고, 실행 후 적용된 값을 다시 검사해 남은 누락 경로를 경고합니다.

**경로 자동 검사·수정 (기본 동작)**

복원 계획을 만들 때 값 안의 경로를 검사하고, 이 PC 에 없는 폴더는 `SOLIDWORKS Data (n)` 또는 같은 이름의 폴더를 검색해 자동으로 고칩니다.
`Load` 만 누르면 되고, 수정 내역은 `Auto-fixed N` 과 미리보기 `[Auto-fixed]` 에 남습니다.
파일 경로(`*.prtdot`, `*.txt` 등)와 플레이스홀더는 추측하지 않으며, 다른 SOLIDWORKS 연도 폴더나 `templates`·`Toolbox\lang\korean` 등 일반·무관한 하위 폴더로의 오치환도 차단합니다.
끄려면 GUI 의 `Auto-fix missing paths` 를 해제하거나 CLI 에 `--no-fix-paths` 를 줍니다.

**복원 시 자동화 및 안전장치**

| 조건 | 동작 |
| --- | --- |
| 메이저 버전 차이 2버전 이상 | 최신 SOLIDWORKS 설치를 권유하는 팝업(CLI 는 오류)을 띄우고 복원 중단 |
| 여러 버전·잔여 버전 감지 | 최신 **실제 설치** 버전만 남기고 과거 버전 삭제를 제안하는 3지 선택 팝업(`정리 후 복원` / `정리 없이 복원` / `취소`). 정리 실패·UAC 취소 시 복원 중단, 성공 시 환경 재탐지 후 복원 재계산 |
| 최초 설치 후 1회 미실행 | `SLDWORKS.exe` 를 자동 실행해 `HKCU` 초기 키 생성을 확인한 뒤 정상 종료하고 복원 진행 |
| 복원 후 권장 확인 사항 | 비경로 UI 언어(`CurrentLanguage`), 기본 더미 경로(`c:\import.xls`), OneDrive 리디렉션 시 빈 로컬 `Documents` 가 감지되면 권장 조치 팝업 표시 |

**경로 자동 탐색 (`Find and Edit target path automatically`)**

기본 경로 규칙(저장소/설치/설치 루트/ProgramData/SOLIDWORKS Data/사용자 폴더)으로 해결되지 않을 때 이 PC 를 검색해 후보를 제안합니다.

| 단계 | 내용 |
| --- | --- |
| 1 | 같은 경로가 그대로 있으면 제안 (신뢰도 high) |
| 2 | 같은 상대 경로가 다른 드라이브에 있으면 제안 (high) |
| 3 | 경로 끝 2~1개 세그먼트가 같은 폴더를 검색해 제안 (medium → low) |
| 선택 | 후보를 모두 선택된 상태로 보여 주고, 원하지 않는 행만 해제 → `Apply selected` |

`Re-run auto detection` 은 사용자가 만든 수정(수동 입력·자동 탐색 결과)을 모두 지우고 처음부터 다시 계산합니다.

### 5.3 팀 표준

팀 표준은 `backups/standard/` 에 두고 git 으로 공유합니다(`.gitignore`: `backups/*` + `!backups/standard/`).
다른 백업은 각 PC 에만 남습니다. 팀 표준은 **삭제할 수 없고 교체만** 가능합니다.

| 파일 | 내용 |
| --- | --- |
| `manifest.json` | 원본 PC·SOLIDWORKS 버전·값 개수 |
| `registry.json` | 설정 값 전체(타입 보존) |

**적용** — 새 PC 는 [3.4 Quick Setup](#34-원클릭-일괄-셋업--quick-setup-권장) 또는 [3.7](#37-팀-표준-복원) 순서대로 `Load` → `Run restore` 하면 됩니다.

**갱신 (프로젝트 관리자 수동 관리)**

팀 표준(`backups/standard/`)은 프로젝트 관리자가 수동으로 관리합니다. 기준 PC 에서 백업을 생성한 뒤 해당 백업 폴더(`manifest.json`, `registry.json`)를 `backups/standard/` 로 복사하고 git 에 커밋합니다.

```powershell
# 예: 기준 백업 내용을 backups/standard 로 수동 복사 후 커밋
git add backups/standard && git commit -m "Update team standard"
```

### 5.4 시스템 옵션

도구 > 옵션(시스템 옵션) 값은 **전부 레지스트리**에 있습니다.

```
HKEY_CURRENT_USER\Software\SolidWorks\SOLIDWORKS <연도>\<섹션>
```

- 섹션 1개가 옵션 탭/영역 1개에 해당합니다 (`General`, `Drawings`, `Performance`, `ExtReferences`,
  `Document Templates`, `Hole Wizard` …).
- SOLIDWORKS 2026 기준 **약 82개 섹션·9,400여 개 값**이며, 값이 없는 빈 섹션은 실행 상태에 따라 생겼다 사라집니다.
  PC 종속 7개 섹션(106개 값)을 제외한 값이 기본 백업에 담깁니다.
- 백업은 `Software\SolidWorks` 트리를 통째로 덤프하므로 **옵션 값이 하나도 빠지지 않습니다.**
  `Check Options` 의 **Verify against backup** 으로 섹션별 일치/차이를 확인할 수 있습니다.
- 팀 표준 백업을 만든 뒤 SOLIDWORKS 를 실행하면 대화상자 위치·성능 카운터 등 몇 개 값이 자동으로 바뀌어
  `Verify` 에서 `Change 4` 처럼 표시될 수 있습니다(정상 동작).

옵션만 골라 복원할 때는 범위(scope)를 지정합니다.

```powershell
uv run swconfig options                                  # 섹션 목록 + 커버리지
uv run swconfig options --diff backups\standard          # 백업과 섹션별 비교
uv run swconfig restore standard --scope options --dry-run
uv run swconfig restore standard --scope options --yes
```

GUI 복원 화면의 `Scope:` 에서 `System options only` 를 고르면 같은 동작입니다.

**범위 밖(의도적 제외)**

| 대상 | 이유 |
| --- | --- |
| `HKLM\SOFTWARE\SolidWorks\...` | PC 단위 설치 기본값. 관리자 권한/설치 시 결정되며 사용자 옵션이 아님 |
| Toolbox 데이터베이스, 재질/용접물 라이브러리 파일 | 옵션이 가리키는 **데이터**이며 경로는 옵션 값으로 함께 백업됨 |
| CAM/Visualize 등 애드인 자체 데이터 | 애드인별 별도 저장소 |
| 최근 파일/폴더, 라이선스, 보안, 진단, 창/도킹 배치 | PC 종속. 필요하면 백업 시 체크박스를 해제해 포함 |

### 5.5 여러 버전이 설치된 PC

SOLIDWORKS 는 버전마다 설정 트리를 따로 만듭니다(`HKCU\...\SOLIDWORKS 2024`, `2025`, `2026`).

| 동작 | 내용 |
| --- | --- |
| 버전 탐지 | `HKCU` + `HKLM` 을 함께 조회하고 실제 `SLDWORKS.exe` 가 존재하는 설치 버전(`active_versions`)을 우선 선택(잔여 키 오인 및 미실행 신규 설치 누락 방지) |
| 백업 | `Software\SolidWorks` 전체를 덤프하므로 모든 버전 트리가 한 번에 저장됨 |
| 복원 | 최신 버전 → 이 PC 의 최신 활성 버전(또는 `Target version` / `--target-version` 지정 버전), 나머지는 **같은 버전이 설치되어 있을 때만** 적용. 미설치 버전은 `Skipped …` 로 표시하고 건너뜀. 애드인 버전 키(`SOLIDWORKS CAM\2026` 등)와 서브트리별 연도 치환도 함께 처리 |
| 과거 버전 정리 연동 | 복원 실행 시 여러 버전·잔여물이 감지되면 최신 설치 버전만 남기고 과거 버전을 정리할지 묻는 3지 선택 팝업(CLI `--clean-old-versions` 또는 대화형 프롬프트) 제공 |
| 옵션 범위 복원 | `--scope options` 가 설치된 모든 버전 트리를 포함 |
| 점검 | `Check Options` 의 `Version:` 콤보로 버전별 현황 확인, `swconfig options --all` 로 요약 |

```text
version_map = {2026: 2026, 2025: None}
Skipped 1 version(s)  |  SOLIDWORKS 2025: not installed on this PC
```

제약

- 대상 PC 에 최신 버전 트리 하나만 있으면 **최신 버전 설정이 우선**합니다(같은 트리에 두 버전을 합치지 않음).
- 값 안의 `...\SOLIDWORKS 2025\...` 같은 경로는 그 버전이 유지될 때 그대로 둡니다.
- 메이저 버전 차이가 2버전 이상이면 호환성 보호를 위해 복원을 중단하고 최신 버전 설치를 권유합니다.

### 5.6 설치 버전·데이터 폴더 정리

**Organize SOLIDWORKS** — Dashboard 에서 이 PC 의 SOLIDWORKS 버전을 모두 찾아 표로 보여 줍니다
(정상 설치 + 이전 제거 후 남은 흔적). 남길 버전만 `☑` 로 두고 **Organize…** 를 누르면 나머지는 다음까지 정리됩니다.

| 대상 | 내용 |
| --- | --- |
| 프로그램 | MSI 제품을 `msiexec /x … /qn` 으로 제거 (관리자 권한, UAC 1회) |
| 레지스트리 | `HKCU`/`HKLM\Software\SolidWorks\SOLIDWORKS <연도>` |
| 데이터 | `C:\ProgramData\SolidWorks\*<연도>*`, `%APPDATA%`·`%LOCALAPPDATA%\SolidWorks\*<연도>*` |
| 바로가기 | 시작 메뉴의 `SOLIDWORKS <연도>`, `SOLIDWORKS 도구 <연도>` 그룹 |
| 프로그램 폴더 | 설치 폴더(다른 버전과 공유하지 않을 때만), 비게 된 `SOLIDWORKS Corp` 폴더 |

안전 장치

- 실행 전 확인 대화상자로 삭제 목록을 보여 주고 `REMOVE` 입력을 한 번 더 요구
- 실행 전 현재 설정을 자동 백업(`Before organize: …`)
- SOLIDWORKS 가 실행 중이면 중단
- 다른 버전과 공유하는 설치 폴더는 지우지 않고 경고만 표시
- 삭제 후 다시 검색해 남은 흔적(`still present: …`)을 보고

```powershell
uv run swconfig organize --keep 2026 --dry-run   # 삭제 목록만 확인
uv run swconfig organize --keep 2026 --yes       # 실제 정리 (관리자 권한 필요)
```

**SOLIDWORKS Data 경로 정리** — 재설치를 반복하면 Toolbox/Hole Wizard 데이터 폴더가
`C:\SOLIDWORKS Data (1)`, `(2)` … 로 누적됩니다(폴더당 약 500MB).
**Organize SOLIDWORKS Data path** 는 남은 SOLIDWORKS 버전이 하나일 때만 활성화되며, 다음을 한 번에 수행합니다.

1. SOLIDWORKS 가 실제로 쓰는 폴더를 `General\Toolbox Data Location` 설정에서 확인
2. `C:\SOLIDWORKS Data` 가 있지만 사용 중이 아니면 먼저 삭제
3. 사용 중인 폴더를 `C:\SOLIDWORKS Data` 로 이름 변경
4. 설정(`HKCU`/`HKLM\…\SOLIDWORKS <연도>\General\Toolbox Data Location`)을 새 경로로 수정
5. 나머지 `C:\SOLIDWORKS Data (n)` 폴더 삭제
6. `C:\SOLIDWORKS Data (1)` ~ `(9)` 를 **정션(디렉터리 링크)** 으로 생성해 모두 `C:\SOLIDWORKS Data` 를 가리키게 함

> 링크는 Windows **정션(junction)** 을 사용합니다. 심볼릭 링크와 달리 관리자 권한·개발자 모드 없이
> 동작하고, 응용 프로그램은 일반 폴더처럼 인식합니다.

안전 장치: SOLIDWORKS 실행 중이면 중단, 실제 데이터 폴더(`lang`, `browser` 포함)만 삭제,
`(1)`~`(9)` 자리에 다른 폴더가 있으면 건너뜀, 실행 전 설정 자동 백업, 실행 후 재확인.

```powershell
uv run swconfig organize-data --dry-run   # 이동/삭제 목록만 확인
uv run swconfig organize-data --yes       # 실제 정리 (관리자 권한 필요)
```

### 5.7 폰트 설치

`Fonts_TrueType\` 의 폰트를 **현재 Windows 사용자**의 폰트 폴더에 복사하고 등록합니다.
관리자 권한이 없어도 되고, 다른 사용자의 폰트 목록은 건드리지 않습니다.

| 단계 | 내용 |
| --- | --- |
| 복사 | `%LOCALAPPDATA%\Microsoft\Windows\Fonts` |
| 등록 | `HKCU\Software\Microsoft\Windows NT\CurrentVersion\Fonts` 에 표시 이름 + 파일 전체 경로 추가 |
| 즉시 적용 | `AddFontResourceW` + `WM_FONTCHANGE` 브로드캐스트 (SOLIDWORKS 는 재시작 후 반영) |
| 중복 방지 | 같은 내용의 파일이 다른 이름으로 이미 있으면 복사 생략, 같은 패밀리가 설치되어 있으면 등록 생략, 이름이 겹치면 `_1` 접미사 |

- TTF·OTF·TTC 를 지원하고, 폰트 이름은 `name` 테이블에서 읽습니다(파싱 실패 시 파일명 사용).
- `Fonts_TrueType` 에 폰트를 추가하면 다음 `Refresh` / `Add fonts` 때 함께 설치됩니다.
- 화면에서 폰트별 `Add`/`Installed`, `Windows`(`To register`/`Registered`/`Already installed`) 상태를 미리 확인할 수 있습니다.

```powershell
uv run swconfig fonts --dry-run             # 계획만 표시
uv run swconfig fonts --yes                 # 복사 + 사용자 등록
uv run swconfig fonts --no-register --yes   # 복사만 (등록 안 함)
```

### 5.8 SmartCAD 설정 백업/복원

SmartCAD(SOFTLOID) 사용자 설정은 두 곳에 있습니다.

| 위치 | 내용 |
| --- | --- |
| `%APPDATA%\SOFTLOID\SmartCAD <버전> <에디션>` | CUI 메뉴, 프로파일(xml), 템플릿, 색상, 맞춤법 사전, 카탈로그 |
| `HKCU\Software\SOFTLOID\SmartCAD <버전> <에디션>` | 도구 > 옵션 전체 값, 대화상자 상태, 최근 파일 목록 |

**Create backup now** 는 두 트리를 `SmartCAD\backups\<시각>\` 에 저장합니다.

```
SmartCAD/backups/20261126-231500/
    manifest.json    만든 시각/이름/PC/제품/버전/통계 + environment/products/install 정보
    registry.json    HKCU\Software\SOFTLOID\SmartCAD ... 트리 (타입 보존)
    files/           %APPDATA%\SOFTLOID\SmartCAD ... 의 파일 사본
```

- 백업에는 프로필 파일과 함께 **HKCU 설정 트리 전체**, **HKLM 설치 정보**(`InstallDir` 등),
  백업 PC 의 사용자/AppData/ProgramData/설치/저장소 경로, 설치된 모든 SmartCAD 버전의 폴더 목록이 기록됩니다.
  HKLM 정보는 경로 파악·비교용으로만 쓰고 복원할 때 HKLM 을 덮어쓰지 않습니다.
- SmartCAD 자체의 자동 백업 폴더(`Backup\`)와 `%LOCALAPPDATA%\...\GraphicsCache` 는 제외합니다.
  `%PROGRAMDATA%\SOFTLOID\...\Textures` 같은 설치 리소스도 백업 대상이 아닙니다.
- **SmartCAD 가 설치되어 있지 않으면 복원을 시작하지 않고 팝업으로 알린 뒤 중단합니다.**
- 복원은 이 PC 에서 감지한 설치 폴더·사용자 폴더·레지스트리 키를 기준으로 저장된 경로를 자동 변환합니다.

| 저장된 경로 | 복원 시 적용되는 경로 |
| --- | --- |
| 사용자 폴더 `C:\Users\<old user>` | 현재 사용자 폴더 |
| 문서 폴더 `C:\Users\<old user>\Documents` | 현재 사용자의 실제 `문서` 폴더 (OneDrive 리디렉션 포함) |
| `AppData\Roaming`, `AppData\Local` | 현재 사용자 폴더 기준 |
| `C:\ProgramData\SOFTLOID\<old user>` | `C:\ProgramData\SOFTLOID\<current user>` |
| 설치 폴더 `...\SOFTLOID\SmartCAD <old version> <edition>` | 이 PC 의 설치 폴더 (`HKLM\...\InstallDir` 또는 Program Files 검색, `CurVer` 우선) |
| 저장소 `D:\github\SOLIDWORKS` | 이 저장소의 현재 위치 |
| `<user>\github\SOLIDWORKS` (예전 클론) | 이 저장소의 현재 위치 |
| `...\SOFTLOID\SmartCAD <old version> <edition>` | 현재 제품의 Roaming/Local/ProgramData 폴더 |
| 레지스트리 키 `HKCU\Software\SOFTLOID\SmartCAD <old version>` | 현재 제품의 레지스트리 키 |

- 문자열 레지스트리 값과 XML/CUI/ATC/PGP 같은 텍스트 설정 파일(UTF-8/UTF-16/CP949) 안의 경로도 같은 규칙으로 바꿉니다.
  바이너리 템플릿·색상 파일은 건드리지 않으며, `SRCHPATH`/`SRCHPATHEXT` 에 대상 PC 에 없는 드라이브 루트(예: `D:\`)가 남아 있으면 자동으로 정리합니다.
- PC 종속 레지스트리 항목(`Recent File List`, `Setup`, `Settings\Dialogs`, `CuiBackup`, `PrinterSettingsPublic`/`PrinterSettingsPrivate`, `_LASTUSEDPATH`, 루트 `installed`)은 기본으로 복원에서 제외합니다. (CLI `--include-volatile` 로 포함 가능)
- 활성 커스텀 프로파일(예: `dhkma`)은 복원 대상 PC 의 Windows 사용자 ID 로 자동 치환됩니다 (`Profiles\<user>`, `<user>.CUI`, `<user>.xml`, `CUIPATH`).
- 복원 시 **과거 미설치 SmartCAD 버전의 잔여 디렉터리·레지스트리 키**와 이전 프로파일 파일·키·`.tmp`/`.bak` 파일을 자동 청소합니다(CLI `--no-clean` 으로 생략 가능; 현재 설치된 다른 버전과 `XCrashReport` 등은 보호).
- 복원 시 `Fonts_TrueType\` 를 **자동으로 사용자 폰트로 등록(`Add Fonts`)** 하며(CLI `--no-fonts` 로 생략 가능), `'맑은 고딕'`이 없는 영문 OS 에서는 `CMDBARFONT`/`PlotStampFontName` 을 `'Noto Sans KR'`로, `Lang\ENG` 만 있는 영문판 SmartCAD 에서는 `UILANG`/`Profiles\ENG`/`HELPPREFIX` 를 자동 조정합니다.
- Git LFS 가 내려받지 못한 포인터 파일(`.dwg` 등)이 감지되면 경고하고 복사를 건너뛰어 기존 템플릿 손상을 막습니다.
- 최초 실행 미완료, 버전·에디션·언어팩(`UILANG`) 불일치가 감지되면 복원 전에 경고를 표시하고, 복원 완료 후 경로 실존 여부(`verify_paths`)를 검증합니다.
- 복원 전에 현재 설정을 `Before restore` 라벨로 자동 백업하고, SmartCAD 가 실행 중이면 중단합니다.

**SmartCAD 팀 표준** — `SmartCAD/backups/standard/` 는 목록 맨 위에 `★ TEAM STANDARD` 로 고정되며, 프로젝트 관리자가 수동으로 관리합니다.

1. 기준 PC 에서 백업을 생성한 뒤 해당 백업 폴더 내용을 `SmartCAD/backups/standard/` 로 수동 복사
2. `git add SmartCAD/backups/standard && git commit`

팀 표준은 GUI 에서 삭제할 수 없으며, 새 PC 는 `Quick Setup` 또는 `Restore selected` 로 적용합니다.

```powershell
uv run swconfig smartcad list                       # 현재 설정 + 백업 목록
uv run swconfig smartcad backup --label "initial setup"
uv run swconfig smartcad restore standard --dry-run
uv run swconfig smartcad restore standard --yes
```

### 5.9 모듈 구조

| 경로 | 역할 |
| --- | --- |
| `Solidworks/paths.py` | 저장소 루트 탐색, 자산 경로 |
| `Solidworks/solidworks.py` | SOLIDWORKS 설치·활성 버전 탐지, 실행 상태 확인, 최초 1회 자동 초기화 |
| `Solidworks/environment.py` | 이 PC 환경 스냅샷(`sw_install`·`sw_data` 포함, 경로 재매핑 기준) |
| `Solidworks/registry.py` | 레지스트리 읽기/쓰기, 타입 보존 덤프 |
| `Solidworks/options.py` | 시스템 옵션 섹션 카탈로그·커버리지·섹션별 비교 |
| `Solidworks/backup.py` | 백업 생성/목록/삭제, PC 종속 키 제외 |
| `Solidworks/remap.py` | 경로·연도·UI 언어 폴더 재매핑 규칙과 문자열 재작성 |
| `Solidworks/suggest.py` | 누락/미해결 경로를 이 PC 에서 검색해 대체 후보 제안·안전한 자동 수정 |
| `Solidworks/restore.py` | 복원 계획(plan) 생성/실행 (`scope`, `target_version`, 버전 격차 검사, 권장 안내) |
| `Solidworks/organize.py` | 설치된 버전 정리, 최신 버전 유지 계획(`plan_keep_latest`) |
| `Solidworks/datafolder.py` | `C:\SOLIDWORKS Data` 경로 통합 및 `(1)`~`(9)` 정션 관리 |
| `Solidworks/fonts.py` | 폰트 스캔·이름 파싱, 사용자 폰트 폴더 복사·등록 |
| `Solidworks/smartcad.py` | SmartCAD 프로필·레지스트리 백업/복원, 설치 감지·경로 조정 |
| `Solidworks/quick_setup.py` | 사전 백업·SOLIDWORKS·Add Fonts·SmartCAD 무인 일괄 셋업 오케스트레이션 및 결과 요약 |
| `Solidworks/doctor.py` | 설치·레지스트리 점검(읽기 전용) |
| `Solidworks/cli.py` | `swconfig` 명령줄 |
| `Solidworks/gui/` | tkinter GUI (`theme`, `app`, `dashboard`, `backup_page`, `restore_page`, `cleanup_dialog`, `options_page`, `fonts_page`, `smartcad_page`, `quick_setup_page`, `about` …) |

---

## 6. SOLIDWORKS 수동 설정

> 아래 항목은 팀 표준 백업이 대부분 담고 있으므로 새 PC 에서는 [3.4 Quick Setup](#34-원클릭-일괄-셋업--quick-setup-권장) 또는 [3.7](#37-팀-표준-복원) 복원으로 끝나는 경우가 많습니다.
> 자동 복원이 어려운 환경이거나 값을 직접 확인할 때 참고하세요.

### 6.1 시스템 옵션

`도구 > 시스템 옵션` 에서 아래 섹션을 차례로 확인하며 팀 표준에 맞춥니다.

- 일반, MBD, 도면, 색
- 스케치, 표시, 선택
- 성능, 어셈블리, 외부 참조
- 파일 위치, 기본 템플릿
- FeatureManager, 스핀 상자 증분, 뷰
- 백업/복구, 터치, 구멍 가공 마법사/Toolbox
- 파일 탐색기, 검색, 공동 작업
- 메시지/오류/경고, 설정 동기화, 불러오기, 내보내기

정확한 값은 `Check Options` 의 `Verify against backup`, 또는 CLI `swconfig options --diff backups\standard` 로 비교하는 것이 가장 빠릅니다.

### 6.2 파일 위치·기본 템플릿

`도구 > 옵션 > 파일 위치`

| 항목 | 경로 |
| --- | --- |
| 문서 템플릿 | `D:\github\SOLIDWORKS\templates` |
| BOM 템플릿 | `D:\github\SOLIDWORKS\templates` |
| 사용자 정의 속성 파일 | `D:\github\SOLIDWORKS\templates` |
| 설계 라이브러리 | `D:\github\SOLIDWORKS\LIB` |
| 수정본 테이블 템플릿 | `D:\github\SOLIDWORKS\templates` |

`도구 > 시스템 옵션 > 기본 템플릿` 에서 파트·어셈블리 기본 템플릿을 각각
`templates\HIGEN_PRT.prtdot`, `templates\HIGEN_ASSY.asmdot` 로, 도면은 사용하는 양식에 따라
`templates\HIGEN_A2.drwdot` 또는 `templates\HIGEN_A3.drwdot` 로 지정합니다.

### 6.3 공용부품 라이브러리 등록

SOLIDWORKS 기본 라이브러리를 보충하기 위한 절차입니다.

1. 우측 `SOLIDWORKS 리소스` 영역의 왼쪽으로 돌출된 탭 중 두 번째 `설계 라이브러리` 선택
2. 상단의 `파일 위치 추가` 아이콘 선택
3. `D:\github\SOLIDWORKS\LIB` 등록
4. `LIB` 항목이 생겼는지 확인

### 6.4 사용자 정의 속성 탭

파일 속성 입력을 편하게 하기 위한 메뉴입니다.

**파트** — `Ctrl+N` 으로 새 파트 → `SOLIDWORKS 리소스` 의 맨 아래 `사용자 정의 속성` 탭 → `속성 탭 빌더` → `열기` →
`D:\github\SOLIDWORKS\templates\template.prtprp`

**어셈블리** — 새 어셈블리 → 같은 순서로 → `D:\github\SOLIDWORKS\templates\template.asmprp`

### 6.5 편리한 메뉴·툴바

**파트** — 빈 파트를 열고 리본 빈 칸에서 마우스 오른쪽 → `사용자 정의` → `도구 모음` 탭에서 체크

- `곡면`
- `렌더링 도구`
- `보기(빠른 보기)`
- `선택 필터`

**도면** — 빈 도면을 열고 같은 방법으로 `도면` 탭에서 체크

- `레이어`

---

## 7. SmartCAD 설정

SmartCAD 는 AutoCAD 계열 설정 체계를 쓰므로, 아래 항목을 팀 표준으로 맞춥니다.
`swconfig` 로 팀 표준(`SmartCAD/backups/standard`)을 복원하면 대부분 자동으로 적용됩니다.

### 7.1 팀 표준으로 적용

1. 새 PC 라면 SmartCAD 를 한 번 실행했다가 종료합니다 (`ProgramData` 기본 리소스 초기화).
2. `swconfig.bat` 실행 → `More` → `SmartCAD`
3. 목록에서 **★ TEAM STANDARD** 선택 → **Restore selected**
4. SmartCAD 재시작 → 옵션·템플릿·CUI 확인

SmartCAD 가 설치되어 있지 않거나 실행 중이면 복원이 중단됩니다. ([5.8](#58-smartcad-설정-백업복원))

### 7.2 수동 설정

`도구 > 옵션` 에서 다음을 확인합니다.

**파일 탭**

| 항목 | 값 |
| --- | --- |
| 도면 파일 위치 | `D:\` |
| 작업 지원 파일 검색 경로 > 글꼴 | `D:\github\SOLIDWORKS\Fonts_AutoCAD`, `D:\github\SOLIDWORKS\Fonts_TrueType` |
| 템플릿 경로 > 도면 템플릿 파일 위치 | `D:\github\SOLIDWORKS\templates` |
| 템플릿 | `HIGEN_A3.dwt` |
| 대체 글꼴 파일 | `ARIALUNI.TTF` |
| 템플릿 경로 > 시트 세트 템플릿 | `D:\github\SOLIDWORKS\templates` |

**열기 및 저장 탭**

- `다른 이름으로 저장` : `AutoCAD 2013/LT2013 DXF (*.dxf)` 로 설정할 것을 권장

**플롯 및 게시 탭**

- 기본 출력 장치 : `Microsoft Print to PDF` 로 설정할 것을 권장
- `GDI 플로터 드라이버 사용` 체크 권장

### 7.3 시스템 변수 관리자

`도구 > 시스템 변수 관리자`

| 변수 | 값 | 효과 |
| --- | --- | --- |
| `SELECTIONPREVIEW` | `0` | 마우스가 올라간 위치의 선분 하이라이트를 끔 |
| `DYNMODE` | `0` | 값 입력 시 마우스 위치에 생기는 입력칸을 끔 |

두 변수는 도면 작업 속도를 높이기 위한 설정입니다.

---

## 8. 템플릿·폰트·라이브러리

### 8.1 `templates/`

| 종류 | 파일 |
| --- | --- |
| SOLIDWORKS 시트 형식 | `HIGEN_A2.slddrt`, `HIGEN_A3.slddrt` |
| SOLIDWORKS 도면 템플릿 | `HIGEN_A2.drwdot`, `HIGEN_A3.drwdot` |
| SOLIDWORKS 파트 템플릿 | `HIGEN_PRT.prtdot` |
| SOLIDWORKS 어셈블리 템플릿 | `HIGEN_ASSY.asmdot` |
| SmartCAD/AutoCAD 도면 템플릿 | `HIGEN_A2.dwt`, `HIGEN_A3.dwt` |
| SmartCAD/AutoCAD 표준 검사용 | `HIGEN_A3.dws` |
| 플롯 페이지 설정 | `HIGEN_A2_Plot_Page_Setting_in_AutoCAD.dwg`, `HIGEN_A3_Plot_Page_Setting_in_AutoCAD.dwg` |
| BOM 템플릿 | `HIGEN_BOM.sldbomtbt`, `HIGEN_BOM_02.sldbomtbt`, `HIGEN_BOM_BASIC.sldbomtbt`, `HIGEN_BOM_EXPLODE.sldbomtbt`, `HIGEN_BOM_PRT_EN.sldbomtbt` |
| 수정표 | `HIGEN_REVISION.sldtbt`, `HIGEN_REVISION_EN.sldtbt` |
| 특성표 | `HIGEN_SPEC_SPUR_GEAR*.sldtbt`, `HIGEN_SPEC_ROBOT_*.sldtbt` |
| 사용자 정의 속성 | `template.prtprp`, `template.asmprp` |
| 고객사 양식 | `한화에어로스페이스_A2.DRWDOT`, `한화에어로스페이스_A3.DRWDOT`, `한화에어로스페이스_부품목록.sldbomtbt`, `한화에어로스페이스_수정내용.sldrevtbt` |
| DWG 매핑 | `Map2AutoCAD.txt` — dwg 저장 시 매핑 파일, 가급적 사용을 권장하지 않음 |

### 8.2 폰트

| 폴더 | 내용 | 사용 방법 |
| --- | --- | --- |
| `Fonts_TrueType/` | TTF/OTF/TTC (Noto Sans/Serif KR, Freesentation, LG Smart, D2Coding, ARIALUNI, SimSun 등) | `Add Fonts` 로 현재 사용자 폰트에 설치 |
| `Fonts_AutoCAD/` | AutoCAD 계열 글꼴(SHX 등) | SmartCAD 글꼴 검색 경로에 등록해 사용 |

### 8.3 라이브러리·재질·로고

| 경로 | 내용 |
| --- | --- |
| `LIB/` | 체결류·MISUMI·베어링·오일실 등 공용 부품, `BOLT_ASSY.SLDASM` 등 어셈블리 |
| `Materials/` | `사용자정의 재질.sldmat`, `KS규격 재질라이브러리.sldmat`, `KS재질 라이브러리.pdf` |
| `Logo/` | 하이젠 CI/로고 PNG·SVG·DXF, CI 매뉴얼 PDF |
| `한화에어로스페이스_도면양식/` | 고객사 2D 양식(A0~A3 DWG/CATDrawing)과 도면 작성 지침 PDF |

---

## 9. CLI 레퍼런스

GUI 없이 같은 작업을 수행할 수 있습니다. 모든 명령은 저장소 루트에서 실행합니다.

```powershell
uv run swconfig                                  # GUI 실행 (= swconfig gui)
uv run swconfig doctor                           # 설치·레지스트리 점검 (읽기 전용)
uv run swconfig paths                            # 저장소 자산 폴더 경로

uv run swconfig options                          # 시스템 옵션 섹션/커버리지
uv run swconfig options --diff backups\standard  # 팀 표준과 섹션별 비교
uv run swconfig options --all                    # 설치된 모든 버전 요약
uv run swconfig options --sw-version 2025        # 특정 버전 점검

uv run swconfig backup --label "initial setup"   # 현재 설정 백업
uv run swconfig backup --all                     # PC 종속 항목까지 포함

uv run swconfig restore standard --dry-run       # 팀 표준 복원 계획만 확인
uv run swconfig restore standard --yes           # 팀 표준 적용 (경로 자동 검사·수정)
uv run swconfig restore standard --scope options --yes        # 옵션만 복원
uv run swconfig restore standard --target-version 2025 --dry-run  # 특정 버전 대상 복원 확인
uv run swconfig restore standard --clean-old-versions --yes   # 과거 버전 정리 후 팀 표준 적용
uv run swconfig restore standard --no-fix-paths --dry-run     # 자동 수정 없이 확인

uv run swconfig organize --keep 2026 --dry-run   # 설치된 버전 정리 계획
uv run swconfig organize --keep 2026 --yes       # 실제 정리 (관리자 권한)
uv run swconfig organize-data --dry-run          # SOLIDWORKS Data 폴더 정리 계획
uv run swconfig organize-data --yes              # 실제 정리 (관리자 권한)

uv run swconfig fonts --dry-run                  # 폰트 설치 계획
uv run swconfig fonts --yes                      # 사용자 폰트로 등록

uv run swconfig smartcad list                    # SmartCAD 설정 + 백업 목록
uv run swconfig smartcad backup --label "initial setup"
uv run swconfig smartcad restore standard --dry-run
uv run swconfig smartcad restore standard --yes

uv run swconfig quick-setup                      # 기존 설정 백업 + SOLIDWORKS/Add Fonts/SmartCAD 팀 표준 무인 일괄 적용
```

`--dry-run` 없이 실행하는 파괴적 작업은 확인 프롬프트를 띄웁니다. 자동화할 때만 `--yes` 를 사용하세요.

---

## 10. 개발·문제 해결

### 10.1 개발

```powershell
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

### 10.2 문제 해결

| 증상 | 원인·해결 |
| --- | --- |
| `swconfig.bat` 가 "Python runtime not found" | uv 또는 `.venv` 가 없음 → uv 설치 후 다시 실행 (`uv sync`) |
| 복원 경로가 `Needs review` / `Missing target` | 행 더블클릭으로 직접 수정, 또는 `Find and Edit target path automatically` |
| 메이저 버전 차이로 복원이 중단됨 | 백업과 대상 PC 의 버전 차이가 2버전 이상 → 팀 표준과 같거나 최신 SOLIDWORKS 설치 후 재시도 |
| 복원 후 `Recommended follow-up checks` 팝업 | 비경로 언어(`CurrentLanguage`), 기본 더미 경로(`c:\import.xls`), OneDrive `Documents` 안내 — 팝업의 권장 조치 참고 |
| 복원 후 옵션이 일부 다름 | SOLIDWORKS 가 실행 중 값을 덮어쓸 수 있음 → 종료 후 복원, `Verify against backup` 로 재확인 |
| SmartCAD 복원이 시작되지 않음 | SmartCAD 미설치 또는 실행 중 → 설치/종료 후 재시도 |
| SOLIDWORKS 에 폰트가 안 보임 | SOLIDWORKS 재시작 (Windows 폰트 캐시는 즉시 갱신됨) |
| 팀 표준이 목록에 없음 | `backups/standard/` 가 비었거나 git 에서 빠짐 → 프로젝트 관리자가 기준 백업을 `backups/standard/` 에 수동 배치 후 커밋 |
| 여러 버전 중 하나만 남기고 싶음 | Dashboard → `Organize SOLIDWORKS` ([5.6](#56-설치-버전데이터-폴더-정리)) |
| `C:\SOLIDWORKS Data (n)` 가 계속 늘어남 | `Organize SOLIDWORKS Data path` 로 하나로 통합 ([5.6](#56-설치-버전데이터-폴더-정리)) |
| 설정을 잘못 바꿈 | `Backup` 화면에서 `Pre-restore backup`/`Before organize` 백업을 선택해 복원 |

모든 작업 기록은 GUI 하단 `System Log` 와 콘솔 출력에 남습니다. 문제를 보고할 때 이 로그를 함께 첨부하세요.
