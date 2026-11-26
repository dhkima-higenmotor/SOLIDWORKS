# SOLIDWORKS

_Config for Solidworks, AutoCAD_

## 개요
* 솔리드웍스, 오토캐드 표준환경 통일
* 버전관리

## 설정
* [SOLIDWORKS 저장소 클론](clone_SOLIDWORKS.md)
* [솔리드웍스 설정](solidworks_config.md)
* [오토캐드 설정](autocad_config.md)
* [스마트캐드 설정](smartcad_config.md)
* [기타](etc.md)

## `./Solidworks` : 자동 설정 도구 (GUI)
* uv 기반 Python 프로젝트 (Python 3.12+). 팀 표준은 `backups/standard/`(git 관리) 한 곳에서 관리한다.
* **실행**: 루트의 [`swconfig.bat`](swconfig.bat) 더블클릭 (또는 `uv run swconfig`)
* GUI(tkinter/ttk)에서 다음을 수행한다.
  - **설정 백업**: 현재 PC 의 SOLIDWORKS 설정 전체를 `backups\<시각>\` 에 저장
  - **설정 복원**: 다른 PC 백업을 가져오면서 설치 경로·사용자 폴더·SOLIDWORKS 버전 차이를 자동 조정.
    복원 시 **경로를 자동 검사·수정**하고, 실행 후 다시 검증한다
  - **팀 표준**: `backups/standard/`(git 관리)를 복원 목록 맨 위에 `★ TEAM STANDARD` 로 강조 표시.
    새 PC 는 이 항목을 `Load` → `Run restore` 하면 팀 표준으로 맞춰진다
  - **시스템 옵션**: 도구 > 옵션 값 전체(80여 개 섹션 · 9,758개 값)를 백업하고, 옵션만 골라 복원
  - **여러 버전 누적 설치 대응**: 버전별 설정 트리를 모두 백업하고, 복원 시 버전을 자동 매핑
    (미설치 버전은 건너뛰고 표시). `Check Options` 화면에서 버전별 확인
  - **버전 정리(Organize)**: Dashboard 에서 남길 버전만 선택하면 나머지는 프로그램·레지스트리·
    데이터 폴더·바로가기까지 정리. C:\SOLIDWORKS Data (n) 중복 폴더도 정리
  - **More — Add Fonts**: `Fonts_TrueType\` 의 모든 폰트를 사용자 폰트 폴더
    (`%LOCALAPPDATA%\Microsoft\Windows\Fonts`)에 복사하고 현재 Windows 사용자용으로 등록.
    관리자 권한이 필요 없다
  - **More — SmartCAD**: SmartCAD 프로필 폴더와 `HKCU\Software\SOFTLOID` 설정을
    `SmartCAD\backups\<시각>\` 에 백업하고 골라서 복원. 설치/사용자/ProgramData/저장소 경로를
    이 PC에 맞게 자동 조정하며, SmartCAD 가 설치되어 있지 않으면 복원을 중단한다.
    `SmartCAD\backups\standard` 는 팀 표준으로 강조 표시
* 화면 스타일은 `GIT4SW` 프로젝트와 동일하다.

![SW Config GUI](img/swconfig_gui.png)

```powershell
swconfig.bat                        # GUI 실행
uv run swconfig doctor              # 설치·레지스트리 상태 점검 (읽기 전용)
uv run swconfig options             # 시스템 옵션 섹션/커버리지 확인
uv run swconfig backup --label "initial setup"
uv run swconfig restore standard --dry-run     # 팀 표준으로 계획 확인 (auto-fix 표시)
uv run swconfig restore standard --yes         # 팀 표준 적용 + 경로 검사
uv run swconfig promote-standard               # 최근 백업을 팀 표준으로 승격
uv run swconfig organize --keep 2026 --dry-run # 설치된 버전 정리 계획 (실행은 --yes)
uv run swconfig organize-data --dry-run       # SOLIDWORKS Data 폴더 정리 계획
uv run swconfig fonts --dry-run               # 폰트 설치 계획 (실행은 --yes)
uv run swconfig smartcad list                 # SmartCAD 설정/백업 목록
uv run swconfig smartcad backup --label "initial setup"
uv run swconfig smartcad restore standard --yes
```

자세한 구조와 복원 규칙은 [Solidworks/README.md](Solidworks/README.md) 참고.

## `./templates`
* `HIGEN_A3.slddrt` , `HIGEN_A2.slddrt`: 솔리드웍스 시트형식
* `HIGEN_A3.drwdot`, `HIGEN_A3.drwdot` : 솔리드웍스 드로잉 탬플릿
* `HIGEN_A3.prtdot`, `HIGEN_A3.prtdot` : 솔리드웍스 파트 탬플릿
* `HIGEN_A3.asmdot`, `HIGEN_A3.asmdot` : 솔리드웍스 어셈블리 탬플릿
* `HIGEN_A3.dwt`, `HIGEN_A3.dwt` : 오토캐드 탬플릿
* `HIGEN_A3.dsw`, `HIGEN_A3.dsw` : 오토캐드 표준 검사용 템플릿 파일 (도면 표준 기능에서 사용)
* `Map2AutoCAD.txt` : dwg 파일로 저장할 때 사용 가능한 매핑파일 (가급적 사용하지 않는 것을 추천)
* `HIGEN_A3_Plot_Page_Setting_in_AutoCAD.DWG` : 저장된 dwg 파일을 AutoCAD에서 열어서 플롯할 때의 페이지 셋팅

