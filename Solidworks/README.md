# `Solidworks/` — SOLIDWORKS 표준 환경 자동 설정 (GUI)

[`solidworks_config.md`](../solidworks_config.md) 의 수동 설정 절차를 코드로 옮긴 도구다.
GUI(tkinter/ttk)로 **설정 백업 · 설정 복원 · 시스템 옵션 관리 · 폰트 설치 · SmartCAD 설정 관리** 를 수행한다.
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
| 📊 Dashboard | SOLIDWORKS 버전/설치 경로, 저장소, 최근 백업 요약 · **`Organize SOLIDWORKS`**: 버전별 정리 · 내용이 길면 **세로 스크롤** |
| 💾 Backup | 현재 PC 설정 전체를 `backups\<시각>\` 에 저장 (`Create backup now`) |
| ♻️ Restore | 백업 선택(`Load`) → **경로 자동 조정 확인**(`Path Adjustment`) → 미리보기 → 실행(`Run restore`, 적용 전 자동 백업). 누락 경로는 자동 탐색·수정하고, 실행 후 경로를 다시 검사한다 |
| ⚙️ Check Options | **읽기 전용** 점검 화면: 시스템 옵션 섹션 커버리지(포함/제외), 버전별 현황, 섹션별 백업 대비 상태(`Verify against backup`). 백업·복원은 Backup/Restore 화면에서 수행 |
| 🧩 More → Add Fonts | `Fonts_TrueType\` 의 모든 폰트를 사용자 폰트 폴더에 복사하고 현재 사용자용으로 등록 (관리자 권한 불필요) |
| 🧩 More → SmartCAD | SmartCAD 프로필 폴더 + `HKCU\Software\SOFTLOID` 설정 백업/복원, `SmartCAD\backups\standard` 팀 표준 강조 |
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

> 예전에 만든 백업에는 참고용 `standard.toml` 사본이 들어 있을 수 있다(현재는 생성하지 않음).

**새 PC 에서 팀 표준 적용**

1. SOLIDWORKS 설치 후 저장소를 클론
2. `swconfig.bat` 실행 → `Restore` 화면
3. `Select Backup` 에서 맨 위 `★ TEAM STANDARD — …` 선택 (선택하면 옆에 `★ TEAM STANDARD` 배지)
4. `Load` → 미리보기 확인 → `Run restore` (경로는 자동 검사·수정됨)

**팀 표준 갱신**

```powershell
uv run swconfig promote-standard                    # 가장 최근 백업을 팀 표준으로 승격
uv run swconfig promote-standard backups\20261126-170316
git add backups/standard && git commit -m "Update team standard"
```

GUI 에서는 `Backup` 화면 → 기준 백업 선택 → `Set as team standard`.
팀 표준은 삭제할 수 없고 **교체만** 가능하다.

## 설치된 버전 정리 (Organize SOLIDWORKS)

Dashboard 의 `Organize SOLIDWORKS` 카드는 이 PC 에 있는 SOLIDWORKS 버전을 **모두** 찾아
표로 보여준다(정상 설치 + 이전 제거 후 남은 흔적). 남길 버전만 `☑` 로 두고 `Organize…` 를
누르면 나머지는 다음 항목까지 정리된다.

| 대상 | 내용 |
| --- | --- |
| 프로그램 | MSI 제품을 `msiexec /x … /qn` 으로 제거 (관리자 권한, UAC 1회) |
| 레지스트리 | `HKCU\Software\SolidWorks\SOLIDWORKS <연도>`, `HKLM\SOFTWARE\SolidWorks\SOLIDWORKS <연도>` |
| 데이터 | `C:\ProgramData\SolidWorks\*<연도>*`, `%APPDATA%`·`%LOCALAPPDATA%\SolidWorks\*<연도>*` |
| 바로가기 | 시작 메뉴의 `SOLIDWORKS <연도>`, `SOLIDWORKS 도구 <연도>` 그룹 |
| 프로그램 폴더 | 설치 폴더(다른 버전과 공유하지 않을 때만), 비게 된 `SOLIDWORKS Corp` 폴더 |

안전 장치

* 실행 전 **확인 대화상자**로 삭제 목록을 보여주고, `REMOVE` 입력을 한 번 더 요구
* 실행 전 현재 설정을 **자동 백업**(`backups\<시각>\`, 라벨 `Before organize: …`)
* SOLIDWORKS 가 실행 중이면 중단
* 다른 버전과 **공유하는 설치 폴더**는 지우지 않고 경고만 표시
* 삭제 후 다시 검색해 **남은 흔적을 보고**(`still present: …`)
* 남길 버전이 하나도 없으면 경고 후 진행

```powershell
uv run swconfig organize --keep 2026 --dry-run   # 삭제 목록만 확인
uv run swconfig organize --keep 2026 --yes       # 실제 정리 (관리자 권한 필요)
```

### SOLIDWORKS Data 경로 정리

SOLIDWORKS 를 다시 설치하면 Toolbox/Hole Wizard 데이터 폴더가
`C:\SOLIDWORKS Data (1)`, `(2)` … 로 누적된다(폴더당 약 500MB). `Organize SOLIDWORKS Data path`
버튼은 **남은 SOLIDWORKS 버전이 하나일 때만 활성화**되며, 누르면 다음을 한 번에 수행한다.

1. 현재 SOLIDWORKS 가 실제로 쓰는 폴더를 `General\Toolbox Data Location` 설정에서 확인
2. `C:\SOLIDWORKS Data` 가 있지만 사용 중이 아니면 먼저 삭제
3. 사용 중인 폴더를 `C:\SOLIDWORKS Data` 로 이름 변경
4. 설정(`HKCU`/`HKLM\…\SOLIDWORKS <연도>\General\Toolbox Data Location`)을 새 경로로 수정
5. 나머지 `C:\SOLIDWORKS Data (n)` 폴더 삭제
6. `C:\SOLIDWORKS Data (1)` ~ `(9)` 를 **정션(디렉터리 링크)** 으로 생성해 모두
   `C:\SOLIDWORKS Data` 를 가리키게 함 (예전 모델·설정이 몇 번 경로를 참조해도 같은 데이터를 보도록)

> 링크는 Windows **정션(junction)** 을 사용한다. 심볼릭 링크와 달리 관리자 권한·개발자 모드
> 없이 동작하고, 응용 프로그램은 일반 폴더처럼 인식한다.

안전 장치

* SOLIDWORKS 가 실행 중이면 중단
* 실제 데이터 폴더(`lang`, `browser` 포함)만 삭제하고, 다른 폴더는 경고 후 유지
* `(1)`~`(9)` 자리에 이미 **다른 폴더**가 있으면 지우지 않고 건너뛴다(경고 표시)
* 실행 전 설정 자동 백업, 실행 후 설정 경로·폴더·링크를 다시 확인

```powershell
uv run swconfig organize-data --dry-run   # 이동/삭제 목록만 확인
uv run swconfig organize-data --yes       # 실제 정리 (관리자 권한 필요)
```

## More — 추가 도구

사이드바의 `More` 카테고리 아래에 SOLIDWORKS 설정과 직접 관련 없는 도구를 모아 둔다.

### Add Fonts — 저장소 폰트 설치

`Fonts_TrueType\` 의 폰트(현재 31개, 약 138MB)를 **현재 Windows 사용자**의 폰트 폴더에
복사하고 등록한다. 관리자 권한이 없어도 되고, 다른 사용자의 폰트 목록은 건드리지 않는다.

| 단계 | 내용 |
| --- | --- |
| 복사 | `%UserProfile%\AppData\Local\Microsoft\Windows\Fonts` (= `%LOCALAPPDATA%\Microsoft\Windows\Fonts`) |
| 등록 | `HKCU\Software\Microsoft\Windows NT\CurrentVersion\Fonts` 에 표시 이름 + 파일 전체 경로 추가 |
| 즉시 적용 | `AddFontResourceW` + `WM_FONTCHANGE` 브로드캐스트. SOLIDWORKS 는 재시작 후 목록에 반영 |
| 중복 방지 | 같은 내용의 파일이 다른 이름으로 이미 있으면 복사 생략, 같은 폰트 패밀리가 이미 설치되어 있으면 등록 생략, 이름이 겹치면 `_1` 접미사 |

* `Fonts_TrueType` 폴더에 폰트를 추가하면 다음 `Refresh` / `Add fonts` 때 함께 설치된다.
* TTF·OTF·TTC 를 지원하며, 폰트 이름은 `name` 테이블에서 읽는다(파싱 실패 시 파일명 사용).
* 화면에서 폰트별 `Add`/`Installed` 와 `Windows`(`To register`/`Registered`/`Already installed`) 상태를 미리 확인할 수 있다.

```powershell
uv run swconfig fonts --dry-run             # 계획만 표시
uv run swconfig fonts --yes                 # 복사 + 사용자 등록
uv run swconfig fonts --no-register --yes   # 복사만 (등록 안 함)
```

### SmartCAD — 설정 백업 / 복원

SmartCAD(SOFTLOID) 사용자 설정은 두 곳에 있다.

| 위치 | 내용 |
| --- | --- |
| `%APPDATA%\SOFTLOID\SmartCAD <버전> <에디션>` | CUI 메뉴, 프로파일(xml), 템플릿, 색상, 맞춤법 사전, 카탈로그 |
| `HKCU\Software\SOFTLOID\SmartCAD <버전> <에디션>` | 도구 > 옵션 전체 값, 대화상자 상태, 최근 파일 목록 |

`Create backup now` 는 두 트리를 `SmartCAD\backups\<시각>\` 에 저장한다.

```
SmartCAD/backups/20261126-231500/
    manifest.json    만든 시각/이름/PC/제품/버전/통계 + environment/products/install 정보
    registry.json    HKCU\Software\SOFTLOID\SmartCAD ... 트리 (타입 보존)
    files/           %APPDATA%\SOFTLOID\SmartCAD ... 의 파일 사본
```

* 백업에는 프로필 파일과 함께 **HKCU 설정 트리 전체**(현재 1,890개 값), **HKLM 설치 정보**
  (`InstallDir` 등), 백업 PC의 사용자/AppData/ProgramData/설치/저장소 경로, 설치된 모든
  SmartCAD 버전의 폴더 목록이 기록된다. 목록의 `Values` 열에서 레지스트리 값 개수를 확인할 수 있다.
  HKLM 정보는 설치 경로 파악·비교용으로만 쓰고, 복원할 때 HKLM 을 덮어쓰지 않는다.
* SmartCAD 자체의 자동 백업 폴더(`Backup\`)와 `%LOCALAPPDATA%\...\GraphicsCache` 는 제외한다.
  `%PROGRAMDATA%\SOFTLOID\...\Textures` 같은 설치 리소스도 백업 대상이 아니다.
* **SmartCAD 가 설치되어 있지 않으면 복원을 시작하지 않고 팝업으로 알린 뒤 중단한다.**
* 복원은 이 PC에서 감지한 설치 폴더·사용자 폴더·레지스트리 키를 기준으로 저장된 경로를
  자동 변환한다.

| 저장된 경로 | 복원 시 적용되는 경로 |
| --- | --- |
| 사용자 폴더 `C:\Users\<old user>` | 현재 사용자 폴더 |
| `AppData\Roaming`, `AppData\Local` | 현재 사용자 폴더 기준 |
| `C:\ProgramData\SOFTLOID\<old user>` | `C:\ProgramData\SOFTLOID\<current user>` (ProgramData 루트 포함) |
| 설치 폴더 `...\SOFTLOID\SmartCAD <old version> <edition>` | 이 PC의 설치 폴더 (`HKLM\...\InstallDir` 또는 Program Files 검색) |
| 저장소 `D:\github\SOLIDWORKS` | 이 저장소의 현재 위치 (`RepoLayout.root`) |
| `<user>\github\SOLIDWORKS` (예전 클론) | 이 저장소의 현재 위치 |
| `...\SOFTLOID\SmartCAD <old version> <edition>` | 현재 제품의 Roaming/Local/ProgramData 폴더 |
| 레지스트리 키 `HKCU\Software\SOFTLOID\SmartCAD <old version>` | 현재 제품의 레지스트리 키 |

* 문자열 레지스트리 값(`REG_SZ`, `REG_EXPAND_SZ`, `REG_MULTI_SZ`)과 XML/CUI/ATC/PGP 같은
  텍스트 설정 파일 안의 경로도 같은 규칙으로 바꾼다. 바이너리 템플릿·색상 파일은 건드리지 않는다.
* 백업이 다른 버전·에디션(예: 2025 Standard)이면 현재 제품(예: 2026 Professional)의 경로와
  레지스트리 키로 이름을 바꿔 적용한다.
* 복원 전에 현재 설정을 `Before restore` 라벨로 자동 백업한다.
* SmartCAD 가 실행 중이면 복원을 중단한다(파일 잠금 방지). 복원 후 SmartCAD 를 다시 시작한다.

#### SmartCAD 팀 표준 (`SmartCAD/backups/standard/`)

`standard` 이름의 백업은 **팀 표준**으로 강조 표시되고 목록 맨 위에 고정된다.
`.gitignore` 는 `SmartCAD/backups/*` 를 제외하되 `SmartCAD/backups/standard/` 만 git 에 포함한다.

1. 기준 백업을 선택
2. `Set as team standard` → `SmartCAD\backups\standard` 로 복사
3. `git add SmartCAD/backups/standard && git commit`

팀 표준은 삭제할 수 없고 **교체만** 가능하다. 새 PC 는 `Restore selected` 로 이 항목을 적용한다.

```powershell
uv run swconfig smartcad list                       # 현재 설정 + 백업 목록
uv run swconfig smartcad backup --label "initial setup"
uv run swconfig smartcad restore standard --dry-run # 계획만 확인
uv run swconfig smartcad restore standard --yes
uv run swconfig smartcad promote-standard           # 가장 최근 백업을 팀 표준으로
```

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
  `Check Options` 화면의 `Verify against backup` 로 섹션별 일치/차이를 눈으로 확인할 수 있다.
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

![Edit target path](../img/swconfig_editpath.png)

### 경로 자동 검사·수정 (기본 동작)

복원 계획을 만들 때 **경로 값을 검사하고, 이 PC 에 없는 폴더는 자동으로 찾아 고친다.**
별도 화면을 열 필요 없이 `Load` 만 누르면 된다.

| 단계 | 내용 |
| --- | --- |
| 검사 | 값의 `;` 목록을 구성 요소별로 확인해 절대 경로인데 존재하지 않는 항목을 찾는다 |
| 자동 수정 | 그 폴더와 같은 이름(끝 2~1개 세그먼트)의 폴더를 이 PC 에서 검색해 대체한다. 다른 드라이브의 동일 경로도 인식 |
| 기록 | 수정 내역은 계획의 `Auto-fixed N` 과 미리보기 `[Auto-fixed]` 목록에 남는다 |
| 제외 | 파일 경로(`*.prtdot`, `*.txt` 등)는 추측하지 않는다. `%ProgramData%`·`CURRENT_USER` 같은 플레이스홀더도 건드리지 않는다 |
| 끄기 | GUI 의 `Auto-fix missing paths` 체크 해제, CLI `--no-fix-paths` |
| 실행 후 검사 | 복원이 끝나면 적용된 값을 다시 확인해 **남은 누락 경로를 경고**한다 (`Path check`) |

```powershell
uv run swconfig restore standard --dry-run      # 계획에 [auto-fix] 항목 표시
uv run swconfig restore standard --no-fix-paths --dry-run
```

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

## 여러 버전이 누적 설치된 PC

SOLIDWORKS 는 버전마다 설정 트리를 따로 만든다
(`HKCU\...\SOLIDWORKS 2024`, `2025`, `2026`). 정리 없이 여러 버전이 쌓여 있어도
다음과 같이 동작한다.

| 동작 | 내용 |
| --- | --- |
| 백업 | `Software\SolidWorks` 전체를 덤프하므로 **모든 버전 트리가 한 번에** 저장된다. `manifest.json` 의 `options.by_version` 에 버전별 섹션/값 수가 기록된다 |
| 복원 | 최신 버전 → 이 PC 의 최신 버전, 나머지 버전 → **같은 버전이 설치되어 있을 때만** 같은 버전으로. 설치되어 있지 않으면 건너뛰고 `Skipped …` 로 표시(유령 키를 만들지 않음) |
| 옵션 범위 복원 | `--scope options` 가 **설치된 모든 버전 트리**를 포함한다 (이전에는 최신 버전만 포함) |
| Check Options 화면 | `Version:` 콤보박스로 버전별 섹션/값을 확인하고, 선택한 버전 기준으로 백업과 비교 |
| 점검 | `doctor` 의 `Installed versions` 행에 HKCU 설정 트리 / HKLM 설치 버전을 함께 표시 |
| CLI | `swconfig options --all` 로 버전별 요약 |

예시 — 백업에 2025·2026 이 있고 이 PC 에는 2026 만 설치된 경우:

```
version_map = {2026: 2026, 2025: None}
Skipped 1 version(s)  |  SOLIDWORKS 2025: not installed on this PC
```

예시 — 백업은 2026 만, 이 PC 는 2025 만 설치된 경우:

```
version_map = {2026: 2025}   ->  SOLIDWORKS 2026 설정을 2025 트리로 옮겨 적용
```

제약

* 대상 PC 에 최신 버전 트리 하나만 있으면 **최신 버전 설정이 우선**한다
  (같은 트리에 두 버전을 합치지는 않는다).
* 값 안의 `...\SOLIDWORKS 2025\...` 같은 경로는 그 버전이 유지될 때 그대로 둔다.
* 애드인(CAM/Visualize 등)의 버전별 데이터는 각 제품 저장소에 있으므로 대상이 아니다.

## 모듈 구조

| 경로 | 역할 |
| --- | --- |
| `paths.py` | 저장소 루트 탐색, 자산 경로 |
| `environment.py` | 이 PC 환경 스냅샷(경로 재매핑 기준) |
| `registry.py` | 레지스트리 읽기/쓰기, 타입 보존 덤프 |
| `options.py` | 시스템 옵션 섹션 카탈로그·커버리지·섹션별 비교 |
| `backup.py` | 백업 생성/목록/삭제, 휘발성 키 제외 |
| `remap.py` | 경로 재매핑 규칙과 문자열 재작성 |
| `suggest.py` | 누락/미해결 경로를 이 PC 에서 검색해 대체 경로 후보 제안·자동 수정 |
| `restore.py` | 복원 계획(plan) 생성 / 실행 (`scope=all|options`, `fix_paths`) |
| `doctor.py` | 설치·레지스트리 점검(읽기 전용) |
| `fonts.py` | 폰트 스캔·이름 파싱, 사용자 폰트 폴더 복사·등록 |
| `smartcad.py` | SmartCAD 프로필·레지스트리 백업/복원, 설치 감지·경로 자동 조정, `standard` 팀 표준 |
| `formatting.py` | 바이트 크기 표시 (GUI/CLI 공용) |
| `gui/` | tkinter GUI (`theme`, `app`, `navigation`, `dashboard`, `backup_page`, `restore_page`, `suggest_dialog`, `edit_path_dialog`, `options_page`, `fonts_page`, `smartcad_page`, `about`) |
| `cli.py` | `swconfig` 명령줄 |

## CLI

```powershell
uv run swconfig                     # GUI
uv run swconfig doctor              # 설치/레지스트리 점검 (읽기 전용)
uv run swconfig options             # 시스템 옵션 섹션 커버리지
uv run swconfig options --diff backups\standard          # 팀 표준과 섹션별 비교
uv run swconfig options --all       # 설치된 모든 버전 요약
uv run swconfig backup --label "initial setup"
uv run swconfig restore standard --dry-run               # 팀 표준으로 계획만 확인
uv run swconfig restore standard --yes                   # 팀 표준 적용 (경로 자동 검사·수정)
uv run swconfig restore standard --scope options --yes   # 옵션만 복원
uv run swconfig restore standard --no-fix-paths --dry-run  # 자동 수정 없이 계획 확인
uv run swconfig promote-standard                         # 최근 백업을 팀 표준으로 승격
uv run swconfig organize --keep 2026 --dry-run          # 설치된 버전 정리 계획
uv run swconfig organize-data --dry-run                  # SOLIDWORKS Data 폴더 정리 계획
uv run swconfig fonts --dry-run                          # 폰트 설치 계획
uv run swconfig fonts --yes                              # 사용자 폰트로 등록 (관리자 권한 불필요)
uv run swconfig smartcad list                            # SmartCAD 설정 + 백업 목록
uv run swconfig smartcad backup --label "initial setup"
uv run swconfig smartcad restore standard --dry-run      # 팀 표준 복원 계획
uv run swconfig smartcad restore standard --yes
uv run swconfig smartcad promote-standard                # 최근 백업을 팀 표준으로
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
