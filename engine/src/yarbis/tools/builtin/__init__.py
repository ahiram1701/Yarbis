"""Herramientas integradas."""

from yarbis.tools.base import ToolDefinition, ToolRegistry
from yarbis.tools.builtin.agents import list_agents, spawn_agent, wait_agents
from yarbis.tools.builtin.artifacts import artifact
from yarbis.tools.builtin.attachments import attachment_read, attachment_search
from yarbis.tools.builtin.automations import automation_list, automation_pause, automation_propose
from yarbis.tools.builtin.browser import (
    browser_click,
    browser_navigate,
    browser_screenshot,
    browser_snapshot,
    browser_type,
)
from yarbis.tools.builtin.computer import (
    computer_click,
    computer_focus,
    computer_key,
    computer_open,
    computer_screenshot,
    computer_scroll,
    computer_type,
)
from yarbis.tools.builtin.followups import (
    followup_cancel,
    followup_complete,
    followup_create,
    followup_list,
    followup_update,
)
from yarbis.tools.builtin.forge import forge_list, forge_propose_tool
from yarbis.tools.builtin.fs import edit_file, glob_files, grep, list_dir, read_file, write_file
from yarbis.tools.builtin.git import git, git_commit
from yarbis.tools.builtin.images import image_generate
from yarbis.tools.builtin.memory import memory_save, memory_search, todo_write
from yarbis.tools.builtin.projects import project_search
from yarbis.tools.builtin.python import python_exec
from yarbis.tools.builtin.shell import shell
from yarbis.tools.builtin.skills import use_skill
from yarbis.tools.builtin.web import web_fetch, web_search

BUILTIN_TOOLS: tuple[ToolDefinition, ...] = (
    read_file,
    list_dir,
    attachment_read,
    attachment_search,
    glob_files,
    grep,
    write_file,
    edit_file,
    shell,
    python_exec,
    image_generate,
    web_search,
    web_fetch,
    git,
    git_commit,
    memory_save,
    memory_search,
    todo_write,
    followup_create,
    followup_list,
    followup_update,
    followup_cancel,
    followup_complete,
    automation_propose,
    automation_list,
    automation_pause,
    spawn_agent,
    wait_agents,
    list_agents,
    forge_propose_tool,
    forge_list,
    use_skill,
    project_search,
    artifact,
    browser_navigate,
    browser_snapshot,
    browser_click,
    browser_type,
    browser_screenshot,
    computer_screenshot,
    computer_click,
    computer_type,
    computer_key,
    computer_scroll,
    computer_open,
    computer_focus,
)


def builtin_registry() -> ToolRegistry:
    return ToolRegistry(BUILTIN_TOOLS)


__all__ = ["BUILTIN_TOOLS", "builtin_registry"]
