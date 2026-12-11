#!/usr/bin/env python3
"""화면 인벤토리 검사 — Flutter SDK 없이 `insight_now_app/lib` 소스만 읽습니다.

왜 필요한가
-----------
화면을 쪼개거나(위젯 추출) 탭 순서를 바꾸면 **기존 관리 버튼이 조용히 사라집니다.**
앱은 정상 빌드·정상 렌더라 눌러 보기 전에는 아무도 모릅니다(2026-12-11 실수).
이 스크립트는 `docs/MISTAKES.md` 규칙 1의 인벤토리를 코드에서 직접 확인합니다.

무엇을 보나
-----------
1. 화면별 필수 요소(버튼 라벨·탭 이름·Key·위젯 이름)가 소스에 있는지
2. 위치가 바뀌는 요소(예: 포인트 카드)는 **여러 후보 파일 중 하나**에 있으면 통과
3. 하단 내비게이션·kIsWeb 가드·서버 1순위/2순위 정의 같은 공통 규칙
4. 같은 Key를 한 파일에서 두 번 쓰는지(Flutter 런타임 예외 원인) — 경고/옵션에 따라 실패

동작 방식
---------
Dart 소스에서 **주석을 먼저 제거한 뒤** 문자열을 찾습니다. 주석에만 남은 버튼은
통과하지 못합니다. 문자열 안의 `//`(예: `https://`)는 주석으로 오인하지 않습니다.

사용 예
-------
    python3 scripts/check_ui_inventory.py                # 기본(필수 요소만 실패 처리)
    python3 scripts/check_ui_inventory.py --strict-keys   # Key 부여까지 강제
    python3 scripts/check_ui_inventory.py --list          # 인벤토리 표만 출력
    python3 scripts/check_ui_inventory.py --json          # 기계 판독용
    python3 scripts/check_ui_inventory.py --root path/to/repo

종료 코드
  0  통과
  1  필수 요소 누락(또는 --strict-keys에서 Key 누락)
  2  실행 오류(경로 없음 등)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Iterable, Sequence

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LIB = os.path.join("insight_now_app", "lib")

#: 검사 스펙의 파일 경로는 `insight_now_app/lib/` 기준 상대 경로입니다.
#: 위치가 바뀌는 요소는 후보를 여러 개 적습니다(그중 하나에 있으면 통과).


@dataclass(frozen=True)
class Requirement:
    """화면 하나(또는 공통 규칙 하나)의 필수 요소 묶음."""

    screen: str
    why: str
    files: Sequence[str]
    #: 모두 있어야 하는 문자열(또는 `re:` 접두사 정규식).
    must_have: Sequence[str] = ()
    #: 묶음마다 **하나 이상** 있으면 되는 문자열 목록.
    any_of: Sequence[Sequence[str]] = ()
    #: 있으면 좋은 Key(기본은 경고, --strict-keys에서 실패).
    keys: Sequence[str] = ()
    optional: bool = False

    def resolved_files(self, lib_dir: str) -> list[str]:
        found: list[str] = []
        for pattern in self.files:
            found.extend(_glob(lib_dir, pattern))
        # 순서를 유지하며 중복 제거
        unique: list[str] = []
        for path in found:
            if path not in unique:
                unique.append(path)
        return unique


REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        screen="하단 내비게이션",
        why="탭이 사라지면 앱의 모든 진입점이 끊깁니다. 가운데 게임 버튼은 Key로 고정합니다.",
        files=("navigation.dart",),
        must_have=(
            "'지수'",
            "'뉴스'",
            "'머니톡'",
            "'ETF'",
            "'내 정보'",
            "'게임'",
            "nav-game-center",
            "Key('nav-$index')",
            "MarketIndexTab",
            "NewsTab",
            "GamesTab",
            "CommunityTab",
            "EtfTab",
            "MyPageScreen",
        ),
        keys=("nav-game-center",),
    ),
    Requirement(
        screen="홈(지수) 탭 · 서브탭",
        why="홈의 세 서브탭(일일 레포트·기초 지식·정부 보고서)은 앱의 핵심 콘텐츠 입구입니다.",
        files=("tabs/market_index_tab.dart",),
        must_have=(
            "'일일 레포트'",
            "'기초 지식'",
            "'정부 보고서'",
            "'일일 브리핑'",
            "TabBar",
            "TabBarView",
        ),
        keys=(
            "home-subtab-report",
            "home-subtab-knowledge",
            "home-subtab-gov",
        ),
    ),
    Requirement(
        screen="홈(지수) 탭 · 상단 블록",
        why="지수·코인·게임 바로가기·금융 캘린더는 홈 첫 화면의 고정 요소입니다.",
        files=("tabs/market_index_tab.dart",),
        must_have=(
            "_homeHeader",
            "'게임 아케이드'",
            "'주요 지수'",
            "home-game-shortcut",
        ),
        keys=("home-game-shortcut",),
    ),
    Requirement(
        screen="기초 지식",
        why="용어 사전이 비면 '공부할 게 없다'는 요구가 되살아납니다. 항목 수를 함께 셉니다.",
        files=("tabs/market_index_tab.dart", "data/knowledge_items.dart", "widgets/knowledge_sheet.dart"),
        must_have=(
            "_knowledgeItems",
            "'definition'",
            "'formula'",
            "'tip'",
        ),
    ),
    Requirement(
        screen="정부 보고서 탭",
        why="수집이 멈추거나 새로고침·재시도가 사라지면 정부 보고서 화면이 빈 채로 남습니다.",
        files=("tabs/gov_stats_tab.dart",),
        must_have=(
            "'정부 경제 정밀분석'",
            "'새로고침'",
            "'다시 시도'",
            "'공식 경제동향",
        ),
        keys=("gov-refresh-button", "gov-retry-button"),
    ),
    Requirement(
        screen="일일 레포트 상세",
        why="잠금 해제(포인트 열기) 버튼이 사라지면 유료 브리핑을 아무도 열 수 없습니다.",
        files=("screens/detail_screen.dart", "widgets/briefing_lock_card.dart"),
        must_have=(
            "'다시 시도'",
            "BriefingBody",
            "잠긴 콘텐츠",
        ),
        any_of=(
            ("'포인트로 지금 열기'", "'${pointCost}P로 지금 열기'"),
        ),
        keys=("briefing-unlock-button",),
    ),
    Requirement(
        screen="머니톡",
        why="포인트 적립·기프티콘·라운지는 머니톡의 핵심 동작입니다(포인트 카드는 홈으로 옮겨도 적립 수단은 앱 어디엔가 남아야 함).",
        files=("tabs/community_tab.dart", "widgets/point_earn_card.dart"),
        must_have=(
            "'기프티콘'",
        ),
        any_of=(
            ("광고를 불러올 수 없습니다", "광고 보고", "rewarded_ad", "home-reward-ad-button"),
            ("출석", "checkin", "home-checkin-button"),
            ("라운지", "lounge"),
        ),
        keys=("home-checkin-button", "home-reward-ad-button"),
    ),
    Requirement(
        screen="홈 · 포인트 적립 카드",
        why="출석·광고·월 패스는 홈 카드 하나에서 동작해야 합니다(웹은 출석, 앱은 광고까지).",
        files=("widgets/point_earn_card.dart", "tabs/market_index_tab.dart"),
        must_have=(
            "'머니 포인트 모으기'",
            "'출석 체크",
            "'포인트 월 패스'",
            "communityCheckinEndpoint",
            "pointPassEndpoint",
            "AdService.enabled",
        ),
        keys=(
            "home-checkin-button",
            "home-reward-ad-button",
            "home-point-pass-button",
        ),
    ),
    Requirement(
        screen="일일 레포트 목록",
        why="날짜 그룹·회차 필터·더보기가 사라지면 레포트가 한 덩어리로만 보입니다.",
        files=("tabs/market_index_tab.dart",),
        must_have=(
            "_buildDayHeader",
            "_buildRoundFilter",
            "report-filter-",
            "report-load-more-button",
            "'더보기",
            "약 $readMinutes분",
        ),
        keys=("report-load-more-button", "report-filter-"),
    ),
    Requirement(
        screen="일일 레포트 상세 · 읽기 도구",
        why="핵심 3줄·목차·글자 크기·공유는 상세 화면의 읽기 경험을 만드는 요소입니다.",
        files=("screens/detail_screen.dart", "widgets/briefing_body.dart"),
        must_have=(
            "'핵심 3줄'",
            "showToc",
            "textScale",
            "'카톡'",
            "Clipboard.setData",
        ),
        keys=(
            "briefing-share-kakao-button",
            "briefing-share-link-button",
            "briefing-font-increase-button",
            "briefing-font-decrease-button",
        ),
    ),
    Requirement(
        screen="기초 지식 데이터",
        why="기초 지식은 JSON 자산에서 읽고, 화면에는 카테고리 필터와 검색이 있어야 합니다.",
        files=("tabs/market_index_tab.dart", "data/knowledge_items.dart"),
        must_have=(
            "_knowledgeItems",
            "loadKnowledgeItems",
            "knowledge-search-field",
            "knowledge-category-",
        ),
        keys=("knowledge-search-field", "knowledge-category-"),
    ),
    Requirement(
        screen="설정",
        why="로그아웃·약관·초기화는 앱 관리의 최소 집합입니다.",
        files=("tabs/settings_tab.dart",),
        must_have=(
            "'로그아웃'",
            "'이용약관",
            "'화면 설정 초기화'",
        ),
        keys=("settings-logout-button",),
    ),
    Requirement(
        screen="내 정보",
        why="로그인/로그아웃·포인트 잔액은 계정 화면의 필수 요소입니다.",
        files=("screens/my_page_screen.dart",),
        must_have=(
            "'머니 포인트'",
            "'로그아웃'",
        ),
        any_of=(
            ("'로그인 / 회원가입'", "'🔑 로그인 / 회원가입'"),
        ),
        keys=("my-page-logout-button",),
    ),
    Requirement(
        screen="공통 · 웹/앱 호환",
        why="광고·결제 같은 플랫폼 API는 웹에서 꺼야 합니다(MISTAKES 규칙 2).",
        files=("services/ad_service.dart",),
        must_have=("kIsWeb",),
    ),
    Requirement(
        screen="공통 · 서버 1순위/2순위",
        why="1순위(사무실 PC)가 죽었을 때만 Render로 넘어가는 이중 배포 구조를 코드에 고정합니다(규칙 3).",
        files=("services/server_failover.dart",),
        must_have=(
            "https://api.hancum.com",
            "https://insight-now-app.onrender.com",
        ),
        any_of=(
            ("1순위",),
        ),
    ),
    Requirement(
        screen="공통 · API 경로",
        why="앱이 부르는 백엔드 경로는 한 곳에서 관리합니다.",
        files=("services/api_service.dart", "constants/api_constants.dart"),
        must_have=(
            "/api",
        ),
    ),
)

#: 문자열 검색 전에 지우는 주석. 문자열 안의 `//`는 남깁니다.
_DART_LINE_COMMENT = re.compile(r"//[^\n]*")
_DART_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_STRING_LITERAL = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*\"""", re.DOTALL)
_KEY_LITERAL = re.compile(r"""\b(?:Value)?Key\(\s*(?:const\s+)?['"]([^'"]+)['"]\s*\)""")


def _glob(lib_dir: str, pattern: str) -> list[str]:
    """`lib` 기준 상대 패턴을 실제 경로로 바꿉니다(간단한 `*`·`**` 지원)."""
    if not any(char in pattern for char in "*?["):
        path = os.path.join(lib_dir, pattern)
        return [path] if os.path.isfile(path) else []

    import glob as glob_module

    matches = glob_module.glob(os.path.join(lib_dir, pattern), recursive=True)
    return sorted(path for path in matches if os.path.isfile(path))


def strip_dart_comments(source: str) -> str:
    """Dart 주석만 지웁니다(문자열 리터럴은 그대로 둡니다).

    간단하지만 안전한 토큰 스캐너입니다. `//`, `/* */`를 문자열 밖에서 만났을 때만
    건너뛰므로 `'https://example.com'` 같은 문자열은 보존됩니다.
    """
    out: list[str] = []
    index = 0
    length = len(source)
    quote: str | None = None
    while index < length:
        char = source[index]
        if quote:
            out.append(char)
            if char == "\\" and index + 1 < length:
                out.append(source[index + 1])
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if source.startswith("//", index):
            newline = source.find("\n", index)
            if newline == -1:
                break
            index = newline
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            if end == -1:
                break
            skipped = source[index : end + 2].count("\n")
            out.append("\n" * skipped)
            index = end + 2
            continue
        if char in ("'", '"'):
            # 원시 문자열(r'…')도 같은 규칙으로 처리합니다.
            quote = char
        out.append(char)
        index += 1
    return "".join(out)


def read_source(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return strip_dart_comments(handle.read())


def _matches(text: str, marker: str) -> bool:
    if marker.startswith("re:"):
        try:
            return re.search(marker[3:], text) is not None
        except re.error:
            return False
    return marker in text


@dataclass
class RequirementResult:
    screen: str
    why: str
    ok: bool
    files: list[str]
    missing: list[str] = field(default_factory=list)
    missing_any: list[list[str]] = field(default_factory=list)
    missing_keys: list[str] = field(default_factory=list)


def check_requirement(requirement: Requirement, lib_dir: str) -> RequirementResult:
    paths = requirement.resolved_files(lib_dir)
    if not paths:
        return RequirementResult(
            screen=requirement.screen,
            why=requirement.why,
            ok=False,
            files=[],
            missing=[f"파일 없음: {pattern}" for pattern in requirement.files],
        )

    texts = [(path, read_source(path)) for path in paths]
    joined = "\n".join(text for _, text in texts)
    display_files = [os.path.relpath(path, os.path.dirname(lib_dir)) for path in paths]

    missing = [marker for marker in requirement.must_have if not _matches(joined, marker)]
    missing_any: list[list[str]] = []
    for group in requirement.any_of:
        if not any(_matches(joined, marker) for marker in group):
            missing_any.append(list(group))
    missing_keys = [key for key in requirement.keys if not _matches(joined, key)]

    return RequirementResult(
        screen=requirement.screen,
        why=requirement.why,
        ok=not missing and not missing_any,
        files=display_files,
        missing=missing,
        missing_any=missing_any,
        missing_keys=missing_keys,
    )


def duplicate_keys(lib_dir: str) -> list[tuple[str, str, list[str]]]:
    """같은 Key를 한 파일 안에서 두 번 선언한 곳을 찾습니다(런타임 예외 원인)."""
    report: list[tuple[str, str, list[str]]] = []
    for root, _dirs, names in os.walk(lib_dir):
        for name in names:
            if not name.endswith(".dart"):
                continue
            path = os.path.join(root, name)
            text = read_source(path)
            seen: dict[str, int] = {}
            for match in _KEY_LITERAL.finditer(text):
                key = match.group(1)
                seen[key] = seen.get(key, 0) + 1
            duplicates = [key for key, count in seen.items() if count > 1]
            if duplicates:
                report.append(
                    (os.path.relpath(path, os.path.dirname(lib_dir)), "", sorted(duplicates))
                )
    return report


def knowledge_count(lib_dir: str) -> int | None:
    """기초 지식 항목 수를 참고용으로 셉니다.

    `assets/data/knowledge_base.json`(2단계에서 도입)이 있으면 그 항목 수를,
    없으면 예전처럼 Dart 소스의 `'term':` 개수를 셉니다.
    """
    asset = os.path.join(
        os.path.dirname(lib_dir), "assets", "data", "knowledge_base.json"
    )
    if os.path.isfile(asset):
        try:
            with open(asset, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            items = payload.get("items") if isinstance(payload, dict) else None
            if isinstance(items, list) and items:
                return len(items)
        except (OSError, ValueError):
            pass

    best: int | None = None
    for pattern in ("tabs/market_index_tab.dart", "data/knowledge_items.dart"):
        for path in _glob(lib_dir, pattern):
            text = read_source(path)
            count = len(re.findall(r"""['"]term['"]\s*:""", text))
            if count and (best is None or count > best):
                best = count
    return best


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Flutter SDK 없이 화면별 필수 버튼·Key 누락을 검사합니다.",
    )
    parser.add_argument("--root", default=BASE_DIR, help="저장소 루트(기본: 이 스크립트의 상위 폴더)")
    parser.add_argument(
        "--lib",
        default=None,
        help=f"Flutter 소스 폴더(기본: <root>/{DEFAULT_LIB})",
    )
    parser.add_argument(
        "--strict-keys",
        action="store_true",
        help="인벤토리에 적힌 Key가 없으면 실패로 처리합니다(개편 완료 후 사용).",
    )
    parser.add_argument("--list", action="store_true", help="인벤토리 표만 출력하고 끝냅니다.")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력합니다.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    lib_dir = args.lib or os.path.join(args.root, DEFAULT_LIB)
    if not os.path.isdir(lib_dir):
        print(f"Flutter 소스 폴더를 찾지 못했습니다: {lib_dir}", file=sys.stderr)
        return 2

    if args.list:
        print(f"{'화면':<24} 필수 요소")
        for requirement in REQUIREMENTS:
            elements = list(requirement.must_have) + [
                " / ".join(group) for group in requirement.any_of
            ]
            print(f"{requirement.screen:<24} {', '.join(elements)}")
        return 0

    results = [check_requirement(requirement, lib_dir) for requirement in REQUIREMENTS]
    duplicates = duplicate_keys(lib_dir)
    terms = knowledge_count(lib_dir)

    key_failures = args.strict_keys
    failed = [
        result
        for result in results
        if not result.ok or (key_failures and result.missing_keys)
    ]

    if args.json:
        payload = {
            "lib_dir": os.path.relpath(lib_dir, args.root),
            "ok": not failed and not duplicates,
            "strict_keys": args.strict_keys,
            "results": [
                {
                    "screen": result.screen,
                    "ok": result.ok,
                    "files": result.files,
                    "missing": result.missing,
                    "missing_any": result.missing_any,
                    "missing_keys": result.missing_keys,
                    "why": result.why,
                }
                for result in results
            ],
            "duplicate_keys": [
                {"file": file, "keys": keys} for file, _unused, keys in duplicates
            ],
            "knowledge_items": terms,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1

    print("화면 인벤토리 검사 (docs/MISTAKES.md 규칙 1)")
    print(f"  대상: {lib_dir}")
    print()
    for result in results:
        mark = "✓" if result.ok else "✗"
        print(f"{mark} {result.screen}")
        for path in result.files:
            print(f"    · {path}")
        for marker in result.missing:
            print(f"    ✗ 없음: {marker}")
        for group in result.missing_any:
            print(f"    ✗ 다음 중 하나도 없음: {' / '.join(group)}")
        if result.missing_keys:
            level = "✗" if key_failures else "!"
            print(f"    {level} Key 없음: {', '.join(result.missing_keys)}")
    print()

    if duplicates:
        print("! 같은 Key를 한 파일에서 두 번 이상 선언했습니다(런타임 예외 위험):")
        for file, _unused, keys in duplicates:
            print(f"    {file}: {', '.join(keys)}")
        print()

    if terms is not None:
        print(f"기초 지식 항목 수(참고): {terms}개")
        if terms < 12:
            print("  ! 12개 미만입니다. `docs/MISTAKES.md` 규칙에 따라 항목 확대 대상입니다.")
        print()

    if failed or duplicates:
        names = ", ".join(result.screen for result in failed)
        print(f"실패: {len(failed)}개 화면 검사 미통과{(' — ' + names) if names else ''}")
        if duplicates:
            print("중복 Key도 함께 고쳐 주세요.")
        print("화면을 의도적으로 바꿨다면 scripts/check_ui_inventory.py와 docs/MISTAKES.md를 함께 갱신하세요.")
        return 1

    print(f"통과: {len(results)}개 검사 모두 충족")
    if not key_failures and any(result.missing_keys for result in results):
        print("(--strict-keys로 실행하면 Key 부여 누락도 실패로 처리합니다.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
