# 스마트트캐드 환경설정 순서

## 설치후 셋팅

### 간단히 하려면, “프로파일“ 탭에서 “가져오기“ 버튼을 눌러서 

### 간단한 방법
* [설정파일](SmartCAD/dhkma.arg)을 다운로드
* 도구 > 옵션 > 프로파일 > 가져오기
* `D:\github\SOLIDWORKS\SmartCAD\dhkma.arg` 선택

### 수동으로 직접 셋팅하는 방법
* 도구 > 옵션
* “파일“ 탭에서
* 도면 파일 위치 : D:\
* 작업 지원 파일 검색 경로 > 글꼴 : `D:\github\SOLIDWORKS\Fonts_AutoCAD` `D:\github\SOLIDWORKS\Fonts_TrueType` 추가
* 탬플릿 경로 > 도면 탬플릿 파일 위치
* `D:\github\SOLIDWORKS\templates` 추가
* `탬플릿` = HIGEN_A3.dwt
* `대체 글꼴 파일` = ARIALUNI.TTF
* 탬플릿 경로 > 시트 세트 탬플릿 : `D:\github\SOLIDWORKS\templates` 추가
* “열기 및 저장“ 탭에서
* 파일 저장 > 다른 이름으로 저장 : `AutoCAD 20134/LT2013 DXF (dxf)` 로 셋팅할 것을 권장함
* “플롯 및 게시“ 탭에서
* 기본 출력 장치 : `Microsoft Print to PDF` 로 셋팅할 것을 권장함
* `GDI 플로터 드라이버 사용` 체크 권장함

## 시스템 변수 관리자
* 도구 > 시스템 변수 관리자
* `SELECTIONPREVIEW` = 0
* `DYNMODE` = 0
