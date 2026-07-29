"""Small rendering projections shared by command action handlers."""

from __future__ import annotations

from stock_screener.application.context_models import CommandHelp, CommandOutcome
from stock_screener.domain.preferences import Language
from stock_screener.localization import Translator


def localize_help_outcome(outcome: CommandOutcome, language: Language) -> CommandOutcome:
    """Translate covered help descriptions while preserving registry metadata."""

    translator = Translator(language)
    if language is Language.ENGLISH or not outcome.help_items:
        return outcome
    localized = tuple(
        CommandHelp(
            name=item.name,
            usage=item.usage,
            description=translator.command_description(item.name, item.description),
            group=item.group,
        )
        for item in outcome.help_items
    )
    return outcome.model_copy(update={"help_items": localized})
