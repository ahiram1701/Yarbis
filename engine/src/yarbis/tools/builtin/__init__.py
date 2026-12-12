"""Herramientas integradas."""

from yarbis.tools.base import ToolDefinition, ToolRegistry
from yarbis.tools.builtin.fs import edit_file, glob_files, grep, list_dir, read_file, write_file
from yarbis.tools.builtin.shell import shell
from yarbis.tools.builtin.web import web_fetch

BUILTIN_TOOLS: tuple[ToolDefinition, ...] = (
    read_file,
    list_dir,
    glob_files,
    grep,
    write_file,
    edit_file,
    shell,
    web_fetch,
)


def builtin_registry() -> ToolRegistry:
    return ToolRegistry(BUILTIN_TOOLS)


__all__ = ["BUILTIN_TOOLS", "builtin_registry"]
