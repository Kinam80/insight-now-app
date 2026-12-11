"""화면 인벤토리 검사 스크립트(`scripts/check_ui_inventory.py`) 자체 테스트.

검사 스크립트가 "지금 코드는 통과"하면서, 버튼을 지우면 "실패"하는지 확인합니다.
Flutter SDK가 없어도 도는 것이 이 장치의 존재 이유이므로, 스크립트도 파이썬만으로 검증합니다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "check_ui_inventory.py")
LIB = os.path.join(ROOT, "insight_now_app", "lib")


def run_script(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, SCRIPT, "--root", ROOT, *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


def copy_lib(tmp_path) -> str:
    target = tmp_path / "repo"
    shutil.copytree(LIB, target / "insight_now_app" / "lib")
    return str(target)


def run_on(root: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, SCRIPT, "--root", root, *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_current_code_passes():
    result = run_script()

    assert result.returncode == 0, result.stdout + result.stderr
    assert "통과" in result.stdout
    assert "✗" not in result.stdout


def test_json_output_is_machine_readable():
    result = run_script("--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["knowledge_items"] >= 1
    assert all(item["files"] for item in payload["results"])


def test_list_mode_prints_inventory():
    result = run_script("--list")

    assert result.returncode == 0
    assert "설정" in result.stdout
    assert "정부 보고서 탭" in result.stdout


def test_removed_button_fails_the_check(tmp_path):
    root = copy_lib(tmp_path)
    target = os.path.join(root, "insight_now_app", "lib", "tabs", "settings_tab.dart")
    with open(target, encoding="utf-8") as handle:
        source = handle.read()
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(source.replace("'로그아웃'", "'로그아웃(삭제)'"))

    result = run_on(root)

    assert result.returncode == 1
    assert "설정" in result.stdout
    assert "로그아웃" in result.stdout


def test_marker_only_in_comment_does_not_pass(tmp_path):
    """주석에만 남은 버튼은 통과시키지 않습니다(주석 제거 후 검사)."""
    root = copy_lib(tmp_path)
    target = os.path.join(root, "insight_now_app", "lib", "services", "ad_service.dart")
    with open(target, encoding="utf-8") as handle:
        source = handle.read()
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(
            source.replace("kIsWeb", "kNotWeb") + "\n// kIsWeb 가드는 주석에만 남음\n"
        )

    result = run_on(root)

    assert result.returncode == 1
    assert "kIsWeb" in result.stdout


def test_missing_key_is_warning_by_default_and_failure_when_strict(tmp_path):
    root = copy_lib(tmp_path)

    default = run_on(root)
    strict = run_on(root, "--strict-keys")

    assert default.returncode == 0
    assert "Key 없음" in default.stdout
    # 아직 Key를 붙이지 않은 화면이 있으므로 --strict-keys는 실패해야 합니다.
    assert strict.returncode == 1


def test_duplicate_key_is_reported(tmp_path):
    root = copy_lib(tmp_path)
    target = os.path.join(root, "insight_now_app", "lib", "screens", "my_page_screen.dart")
    with open(target, encoding="utf-8") as handle:
        source = handle.read()
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(
            source
            + "\n// 같은 Key를 두 번 선언한 상황\n"
            + "const _a = Key('my-page-logout-button');\n"
            + "const _b = Key('my-page-logout-button');\n"
        )

    result = run_on(root)

    assert result.returncode == 1
    assert "같은 Key" in result.stdout
