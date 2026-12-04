"""뉴스 기사 중복 판정 규칙.

같은 기사가 세 가지 경로로 두 번 저장되는 문제를 막습니다.

1. 구글 뉴스 리다이렉트 URL은 같은 기사라도 질의 시점·경로에 따라 `articles/<ID>`가
   달라집니다(`?oc=5` 같은 추적 파라미터도 붙습니다).
2. 저장되는 제목은 Gemini가 다시 쓴 한국어 헤드라인이라, 원문 제목이 달라도 결과
   헤드라인이 같아질 수 있습니다.
3. 수집이 여러 경로(Render 기동·2시간 주기·GitHub Actions 매시간)에서 동시에 돌면
   조회 후 저장 사이에 경쟁이 생깁니다.

그래서 URL은 추적 파라미터를 제거한 정규형으로, 제목은 매체명 접미사·괄호
수식어·문장부호·공백 차이를 없앤 지문으로 비교하고, 마지막으로 사람이 보는
제목이 사실상 같은지(`is_same_story`)를 함께 판단합니다.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Callable, Iterable, Sequence
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# 화면·수집 경로에서 붙는 추적성 파라미터. 기사 식별과 무관하므로 URL 비교 전에 제거합니다.
TRACKING_QUERY_KEYS = {
    "oc",
    "hl",
    "gl",
    "ceid",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "igshid",
    "cmpid",
    "ncid",
    "ref",
    "ref_src",
    "rss",
}
# 구글 뉴스 제목 끝에 붙는 ' - 매체명', ' | 매체명' 형태의 꼬리표 구분자.
PUBLISHER_SEPARATORS = (" - ", " | ", " — ", " – ", " · ", "｜", "ㅣ")
# 통신사가 같은 기사를 다시 내보낼 때 붙이는 괄호 수식어. 기사 동일성 판단에서는 제거합니다.
QUALIFIER_PATTERN = re.compile(
    r"[\s]*(?:[\(\[（][^\)\]）]{1,8}[\)\]）])\s*$"
)
QUALIFIER_WORDS = {
    "종합",
    "속보",
    "상보",
    "1보",
    "2보",
    "3보",
    "단독",
    "포토",
    "영상",
    "사진",
    "그래픽",
    "인포그래픽",
    "특징주",
    "마감시황",
    "개장시황",
}
LEADING_CATEGORY_PATTERN = re.compile(r"^\s*\[[^\]\n]{1,20}\]\s*")
NON_WORD_PATTERN = re.compile(r"[^0-9a-z가-힣]+")
NUMBER_PATTERN = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 저장된 제목 끝에 남은 구분자(` |`, ` -`)만 정리합니다.
TRAILING_SEPARATOR_PATTERN = re.compile(r"[\s\|·—–ㅣ]+$")


def canonical_url(url: str) -> str:
    """기사 URL을 추적 파라미터·프래그먼트가 제거된 비교용 형태로 바꿉니다."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw.lower()
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if key.lower() not in TRACKING_QUERY_KEYS
    ]
    path = parts.path.rstrip("/") or "/"
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return urlunsplit((parts.scheme.lower() or "https", netloc, path, urlencode(query), ""))


def strip_leading_category(title: str) -> str:
    """화면 표시용으로 우리가 붙인 `[카테고리]` 접두사만 제거합니다.

    기사 원제목에 들어 있는 `[속보]`, `[단독]` 같은 꼬리표는 남깁니다.
    """
    text = str(title or "").strip()
    return LEADING_CATEGORY_PATTERN.sub("", text).strip()


def clean_display_title(title: str) -> str:
    """화면에 보여 줄 제목에서 앞 카테고리 접두사와 끝의 구분자만 정리합니다.

    기사 원제목의 `[월가 업&다운]` 같은 꼬리표는 그대로 남깁니다.
    """
    cleaned = strip_leading_category(title)
    return TRAILING_SEPARATOR_PATTERN.sub("", cleaned).strip()


def _strip_publisher_tail(text: str, publisher: str | None = None) -> str:
    cleaned = text.strip()
    names = [publisher.strip() for publisher in ([publisher] if publisher else []) if publisher]
    for separator in PUBLISHER_SEPARATORS:
        forms = {separator, separator.strip(), f"{separator.strip()} "}
        for name in names:
            for form in forms:
                suffix = f"{form}{name}"
                if cleaned.endswith(suffix):
                    cleaned = cleaned[: -len(suffix)].strip()
                    break
    # 매체명을 모르는 경우에도 `말줄임 없는 짧은 꼬리표`만 제거합니다.
    for separator in PUBLISHER_SEPARATORS:
        if separator.strip() and cleaned.endswith(separator.strip()):
            cleaned = cleaned[: -len(separator.strip())].strip()
    # 매체명을 모르는 경우에는 띄어쓰기가 없는 짧은 꼬리표만 매체명으로 간주합니다.
    # (문장의 일부를 잘라내지 않도록 공백 포함 꼬리표는 건드리지 않습니다.)
    match = re.search(r"\s[-|—–·]\s(\S{2,15})$", cleaned)
    if match:
        cleaned = cleaned[: match.start()].strip()
    return cleaned


def _strip_qualifier(text: str) -> str:
    cleaned = text.strip()
    for _ in range(3):
        match = QUALIFIER_PATTERN.search(cleaned)
        if not match:
            break
        inner = match.group(0).strip().strip("[]()（）").strip()
        if inner and inner not in QUALIFIER_WORDS and not inner.isdigit():
            break
        if not inner:
            break
        cleaned = cleaned[: match.start()].strip()
    return cleaned


def normalize_title(title: str, publisher: str | None = None) -> str:
    """비교·저장 전에 제목의 서식 차이를 정리합니다."""
    text = unicodedata.normalize("NFKC", str(title or ""))
    text = strip_leading_category(text)
    text = _strip_publisher_tail(text, publisher)
    text = _strip_qualifier(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def title_key(title: str, publisher: str | None = None) -> str:
    """공백·문장부호·매체명·수식어 차이를 없앤 제목 지문을 만듭니다."""
    normalized = normalize_title(title, publisher)
    return NON_WORD_PATTERN.sub("", normalized.lower())


def _digits(text: str) -> list[str]:
    return NUMBER_PATTERN.findall(text)


def is_same_story(first: str, second: str, *, threshold: float = 0.92) -> bool:
    """정규화된 제목 지문 두 개가 사실상 같은 기사인지 판단합니다.

    - 지문이 같으면 같은 기사입니다.
    - 한쪽이 다른 쪽을 거의 포함하면(긴 쪽의 80% 이상) 같은 기사로 봅니다.
    - 숫자가 다르면(예: 5,241.55 ↔ 5,250.11) 지수가 다른 시점일 수 있으므로
      사실상 같은 문장일 때만 같은 기사로 인정합니다.
    """
    left = (first or "").strip()
    right = (second or "").strip()
    if not left or not right:
        return False
    if left == right:
        return True
    short, long = (left, right) if len(left) <= len(right) else (right, left)
    if len(long) >= 16 and short in long and len(short) / len(long) >= 0.8:
        return True
    if len(long) < 12:
        return False
    same_numbers = _digits(short) == _digits(long)
    ratio = SequenceMatcher(None, short, long).ratio()
    return ratio >= (threshold if same_numbers else max(threshold, 0.99))


class StoryIndex:
    """이미 본 기사의 URL·제목 지문을 모아 두고 중복 여부를 빠르게 판정합니다."""

    def __init__(self) -> None:
        self._urls: set[str] = set()
        self._keys: list[str] = []

    def __len__(self) -> int:  # pragma: no cover - 진단 로그용
        return len(self._keys)

    def add(self, *, url: str | None = None, key: str | None = None) -> None:
        canonical = canonical_url(url or "")
        if canonical:
            self._urls.add(canonical)
        if key and key not in self._keys:
            self._keys.append(key)

    def has_url(self, url: str | None) -> bool:
        canonical = canonical_url(url or "")
        return bool(canonical) and canonical in self._urls

    def titles(self) -> list[str]:
        """모아 둔 제목 지문 목록(다른 지수를 시드할 때 사용)."""
        return list(self._keys)

    def has_title(self, key: str | None, threshold: float = 0.92) -> bool:
        candidate = (key or "").strip()
        if not candidate:
            return False
        if candidate in self._keys:
            return True
        return any(
            is_same_story(candidate, seen, threshold=threshold) for seen in self._keys
        )

    def is_duplicate(
        self, *, url: str | None = None, key: str | None = None, threshold: float = 0.92
    ) -> bool:
        return self.has_url(url) or self.has_title(key, threshold=threshold)


def dedupe_newest_first(
    items: Sequence[dict[str, Any]],
    *,
    title_of: Callable[[dict[str, Any]], str] = lambda item: str(item.get("title") or ""),
    url_of: Callable[[dict[str, Any]], str] = lambda item: str(item.get("source_url") or ""),
    timestamp_of: Callable[[dict[str, Any]], str] | None = None,
) -> list[dict[str, Any]]:
    """이미 최신순으로 정렬된 목록에서 같은 기사의 첫 항목만 남깁니다."""
    ordered = list(items)
    if timestamp_of is not None:
        ordered.sort(key=timestamp_of, reverse=True)
    kept: list[dict[str, Any]] = []
    index = StoryIndex()
    for item in ordered:
        url = url_of(item)
        key = title_key(title_of(item))
        if index.is_duplicate(url=url, key=key):
            continue
        index.add(url=url, key=key)
        kept.append(item)
    return kept


def group_duplicates(
    rows: Iterable[dict[str, Any]],
) -> list[list[dict[str, Any]]]:
    """행 목록을 같은 기사끼리 묶습니다(정리 작업에서 최신 1건만 남길 때 사용)."""
    groups: list[list[dict[str, Any]]] = []
    index_map: list[StoryIndex] = []
    for row in rows:
        url = str(row.get("source_url") or "")
        key = title_key(str(row.get("title") or ""))
        for position, index in enumerate(index_map):
            if index.is_duplicate(url=url, key=key):
                groups[position].append(row)
                index.add(url=url, key=key)
                break
        else:
            index = StoryIndex()
            index.add(url=url, key=key)
            index_map.append(index)
            groups.append([row])
    return groups
