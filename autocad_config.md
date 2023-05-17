# 오토캐드 환경설정 순서

## 옵션 설정

* 상단 메뉴에서 `도구-옵션` 선택

### 템플릿 설정
* `파일` 탭에 들어감
* `템플릿 설정` 카테고리에 들어감
* `도면 템플릿 파일 위치` : `D:\github\SOLIDWORKS\templates`
* `시트 세트 템플릿 파일 위치` : `D:\github\SOLIDWORKS\templates`
* `빠른 새도면의 기본 템플릿 파일 이름` : `D:\github\SOLIDWORKS\templates\higen_a3.dwt`

### 기본 저장 포멧 설정
* `열기 및 저장` 탭에 들어감
* `다른 이름으로 저장` : `AutoCAD 2000/LT2000 DXF (*.dxf)`

## 추가 폰트 설치
* `D:\github\SOLIDWORKS\Fonts_AutoCAD` 폴더의 모든 파일을,
* `C:\Program Files\Autodesk\AutoCAD 2014\Fonts` 폴더 안에 덮어쓰면 됨
* 관리자 권한 필요시 OK


## 약간의 추가 성능향상을 위한 세부 조정

* ref : https://www.thesourcecad.com/speed-up-and-fix-slow-autocad/

* `3DCONFIG` 명령 : **하드웨어 및 성능조정** 카테고리에서 `수동조정` 버튼 선택후, 불필요한 옵션을 끄거나 완화
* `SELECTIONPREVIEW` 명령 : 값을 `0`으로 바꿔서 비활성화 (마우스가 올라간 위치의 선분이 하이라이트 표시되는 기능을 끔)
* `DYNMODE` 명령 : 값을 `0`으로 바꿔서 비활성화 (값 입력시 마우스 위치에서 입력칸이 생기는 기능을 끔)
