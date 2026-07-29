"""Backward-compatible command-registry import facade.

New code should import :mod:`stock_screener.commands.registry`.  This module remains so
third-party extensions and existing tests do not break during the internal decomposition.
"""

from stock_screener.commands.registry import (
    API_KEY_SUBCOMMAND_NAMES,
    COLUMN_SUBCOMMAND_NAMES,
    DETAIL_SECTION_NAMES,
    EXPORT_FORMAT_NAMES,
    FILTER_SUBCOMMAND_NAMES,
    PRESET_SUBCOMMAND_NAMES,
    PROVIDER_SUBCOMMAND_NAMES,
    SETTING_SUBCOMMAND_NAMES,
    SORT_DIRECTION_NAMES,
    CommandDefinition,
    CommandHandler,
    CommandRegistry,
    create_command_registry,
)

__all__ = [
    "API_KEY_SUBCOMMAND_NAMES",
    "COLUMN_SUBCOMMAND_NAMES",
    "DETAIL_SECTION_NAMES",
    "EXPORT_FORMAT_NAMES",
    "FILTER_SUBCOMMAND_NAMES",
    "PRESET_SUBCOMMAND_NAMES",
    "PROVIDER_SUBCOMMAND_NAMES",
    "SETTING_SUBCOMMAND_NAMES",
    "SORT_DIRECTION_NAMES",
    "CommandDefinition",
    "CommandHandler",
    "CommandRegistry",
    "create_command_registry",
]
