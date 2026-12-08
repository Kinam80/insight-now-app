"""pickle-launcher v1.6.14 — 폰 리모콘 HTML 의 <script> 가 실제로 문법에 맞는지 검사한다.

왜 필요한가 (v1.6.11 사고)
- `MOBILE_HTML_TEMPLATE` 은 raw 문자열(`r\"\"\"`)이 아닌 일반 `\"\"\"` 문자열이다.
  그래서 파이썬 소스에 `\\n`(백슬래시 하나)로 적으면 **렌더링된 HTML 에서는 진짜 줄바꿈**이 되고,
  그 줄바꿈이 JavaScript 문자열 리터럴 안에 들어가면
  `SyntaxError: Unterminated string literal` 로 **<script> 전체가 파싱되지 않는다.**
- v1.6.11 에서 `window.confirm("...다시 시작할까요?\\n\\n돌고 있는...")` 한 줄이 그렇게 되어
  `$("loginBtn").onclick = login;` 같은 등록이 전부 실행되지 않았고, PIN 을 넣고 [연결] 을 눌러도
  아무 반응이 없었다(폰 리모콘 먹통).
- HTML 문자열을 눈으로 보는 테스트로는 절대 잡히지 않는다. 그래서 **렌더링 결과의 <script> 를
  JavaScript 로 어휘 분석(lexer)하고, 가능하면 실제 파서(esprima / node)로도 파싱**한다.

검증 범위
- `mobile_html()` 렌더 결과에서 뽑은 <script> 가 문자열 리터럴 안에 날 줄바꿈을 갖지 않는지
- 괄호·중괄호·대괄호 짝, 닫히지 않은 문자열·주석·정규식이 없는지 (자체 JS lexer, 표준 라이브러리만)
- esprima(Python) 또는 node 가 있으면 **실제 JS 파서**로도 문법 통과하는지 (없으면 skip)
- [연결] 버튼·로그인 처리 코드가 실제로 script 안에 살아 있는지 (사고의 증상 확인)
- 이 검사기 자체가 v1.6.11 의 나쁜 줄을 실제로 잡아내는지(검사기가 비어 통과하지 않도록)
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tests import fake_tk  # noqa: E402,F401  (tkinter 가 없는 환경에서 모듈을 불러오기 위해)

MODULE_PATH = ROOT / "tools" / "pickle-launcher" / "pickle_launcher.py"

_spec = importlib.util.spec_from_file_location("pickle_launcher_mobile_html", MODULE_PATH)
assert _spec and _spec.loader
pl = importlib.util.module_from_spec(_spec)
sys.modules["pickle_launcher_mobile_html"] = pl
_spec.loader.exec_module(pl)


# ──────────────────────────────────────────────────────────────
# HTML 에서 <script> 뽑기
# ──────────────────────────────────────────────────────────────

_SCRIPT_RE = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)


def extract_scripts(html: str) -> list[str]:
    return _SCRIPT_RE.findall(html)


# ──────────────────────────────────────────────────────────────
# 최소 JavaScript lexer — 표준 라이브러리만 쓴다
#   (pickle-launcher 는 '외부 패키지 없이' 가 원칙이므로 테스트도 esprima 없이 돈다)
# ──────────────────────────────────────────────────────────────

# 정규식 리터럴이 올 수 있는 앞 글자/낱말 (앞에 값이 오면 '/' 는 나눗셈)
_REGEX_PREV_CHARS = set("(,=:[!&|?{};+-*%~^<>")
_REGEX_PREV_WORDS = {
    "return", "typeof", "instanceof", "in", "of", "new", "delete", "void",
    "case", "do", "else", "yield", "await", "throw",
}


def js_syntax_problems(code: str) -> list[str]:
    """렌더링된 JavaScript 의 어휘·구조 문제를 사람이 읽을 수 있는 문장으로 돌려준다.

    잡는 것
    - 문자열 리터럴 안의 실제 줄바꿈 (v1.6.11 사고 — 브라우저는 여기서 script 전체를 버린다)
    - 닫히지 않은 문자열 / 템플릿 리터럴 / 블록 주석 / 정규식
    - 괄호 짝이 맞지 않는 곳
    """
    problems: list[str] = []
    brackets: list[tuple[str, int]] = []      # (여는 괄호, 줄)
    pairs = {")": "(", "}": "{", "]": "["}
    # 템플릿 리터럴 `${ ... }` 안쪽을 코드로 되돌아가며 볼 때 쓰는 스택: (mode, 깊이)
    tpl_stack: list[int] = []
    state = "code"          # code | sq | dq | tpl | line_comment | block_comment | regex
    state_line = 1
    prev_char = ""          # code 상태에서 마지막으로 의미 있는 글자
    prev_word = ""          # code 상태에서 마지막 식별자(낱말)
    i, n, line = 0, len(code), 1

    def add(msg: str) -> None:
        problems.append(msg)

    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""

        if state == "line_comment":
            if ch in "\r\n":
                state = "code"
            i += 1
            continue

        if state == "block_comment":
            if ch == "*" and nxt == "/":
                state = "code"
                i += 2
                continue
            if ch == "\n":
                line += 1
            i += 1
            continue

        if state == "regex":
            if ch == "\\":
                i += 2
                continue
            if ch in "\r\n":
                add(f"{state_line}행: 정규식 리터럴이 닫히기 전에 줄이 바뀌었습니다 — 브라우저는 script 전체를 버립니다.")
                state = "code"
                continue
            if ch == "/":
                state = "code"
                i += 1
                # 플래그(g, i, m ...)는 그냥 코드로 넘긴다
                continue
            i += 1
            continue

        if state in ("sq", "dq"):
            quote = "'" if state == "sq" else '"'
            if ch == "\\":
                # 백슬래시 줄바꿈(행 이음)은 JS 에서 허용된다
                if nxt == "\n":
                    line += 1
                    i += 2
                    continue
                i += 2
                continue
            if ch == quote:
                state = "code"
                i += 1
                continue
            if ch in "\r\n":
                add(
                    f"{state_line}행: 문자열 리터럴이 닫히기 전에 실제 줄바꿈이 들어갔습니다 "
                    f"(SyntaxError: Unterminated string literal) — MOBILE_HTML_TEMPLATE 안에서는 "
                    f"\\\\n 처럼 백슬래시를 두 개 적어야 합니다."
                )
                state = "code"   # 복구: 줄바꿈은 코드 쪽에서 센다
                continue
            i += 1
            continue

        if state == "tpl":
            if ch == "\\":
                i += 2
                continue
            if ch == "`":
                state = "code"
                i += 1
                continue
            if ch == "$" and nxt == "{":
                tpl_stack.append(len(brackets))
                state = "code"
                i += 2
                continue
            if ch == "\n":
                line += 1
            i += 1
            continue

        # ── state == "code" ──
        if ch in "\r\n":
            if ch == "\n":
                line += 1
            i += 1
            continue
        if ch in " \t":
            i += 1
            continue

        if ch == "/" and nxt == "/":
            state = "line_comment"
            i += 2
            continue
        if ch == "/" and nxt == "*":
            state = "block_comment"
            state_line = line
            i += 2
            continue
        if ch == "/":
            allowed = prev_char in _REGEX_PREV_CHARS or prev_char == "" or prev_word in _REGEX_PREV_WORDS
            if allowed:
                state = "regex"
                state_line = line
                i += 1
                continue
            prev_char, prev_word = ch, ""
            i += 1
            continue

        if ch in "'\"":
            state = "sq" if ch == "'" else "dq"
            state_line = line
            prev_char, prev_word = ch, ""
            i += 1
            continue

        if ch == "`":
            state = "tpl"
            state_line = line
            prev_char, prev_word = ch, ""
            i += 1
            continue

        if ch in "([{":
            brackets.append((ch, line))
            prev_char, prev_word = ch, ""
            i += 1
            continue

        if ch in ")]}":
            if tpl_stack and len(brackets) == tpl_stack[-1] and ch == "}":
                tpl_stack.pop()
                state = "tpl"
                prev_char, prev_word = "}", ""
                i += 1
                continue
            if not brackets:
                add(f"{line}행: 짝이 없는 닫는 괄호 '{ch}' 가 있습니다.")
            else:
                opener, opened_line = brackets.pop()
                if opener != pairs[ch]:
                    add(f"{line}행: '{ch}' 가 {opened_line}행의 '{opener}' 와 짝이 맞지 않습니다.")
            prev_char, prev_word = ch, ""
            i += 1
            continue

        if ch.isalnum() or ch in "_$":
            start = i
            while i < n and (code[i].isalnum() or code[i] in "_$"):
                i += 1
            prev_word = code[start:i]
            prev_char = code[i - 1]
            continue

        prev_char, prev_word = ch, ""
        i += 1

    if state in ("sq", "dq"):
        add(f"{state_line}행: 문자열 리터럴이 닫히지 않았습니다.")
    elif state == "tpl":
        add(f"{state_line}행: 템플릿 리터럴(`)이 닫히지 않았습니다.")
    elif state == "block_comment":
        add(f"{state_line}행: 블록 주석(/*)이 닫히지 않았습니다.")
    elif state == "regex":
        add(f"{state_line}행: 정규식 리터럴이 닫히지 않았습니다.")

    for opener, opened_line in brackets:
        add(f"{opened_line}행의 '{opener}' 가 닫히지 않았습니다.")

    return problems


# ──────────────────────────────────────────────────────────────
# 렌더링 결과
# ──────────────────────────────────────────────────────────────


def _rendered_html() -> str:
    return pl.mobile_html(pl.APP_VERSION)


def test_mobile_html_has_script_block():
    html = _rendered_html()
    scripts = extract_scripts(html)
    assert len(scripts) == 1, "폰 리모콘 화면에는 <script> 가 정확히 하나 있어야 합니다 (지금: %d)" % len(scripts)
    assert len(scripts[0].strip()) > 1000, "script 가 비어 있습니다."
    assert "__VERSION__" not in html, "치환되지 않은 __VERSION__ 자리표시자가 남아 있습니다."


def test_mobile_html_script_has_no_syntax_problems():
    """v1.6.11 사고(문자열 리터럴 안 실제 줄바꿈)를 포함한 모든 어휘 오류를 막는다."""
    problems = []
    for index, script in enumerate(extract_scripts(_rendered_html())):
        for problem in js_syntax_problems(script):
            problems.append(f"<script #{index + 1}> {problem}")
    assert problems == [], "\n".join(problems)


def test_restart_confirm_uses_escaped_newlines():
    """사고가 났던 바로 그 줄 — confirm 안내문은 '\\n' 두 글자여야 한다."""
    html = _rendered_html()
    assert "런처를 다시 시작할까요?\\n\\n돌고" in html, (
        "다시 시작 확인 문구의 \\n 이 실제 줄바꿈으로 렌더링되었습니다 — 백슬래시를 두 개(\\\\n)로 적어야 합니다."
    )
    # 그 줄에 실제 줄바꿈이 섞여 있으면 실패
    assert "다시 시작할까요?\n\n돌고" not in html
    assert 'window.confirm("런처를 다시 시작할까요?' in html


def test_login_handler_is_registered_in_script():
    """사고의 증상: script 가 통째로 죽어 [연결] 이 먹통이었다. 등록 코드가 살아 있는지 본다."""
    script = extract_scripts(_rendered_html())[0]
    assert re.search(r'\$\("loginBtn"\)\s*\.\s*(onclick|addEventListener)\s*=', script), (
        "PIN 로그인 버튼(loginBtn) 등록 코드가 script 안에 없습니다."
    )
    assert "function login" in script or "login =" in script


def test_lexer_detects_the_v1_6_11_bug():
    """검사기 자체가 비어 통과하지 않도록, 사고 줄을 그대로 넣어 잡히는지 확인한다."""
    broken = 'if(!window.confirm("런처를 다시 시작할까요?\n\n돌고 있는 서버")) return;\n'
    problems = js_syntax_problems(broken)
    assert any("줄바꿈" in p or "닫히기 전에" in p for p in problems), problems

    fixed = 'if(!window.confirm("런처를 다시 시작할까요?\\n\\n돌고 있는 서버")) return;\n'
    assert js_syntax_problems(fixed) == []


@pytest.mark.parametrize(
    "snippet",
    [
        'var s = "열린 채로 끝',                        # 닫히지 않은 문자열
        "function f() { if (true) { return 1; }",        # 중괄호 부족
        "var a = [1, 2, 3);",                            # 괄호 짝 틀림
        "/* 주석이 닫히지 않음",                          # 닫히지 않은 주석
        "const re = /abc\n;",                            # 정규식 안 줄바꿈
    ],
)
def test_lexer_catches_broken_snippets(snippet):
    assert js_syntax_problems(snippet), f"문법 오류를 놓쳤습니다: {snippet!r}"


def test_lexer_accepts_normal_javascript():
    ok = r"""
    (function(){
      var $ = function(id){ return document.getElementById(id); };
      function login(){ $("pin").value.replace(/\\D/g, ""); }
      $("loginBtn").onclick = login;
      var msg = "한글 \"따옴표\" 그리고 '홑따옴표' — // 와 /* 도 문자열 안에서는 무시";
      var tpl = `합계 ${1 + 2} 원 \` 백틱`;
      if (a / b > 1) { return; }        // 나눗셈은 정규식이 아니다
    })();
    """
    assert js_syntax_problems(ok) == []


# ──────────────────────────────────────────────────────────────
# 실제 JS 파서로 한 번 더 (있을 때만)
# ──────────────────────────────────────────────────────────────


def test_script_parses_with_esprima_if_available():
    esprima = pytest.importorskip("esprima", reason="esprima(파이썬 JS 파서)가 없는 환경")
    for script in extract_scripts(_rendered_html()):
        esprima.parseScript(script)   # 문법 오류면 여기서 예외


def test_script_passes_node_syntax_check_if_available():
    node = shutil.which("node") or shutil.which("nodejs")
    if not node:
        pytest.skip("node 가 없는 환경")
    for script in extract_scripts(_rendered_html()):
        proc = subprocess.run(
            [node, "--check", "-"],
            input=script.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
