# `Solidworks/` — SOLIDWORKS 표준 환경 자동 설정 (GUI)

[`solidworks_config.md`](../solidworks_config.md) 의 수동 설정 절차를 코드로 옮긴 도구다.
GUI(tkinter/ttk)로 **설정 백업 · 설정 복원 · 표준 정의** 를 수행한다.
화면 스타일은 `D:\codeberg\GIT4SW` 프로젝트와 동일하다(clam 테마, `#059669` 포인트,
사이드바 + 카드 + 하단 System Log).
**GUI 문구와 Python 소스는 모두 영어**로 작성한다 (한글 사용 안 함).

![SW Config GUI](../img/swconfig_gui.png)

## 실행

| 방법 | 명령 |
| --- | --- |
| 더블클릭 | 루트의 [`swconfig.bat`](../swconfig.bat) (가상환경이 없으면 uv 로 자동 실행) |
| 콘솔 | `uv run swconfig` |
| 모듈 | `python -m Solidworks` |
| 스크립트 | `.venv\Scripts\python.exe -m Solidworks` |

## 화면 구성

| 화면 | 하는 일 |
| --- | --- |
| 📊 Dashboard | SOLIDWORKS 버전/설치 경로, 저장소, 표준 정의 상태, 최근 백업 요약 · `Compare with standard` |
| 💾 Backup | 현재 PC 설정 전체를 `backups\<시각>\` 에 저장 (`Create backup now`) |
| ♻️ Restore | 백업 선택(`Load`) → **경로 자동 조정 확인**(`Path Adjustment`) → 미리보기 → 실행(`Run restore`, 적용 전 자동 백업). `Find and Edit target path automatically` 로 이 PC 를 검색해 대체 경로를 제안받을 수 있다 |
| ⚙️ Options | 시스템 옵션 섹션 83개 커버리지 확인 · 섹션별 백업 대비 상태(`Verify against backup`) · 옵션만 복원 |
| 📐 Standard | 현재 설정을 `standard.toml` 로 캡처(`Capture from this system`) / 이 PC 에 적용(`Apply standard to system`) |
| ℹ️ About | 사용 안내 |

![Restore view](../img/swconfig_restore.png)

![System options](../img/swconfig_options.png)

![About](../img/swconfig_about.png)

하단 `System Log` 에 모든 작업이 시각/색상과 함께 남는다.

## 백업 형식

```
backups/20261126-161026/
    manifest.json    만든 시각, 이름, 원본 PC 환경(설치 경로/ProgramData/사용자/버전), 통계
    registry.json    HKCU\Software\SolidWorks 전체 (타입 보존, 타입별 JSON)
    standard.toml    백업 시점의 표준 정의 사본
```

* `registry.json` 은 `{"path", "values": {"이름": {"type", "data"}}, "keys": {...}}` 트리다.
  `REG_SZ`/`REG_EXPAND_SZ`/`REG_DWORD`/`REG_QWORD`/`REG_MULTI_SZ`/`REG_BINARY` 를 그대로 보존한다.
* 기본적으로 **PC 종속 항목은 제외**한다: 최근 파일/폴더 목록, 라이선스, 보안, 진단,
  시작 프로그램, 창 배치(`MainFrm`), 도킹 레이아웃. (GUI 체크박스로 포함 가능)
* `manifest.json` 의 `options` 항목에 **시스템 옵션 커버리지**(섹션 수/값 수)가 기록된다.
* `backups/` 는 `.gitignore` 대상이다. 단, **`backups/standard/` 만 예외로 git 에 포함**한다.
  다른 PC 로 옮길 때는 폴더째 압축해 복사한다.

## 팀 표준 (`backups/standard/`)

팀 표준은 `backups/standard/` 에 보관하고 **git 으로 공유**한다(`.gitignore`: `backups/*`
+ `!backups/standard/`). 다른 백업은 각 PC 로컬에만 남는다.

| 파일 | 내용 |
| --- | --- |
| `manifest.json` | 원본 PC·SOLIDWORKS 버전·값 개수 |
| `registry.json` | 설정 값 전체(타입 보존) |
| `standard.toml` | 그 시점의 표준 정의 사본 |

**새 PC 에서 팀 표준 적용**

1. SOLIDWORKS 설치 후 저장소를 클론
2. `swconfig.bat` 실행 → `Restore` 화면
3. `Select Backup` 에서 맨 위 `★ TEAM STANDARD — …` 선택 (선택하면 옆에 `★ TEAM STANDARD` 배지)
4. `Load` → 미리보기 확인 → `Run restore`

**팀 표준 갱신**

```powershell
uv run swconfig promote-standard                    # 가장 최근 백업을 팀 표준으로 승격
uv run swconfig promote-standard backups\20261126-170316
git add backups/standard && git commit -m "Update team standard"
```

GUI 에서는 `Backup` 화면 → 기준 백업 선택 → `Set as team standard`.
팀 표준은 삭제할 수 없고 **교체만** 가능하다.

## 시스템 옵션 전체 백업/복원

도구 > 옵션(시스템 옵션) 값은 **전부 레지스트리**에 있다::

    HKEY_CURRENT_USER\Software\SolidWorks\SOLIDWORKS <연도>\<섹션>

* 섹션 1개가 옵션 탭/영역 1개에 해당한다 (예: `General`, `Drawings`, `Performance`,
  `ExtReferences`, `Document Templates`, `Hole Wizard`).
* 이 PC(SOLIDWORKS 2026) 실측: **9,758개 값**. 섹션 수는 80여 개이며, 값이 없는 빈 섹션은
  실행 상태에 따라 생겼다 사라지므로 82↔83 처럼 달라진다.
  그중 PC 종속 7개 섹션(106개 값: 최근 목록, 보안, 이벤트 로그, 도킹 레이아웃 등)을
  제외한 **9,652개 값**이 기본 백업에 담긴다.
* 백업은 `Software\SolidWorks` 트리를 통째로 덤프하므로 **옵션 값이 하나도 빠지지 않는다.**
  `Options` 화면의 `Verify against backup` 로 섹션별 일치/차이를 눈으로 확인할 수 있다.
* 팀 표준 백업을 만든 뒤 SOLIDWORKS 를 실행하면 대화상자 위치·성능 카운터 등 몇 개 값이
  자동으로 바뀌어 `Verify` 에서 `Change 4` 처럼 표시될 수 있다(정상 동작).

옵션만 골라 복원할 때는 범위(scope)를 지정한다.

```powershell
uv run swconfig options                                  # 섹션 목록 + 커버리지
uv run swconfig options --diff backups\20261126-164217   # 백업과 섹션별 비교
uv run swconfig restore backups\20261126-164217 --scope options --dry-run
uv run swconfig restore backups\20261126-164217 --scope options --yes
```

GUI 복원 화면의 `Scope:` 에서 `System options only` 를 고르면 같은 동작을 한다.

**범위 밖(의도적 제외)**

| 대상 | 이유 |
| --- | --- |
| `HKLM\SOFTWARE\SolidWorks\...` (5,772개 값) | PC 단위 설치 기본값. 관리자 권한/설치 시 결정되며 사용자 옵션이 아니다 |
| Toolbox 데이터베이스, 재질/용접물 라이브러리 파일 | 옵션이 가리키는 **데이터**이며 경로는 옵션 값으로 함께 백업된다 |
| CAM/Visualize 등 애드인 자체 데이터 | 애드인별 별도 저장소 |
| 최근 파일/폴더 목록, 라이선스, 보안, 진단, 창/도킹 배치 | PC 종속. 필요하면 백업 시 체크박스를 해제해 포함 |

## 복원할 때 경로를 어떻게 조정하나

백업 값 안의 절대 경로를 **원본 PC 루트 → 대상 PC 루트** 로 다시 쓴다.

| 규칙 | 예 |
| --- | --- |
| 저장소 | `D:\github\SOLIDWORKS` → `C:\work\SOLIDWORKS` |
| SOLIDWORKS 설치 | `C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS` → 이 PC 의 설치 폴더 |
| ProgramData | `C:\ProgramData\SolidWorks` → 이 PC 의 ProgramData |
| 사용자 폴더 | `C:\Users\dhkima` → `C:\Users\<새 사용자>` |
| 버전 차이 | `...\SOLIDWORKS 2026\...` → `...\SOLIDWORKS 2025\...` (레지스트리 키/경로 모두) |

* 경로 목록(`;` 구분)은 구성 요소별로 변환한다.
* 자동으로 풀리지 않는 경로는 **확인 필요**, 변환했지만 이 PC 에 없는 경로는
  **대상 경로 없음** 으로 표시한다.
* 복원 화면의 경로 표에서 행을 더블클릭하면 대상 경로를 직접 고칠 수 있다.
* 복원 실행 전에 현재 설정을 자동으로 백업한다(`복원 전 자동 백업`).

### 경로 자동 탐색 (`Find and Edit target path automatically`)

`Re-run auto detection` 은 고정된 4개 규칙(저장소/설치/ProgramData/사용자 폴더)만 다시
계산한다. 아래 경우에는 규칙만으로 해결되지 않으므로, 이 버튼으로 **이 PC 를 검색해
후보를 제안**받는다.

* 규칙이 가리키는 대상 폴더가 이 PC 에 없을 때 (예: SOLIDWORKS 를 `D:\SW2026` 에 설치)
* 값 안의 경로가 어떤 규칙에도 걸리지 않을 때 (`Z:\shared\LIB` 같은 외부 경로)

탐색 근거와 동작:

| 단계 | 내용 |
| --- | --- |
| 1 | 같은 경로가 이 PC 에 그대로 있으면 그 경로를 제안 (신뢰도 high) |
| 2 | 같은 상대 경로가 **다른 드라이브**에 있으면 제안 (high) |
| 3 | 경로 끝 2개 → 1개 세그먼트가 같은 폴더를 검색해 제안 (medium → low) |
| 검색 범위 | 저장소·상위 폴더, 사용자 폴더, ProgramData, Program Files, 존재하는 드라이브 (깊이 3, 4,000 폴더 상한) |
| 선택 | 후보는 대화상자에 **모두 선택된 상태**로 표시 → 원하지 않는 행만 해제 → `Apply selected` |
| 반영 | 선택한 후보는 기존 규칙의 대상 변경 또는 새 사용자 규칙으로 경로 표에 추가되고, 미리보기가 즉시 다시 계산된다 |

![Suggested target paths](../img/swconfig_suggest.png)

`Re-run auto detection` 은 사용자가 만든 수정(수동 입력·자동 탐색 결과)을 모두 지우고
처음부터 다시 계산한다.

## 표준 정의(`standard.toml`)

"이 저장소를 클론한 PC 의 SOLIDWORKS 는 이렇게 설정되어야 한다" 는 단일 기준이다.
`[[file_location]]`(파일 위치)과 `[[default_template]]`(기본 템플릿)을 선언한다.

```toml
[[file_location]]
id = "design_library"                   # 내부 식별자
label = "Design Library"                # 화면 표시(영어)
key = "ExtReferences"                   # HKCU\Software\SolidWorks\SOLIDWORKS <연도>\ 아래 키
value_name = "Content Manager Folders"  # 값 이름
mode = "merge"                          # merge: 기존 값 유지 + 추가 / replace: 지정 경로만
paths = ["LIB"]                         # 저장소 루트 기준 상대 경로
```

* **`Capture from this system`**: 이 PC 레지스트리 값을 읽어 `[meta]`(캡처 시각/PC/버전)와 함께
  파일을 다시 쓴다. 저장소 안의 경로는 상대 경로로 바뀌므로 다른 PC 에서도 그대로 쓸 수 있다.
* **`Apply standard to system`**: `mode = merge` 면 기존 항목을 유지하고 저장소 경로만 추가한다.
* `standard.toml` 은 **파일 위치/기본 템플릿**(자주 바뀌는 소수 항목)만 담는다.
  나머지 시스템 옵션 전체는 백업(`backups\`)으로 주고받는다.

### 기준 폴더 (Base folder)

`standard.toml` 의 상대 경로는 **기준 폴더**를 기준으로 풀린다. 프로젝트를 다른 경로에
클론했거나 패키지로 설치했다면 `Standard` 화면 상단에서 기준 폴더를 바꾼다.

* `Change folder…` → 폴더 선택 → 표의 `Standard value (resolved)`/`Status` 가 즉시 갱신
* `Use default` → 이 설치에서 자동으로 찾은 프로젝트 루트로 복귀
* 설정은 저장소가 아니라 `%APPDATA%\SWConfig\config.json` 에 저장된다
  (PC 로컬 경로가 git 에 들어가지 않음)
* `standard.toml` 자체도 `<기준 폴더>\Solidworks\standard.toml` 을 우선 사용하고,
  없으면 패키지에 포함된 사본을 읽는다 (설치형 패키지 대비)
* `Status` 열: `OK` 또는 `missing N` (없는 항목은 주황색으로 표시)
* CLI: `uv run swconfig --base D:\work\SOLIDWORKS standard`

![Standard](../img/swconfig_standard.png)

## 모듈 구조

| 경로 | 역할 |
| --- | --- |
| `standard.toml` | 표준 정의(단일 기준) |
| `paths.py` | 저장소 루트 탐색, 자산 경로 |
| `config.py` | PC 로컬 설정(`%APPDATA%\SWConfig\config.json`) — 기준 폴더 |
| `environment.py` | 이 PC 환경 스냅샷(경로 재매핑 기준) |
| `registry.py` | 레지스트리 읽기/쓰기, 타입 보존 덤프 |
| `options.py` | 시스템 옵션 섹션 카탈로그·커버리지·섹션별 비교 |
| `backup.py` | 백업 생성/목록/삭제, 휘발성 키 제외 |
| `remap.py` | 경로 재매핑 규칙과 문자열 재작성 |
| `suggest.py` | 누락/미해결 경로를 이 PC 에서 검색해 대체 경로 후보 제안 |
| `restore.py` | 복원 계획(plan) 생성 / 실행 (`scope=all|options`) |
| `standard.py` | 표준 캡처·렌더·적용 계획 |
| `settings.py` | 표준 정의 파싱/검증 |
| `doctor.py` | 설치·레지스트리 점검(읽기 전용) |
| `gui/` | tkinter GUI (`theme`, `app`, `navigation`, `dashboard`, `backup_page`, `restore_page`, `suggest_dialog`, `edit_path_dialog`, `options_page`, `standard_page`, `about`) |
| `cli.py` | `swconfig` 명령줄 |

## CLI

```powershell
uv run swconfig                     # GUI
uv run swconfig doctor              # 설치/레지스트리 점검 (읽기 전용)
uv run swconfig options             # 시스템 옵션 83개 섹션 커버리지
uv run swconfig options --diff backups\standard          # 팀 표준과 섹션별 비교
uv run swconfig backup --label "initial setup"
uv run swconfig restore standard --dry-run               # 팀 표준으로 계획만 확인
uv run swconfig restore standard --scope options --yes   # 팀 표준의 옵션만 복원
uv run swconfig promote-standard                         # 최근 백업을 팀 표준으로 승격
uv run swconfig standard --capture                       # 현재 설정을 표준으로 저장
uv run swconfig --base D:\work\SOLIDWORKS standard       # 기준 폴더 지정
```

## 개발

```powershell
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## 다음 단계 (TODO)

- [ ] `pywin32` COM(`ISldWorks::SetUserPreference*`)으로 시스템 옵션까지 적용
- [ ] 시스템 옵션(일반/도면/스케치/성능 등) 표준 항목 확장
- [ ] 설정 동기화 파일(`.sldreg`) 가져오기/내보내기
- [ ] 백업 압축(`.zip`) 및 NAS/공유폴더 전송
