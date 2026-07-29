"""Built-in English and Korean message catalogs.

The catalog intentionally starts with high-traffic navigation and help strings.  Domain data,
metric identifiers, provider payloads, and diagnostics are never translated here.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType

from stock_screener.domain.preferences import Language


class MessageKey(StrEnum):
    """Stable identifiers for localized interface copy."""

    GUIDED_HOME_TITLE = "guided_home.title"
    GUIDED_HOME_SUMMARY = "guided_home.summary"
    START_SCREEN = "guided_home.start_screen"
    BROWSE_RESULTS = "guided_home.browse_results"
    OPEN_RESULT = "guided_home.open_result"
    ADVANCED_PROMPT = "guided_home.advanced_prompt"
    ADVANCED_PROMPT_DESCRIPTION = "guided_home.advanced_prompt_description"
    EXIT = "guided_home.exit"
    CHOOSE_PROVIDER = "start.choose_provider"
    CHOOSE_STRATEGY = "start.choose_strategy"
    CUSTOM_EDITOR = "custom.editor"
    SELECT_ACTION = "common.select_action"


_ENGLISH = MappingProxyType(
    {
        MessageKey.GUIDED_HOME_TITLE: "Guided Home",
        MessageKey.GUIDED_HOME_SUMMARY: (
            "Choose a number. You do not need to memorize slash commands."
        ),
        MessageKey.START_SCREEN: "Start a new stock screen",
        MessageKey.BROWSE_RESULTS: "Browse current results",
        MessageKey.OPEN_RESULT: "Open a result",
        MessageKey.ADVANCED_PROMPT: "Advanced command prompt",
        MessageKey.ADVANCED_PROMPT_DESCRIPTION: ("Use slash commands and all advanced controls."),
        MessageKey.EXIT: "Exit Nifi",
        MessageKey.CHOOSE_PROVIDER: "Choose a data source",
        MessageKey.CHOOSE_STRATEGY: "What kind of stocks do you want to find?",
        MessageKey.CUSTOM_EDITOR: "Build a Custom screen",
        MessageKey.SELECT_ACTION: "Select an action: ",
    }
)

_KOREAN = MappingProxyType(
    {
        MessageKey.GUIDED_HOME_TITLE: "가이드 홈",
        MessageKey.GUIDED_HOME_SUMMARY: "슬래시 명령어를 외우지 않아도 됩니다. 번호를 선택하세요.",
        MessageKey.START_SCREEN: "새 종목 스크리닝 시작",
        MessageKey.BROWSE_RESULTS: "현재 결과 보기",
        MessageKey.OPEN_RESULT: "종목 상세 열기",
        MessageKey.ADVANCED_PROMPT: "고급 명령어 모드",
        MessageKey.ADVANCED_PROMPT_DESCRIPTION: "슬래시 명령어와 모든 고급 기능을 사용합니다.",
        MessageKey.EXIT: "Nifi 종료",
        MessageKey.CHOOSE_PROVIDER: "데이터 제공자 선택",
        MessageKey.CHOOSE_STRATEGY: "어떤 종목을 찾고 싶으신가요?",
        MessageKey.CUSTOM_EDITOR: "사용자 정의 스크리너 만들기",
        MessageKey.SELECT_ACTION: "작업을 선택하세요: ",
    }
)

_COMMAND_DESCRIPTIONS_KO = MappingProxyType(
    {
        "start": "번호 메뉴로 안내되는 스크리닝을 시작합니다.",
        "home": "현재 세션 상태와 다음 작업을 표시합니다.",
        "scan": "버전이 지정된 스크리닝 전략을 조회하거나 불러옵니다.",
        "run": "현재 전략을 실행하고 로컬에서 순위를 계산합니다.",
        "results": "현재 결과 페이지를 표시합니다.",
        "detail": "종목의 근거, 위험 경고, 데이터 출처를 표시합니다.",
        "help": "전체 명령어 또는 한 명령어의 도움말을 표시합니다.",
        "settings": "비밀정보가 아닌 사용자 설정을 조회하거나 변경합니다.",
        "provider": "등록된 시장 데이터 제공자를 조회하거나 선택합니다.",
        "apikey": (  # pragma: allowlist secret - localized public command description
            "화면에 표시되지 않는 입력으로 제공자 API 키를 관리합니다."
        ),
        "exit": "애플리케이션을 안전하게 종료합니다.",
    }
)


class Translator:
    """Immutable catalog lookup with English fallback."""

    __slots__ = ("_language",)

    def __init__(self, language: Language = Language.ENGLISH) -> None:
        self._language = language

    @property
    def language(self) -> Language:
        return self._language

    def text(self, key: MessageKey) -> str:
        """Return localized text, falling back to the complete English catalog."""

        if self._language is Language.KOREAN:
            translated = _KOREAN.get(key)
            if translated is not None:
                return translated
        return _ENGLISH[key]

    def command_description(self, command_name: str, fallback: str) -> str:
        """Translate covered command help without duplicating command metadata."""

        if self._language is not Language.KOREAN:
            return fallback
        return _COMMAND_DESCRIPTIONS_KO.get(command_name, fallback)
