# 워크플로 파일 수동 적용

Pickle의 GitHub 연결은 `.github/workflows/`에 **쓸 수 없습니다**(GitHub App에 `workflows`
권한이 없어 push·API 쓰기가 거부됩니다: `refusing to allow a GitHub App to create or update
workflow ... without workflows permission`). 그래서 이 저장소의 워크플로 변경은 GitHub 웹
화면에서 사람이 직접 반영합니다.

## 1. 10분 틱 워크플로 추가 (2026-12-07)

`.github/workflows/daily_report_tick.yml` 파일이 아직 없으면 아래 파일 내용을 그대로
새 파일로 만들어 주세요.

- 원본(복사용): [`docs/workflows/daily_report_tick.yml`](./daily_report_tick.yml)
- GitHub 화면: 저장소 → **Add file → Create new file** → 파일 이름에
  `.github/workflows/daily_report_tick.yml` → 내용 전체 붙여넣기 → **Commit changes**
  (main에 바로 커밋해도 됩니다)

적용 확인:

```bash
gh workflow list -R Kinam80/insight-now-app          # Daily Report Tick 이 보이면 완료
gh workflow run daily_report_tick.yml -R Kinam80/insight-now-app
```

## 2. `daily_report.yml`에 동시 실행 잠금 추가

`.github/workflows/daily_report.yml`의 `jobs:` 바로 위에 아래 6줄을 넣습니다(스케줄은
그대로). 틱과 백업 cron이 같은 회차를 동시에 만들지 않게 하는 잠금입니다.

```yaml
# 10분 틱(daily_report_tick.yml)과 같은 그룹으로 묶어, 백업 cron과 틱이 동시에
# 돌아 같은 회차를 두 번 발행하는 경쟁을 막습니다(스케줄 자체는 그대로).
concurrency:
  group: daily-report
  cancel-in-progress: false
```

새 틱 워크플로에는 이 잠금이 이미 들어 있으므로, 위 6줄이 없으면 틱끼리는 잠기지만
틱과 백업 cron 사이는 잠기지 않습니다.

## 왜 이렇게 하나

- GitHub Actions의 `schedule`은 부하가 몰리면 수 시간 늦게 실행됩니다(2026-12-06 실측:
  장전 +4h34m, 장중 +8h26m, 장마감 +9h06m). 브리핑 회차 판정·중복 가드·틱 진입점은
  모두 저장소 코드(`app/services/report_generator.py`, `scripts/run_daily_report.py`)에
  있어 Pickle이 직접 고치고 테스트할 수 있지만, 워크플로 파일 자체만은 위 이유로
  사람이 넣어야 합니다.
- 워크플로 파일을 나중에 고칠 때도 같은 제한이 적용됩니다.
