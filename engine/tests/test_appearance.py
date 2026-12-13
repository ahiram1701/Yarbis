"""Personalizacion: validacion de apariencia y nombre del asistente en el prompt."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from yarbis.config import AppearanceSettings, Settings
from yarbis.core.prompts import system_prompt


def test_defaults_and_old_settings_without_appearance():
    settings = Settings.model_validate({})
    assert settings.appearance.preset == "yarbis" and settings.appearance.assistant_name == "Yarbis"


def test_accepts_emoji_and_small_images():
    assert AppearanceSettings(assistant_avatar="🦊").assistant_avatar == "🦊"
    png = "data:image/png;base64," + "A" * 1000
    assert AppearanceSettings(assistant_avatar=png).assistant_avatar == png


@pytest.mark.parametrize(
    "fields",
    [
        {"accent": "red"},
        {"accent": "#12345"},
        {"assistant_avatar": "data:image/svg+xml;base64,AAAA"},  # SVG puede llevar scripts
        {"assistant_avatar": "data:image/png;base64," + "A" * 200_000},
        {"assistant_avatar": "esto no es un emoji ni una imagen"},
        {"font_scale": 3},
        {"assistant_name": ""},
    ],
)
def test_rejects_invalid(fields):
    with pytest.raises(ValidationError):
        AppearanceSettings.model_validate(fields)


def test_assistant_name_reaches_the_prompt():
    assert system_prompt(workspace="/w", name="Jarvis").startswith("Eres Jarvis,")
    assert system_prompt(workspace="/w").startswith("Eres Yarbis,")
