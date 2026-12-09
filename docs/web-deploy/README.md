# 웹 미리보기 자동 배포 (Flutter Web → GitHub Pages)

형님(공동 작업자)이 APK를 빌드·설치하지 않고도 `main`에 머지된 최신 앱 화면을 브라우저에서
볼 수 있게 하는 설정입니다.

- 주소(설정 완료 후): <https://kinam80.github.io/insight-now-app/>
- 빌드 대상: `insight_now_app/` (Flutter 앱)
- 트리거: `main` 푸시 중 `insight_now_app/**` 또는 이 워크플로 파일이 바뀐 경우 + 수동 실행(`workflow_dispatch`)

## 지금 상태 (2026-12-09)

- 코드 쪽 웹 호환성 작업은 끝났습니다 — `flutter analyze` 0건, `flutter test` 149개 통과,
  `flutter build web --release --base-href /insight-now-app/` 성공, 390px 브라우저 렌더링·API 로딩 확인.
- 남은 것은 **딱 두 가지 수동 설정**입니다. Pickle의 GitHub 앱 권한으로는
  `.github/workflows/` 파일 쓰기와 Pages 켜기가 막혀 있습니다(HTTP 403).

### 1) 워크플로 파일 추가 (1회)

이 폴더의 `deploy-web.yml` 내용을 `.github/workflows/deploy-web.yml`로 넣습니다.

- GitHub 화면에서 새 파일: <https://github.com/Kinam80/insight-now-app/new/main?filename=.github/workflows/deploy-web.yml>
- 위 주소로 열고, 이 폴더의 `deploy-web.yml` 내용을 붙여 넣은 뒤 **Commit changes**.

### 2) Pages 켜기 (1회)

<https://github.com/Kinam80/insight-now-app/settings/pages> → **Build and deployment → Source**를
**GitHub Actions**로 선택하고 저장합니다.

두 가지가 끝나면 다음 `main` 푸시부터 자동으로 빌드·배포되고, Actions 탭에서
"Deploy Flutter Web"을 눌러 바로 한 번 돌려볼 수도 있습니다.

## 웹에서 동작하는 범위

- 동작: 뉴스·지수·ETF·머니톡·내 정보, Supabase 로그인/회원가입, 서버 1순위(`api.hancum.com`) 연동,
  게임 BGM·효과음, 아레나·미니게임 화면.
- 제한: 보상형·전면 광고는 Android/iOS 전용이라 웹에서는 "지금은 광고를 불러올 수 없습니다"로
  안내되고 포인트 적립은 되지 않습니다. 토스 결제도 앱 전용입니다.
