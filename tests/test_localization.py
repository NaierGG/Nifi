"""English-default and Korean catalog regression tests."""

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.cli.action_handlers import localize_help_outcome
from stock_screener.commands.registry import create_command_registry
from stock_screener.domain.preferences import Language, UserPreferences
from stock_screener.localization import MessageKey, Translator


def test_english_is_the_default_catalog() -> None:
    preferences = UserPreferences()

    assert preferences.language is Language.ENGLISH
    assert Translator(preferences.language).text(MessageKey.GUIDED_HOME_TITLE) == "Guided Home"


def test_korean_catalog_covers_primary_guided_navigation() -> None:
    translator = Translator(Language.KOREAN)

    assert translator.text(MessageKey.GUIDED_HOME_TITLE) == "가이드 홈"
    assert translator.text(MessageKey.START_SCREEN) == "새 종목 스크리닝 시작"
    assert translator.text(MessageKey.CHOOSE_PROVIDER) == "데이터 제공자 선택"


def test_korean_help_reuses_registry_metadata_and_usage() -> None:
    help_items = create_command_registry().all_help()
    localized = localize_help_outcome(
        CommandOutcome(action=CommandAction.SHOW_HELP, help_items=help_items),
        Language.KOREAN,
    )

    start = next(item for item in localized.help_items if item.name == "start")
    original = next(item for item in help_items if item.name == "start")
    assert start.usage == original.usage
    assert start.group == original.group
    assert start.description == "번호 메뉴로 안내되는 스크리닝을 시작합니다."
