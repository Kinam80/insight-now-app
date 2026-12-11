"""테스트 공용 환경: 메모리 Supabase를 앱 모듈에 연결합니다.

pytest가 여러 테스트 파일을 한 프로세스에서 실행하므로, 모든 테스트가 같은
인메모리 저장소를 보도록 이 모듈에서 한 번만 패치합니다.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")
os.environ.setdefault("JWT_SECRET", "insight-now-test-secret")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.core import auth as auth_module  # noqa: E402
from app.routers import admin as admin_module  # noqa: E402
from app.routers import chat  # noqa: E402
from app.routers import payments as payments_module  # noqa: E402
from app.services import (  # noqa: E402
    arena,
    blackjack,
    chips,
    entitlements,
    giftcard_provider,
    gov_report_service,
    highlow,
    honor,
    leaderboard,
    point_pass,
    points,
    rewards,
)
from app.tests.fake_supabase import FakeSupabase  # noqa: E402

DB = FakeSupabase()
chat.supabase = DB
points.supabase = DB
chips.supabase = DB
honor.supabase = DB
rewards.supabase = DB
leaderboard.supabase = DB
arena.supabase = DB
entitlements.supabase = DB
auth_module.supabase = DB
admin_module.supabase = DB
payments_module.supabase = DB
# 포인트 월 패스·정부 보고서도 같은 메모리 저장소를 봐야 합니다(안 하면 실제
# Supabase 주소로 요청해 테스트가 느려지거나 멈춤).
point_pass.supabase = DB
gov_report_service.supabase = DB


def reset() -> None:
    DB.reset()
    points.reset_runtime_state()
    chips.reset_runtime_state()
    honor.reset_runtime_state()
    rewards.reset_runtime_state()
    leaderboard.reset_runtime_state()
    blackjack.reset_sessions()
    highlow.reset_sessions()
    arena.reset_runtime_state()
    giftcard_provider.reset_cache()
    gov_report_service.reset_column_probe()
    auth_module.reset_token_cache()
