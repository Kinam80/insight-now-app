# 웹 미리보기 자동 배포 (Flutter Web → GitHub Pages)

형님(공동 작업자)이 APK를 빌드·설치하지 않고도 `main`에 머지된 최신 앱 화면을 브라우저에서
볼 수 있게 하는 설정입니다.

- 주소(설정 완료 후): <https://kinam80.github.io/insight-now-app/>
- 빌드 대상: `insight_now_app/` (Flutter 앱)
- 트리거: `main` 푸시 중 `insight_now_app/**` 또는 이 워크플로 파일이 바뀐 경우 + 수동 실행(`workflow_dispatch`)

## 지금 상태 (2026-12-09 — 가동 중)

- 라이브: <https://kinam80.github.io/insight-now-app/> (HTTP 200)
- 첫 배포: 커밋 `4948bb68` → [Actions 실행 48203510111](https://github.com/Kinam80/insight-now-app/actions/runs/48203510111) 빌드·배포 모두 성공
- Pages 설정: **Source = GitHub Actions**, HTTPS 적용
- 검증: `flutter analyze` 0건, `flutter test` 149개 통과(PR #94),
  `flutter build web --release --base-href /insight-now-app/` 성공,
  390px 브라우저에서 홈(지수)·뉴스·게임·머니톡·ETF 렌더링과 `api.hancum.com` 데이터 로딩 확인
  (pageerror 0건, 실패 요청 0건).

### 한 번만 하면 됐던 설정 (완료)

Pickle의 GitHub 앱에는 `workflows` 쓰기 권한과 Pages 관리 권한이 없어(HTTP 403) 아래 두 가지를
사용자가 직접 했습니다. 워크플로 파일은 이 폴더의 `deploy-web.yml`과 같은 내용입니다.

1. `.github/workflows/deploy-web.yml` 추가 (커밋 `4948bb68`)
2. <https://github.com/Kinam80/insight-now-app/settings/pages> → Source = **GitHub Actions**

이제 `main`에 머지될 때마다 자동으로 빌드·배포됩니다. 바로 한 번 돌려보려면
Actions 탭에서 **Deploy Flutter Web → Run workflow**.

## 웹에서 동작하는 범위

- 동작: 뉴스·지수·ETF·머니톡·내 정보, Supabase 로그인/회원가입, 서버 1순위(`api.hancum.com`) 연동,
  게임 BGM·효과음, 아레나·미니게임 화면.
- 제한: 보상형·전면 광고는 Android/iOS 전용이라 웹에서는 "지금은 광고를 불러올 수 없습니다"로
  안내됩니다. 토스 결제도 앱 전용입니다.
- 2026-12-11 2단계 이후: 홈의 **머니 포인트 모으기** 카드에서 **출석 체크(하루 10P)** 와
  **포인트 월 패스(500P/30일, 포인트 차감)** 를 웹에서도 그대로 시험할 수 있습니다
  (광고 적립만 앱 전용).
