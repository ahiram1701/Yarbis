"""Personalizacion: validacion de apariencia y nombre del asistente en el prompt."""

from __future__ import annotations

import io

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from yarbis.api.app import create_app
from yarbis.config import AppearanceSettings, Settings
from yarbis.core.prompts import system_prompt


def test_defaults_and_old_settings_without_appearance():
    settings = Settings.model_validate({})
    assert settings.appearance.preset == "oceano" and settings.appearance.assistant_name == "Yarbis"


def test_untouched_old_look_moves_to_oceano_but_choices_stay():
    # Guardado con 2.2/2.3 sin tocar la apariencia (solo nombre o avatar): pasa a Oceano.
    old = {"theme": "system", "preset": "yarbis", "accent": None, "assistant_name": "Jarvis"}
    look = Settings.model_validate({"appearance": old}).appearance
    assert look.preset == "oceano" and look.assistant_name == "Jarvis"
    # Quien cambio algo conserva su eleccion.
    for touched in ({**old, "theme": "dark"}, {**old, "accent": "#2563eb"}, {**old, "preset": "bosque"}):
        assert Settings.model_validate({"appearance": touched}).appearance.preset == touched["preset"]
    # Y elegir Terracota (preset "yarbis") despues de 2.4 se respeta.
    chosen = Settings.model_validate({"appearance": {"preset": "yarbis", "defaults_version": 2}})
    assert chosen.appearance.preset == "yarbis"
    assert Settings.model_validate(chosen.model_dump()).appearance.preset == "yarbis"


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
        {"chat_background_image": "data:image/svg+xml;base64,AAAA"},
        {"chat_background_image": "data:image/webp;base64," + "A" * 800_000},
        {"chat_background_dim": 95},
        {"theme_dark_from": "25:00"},
        {"preset": "inventado"},
    ],
)
def test_rejects_invalid(fields):
    with pytest.raises(ValidationError):
        AppearanceSettings.model_validate(fields)


def test_assistant_name_reaches_the_prompt():
    assert system_prompt(workspace="/w", name="Jarvis").startswith("Eres Jarvis,")
    assert system_prompt(workspace="/w").startswith("Eres Yarbis,")


# ------------------------------------------------------------------ icono de la app


AUTH = {"Authorization": "Bearer t"}


def png(width: int, height: int | None = None, fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (width, height or width), (201, 100, 66, 255)).save(out, format=fmt)
    return out.getvalue()


@pytest.fixture
async def icon_client(make_runtime):
    runtime = await make_runtime()
    app = create_app(runtime, token="t")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as client:
        yield client


async def test_app_icon_upload_manifest_and_reset(icon_client):
    # Sin icono propio: el manifest usa los iconos del instalador (publico, sin token).
    manifest = (await icon_client.get("/manifest.json")).json()
    assert manifest["icons"][0]["src"] == "/icons/icon-256.png"
    assert (await icon_client.get("/app-icon-512.png")).status_code == 404

    files = {"file": ("icon.png", png(512), "image/png")}
    assert (await icon_client.put("/api/appearance/icon", files=files)).status_code == 401
    status = (await icon_client.put("/api/appearance/icon", files=files, headers=AUTH)).json()
    assert status["custom"] is True and status["version"]

    for size in (192, 512):
        response = await icon_client.get(f"/app-icon-{size}.png")
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        assert Image.open(io.BytesIO(response.content)).size == (size, size)
    manifest = (await icon_client.get("/manifest.json")).json()
    assert manifest["icons"][1]["src"] == f"/app-icon-512.png?v={status['version']}"
    assert manifest["name"] == "Yarbis" and manifest["theme_color"] == "#0891b2"

    assert (await icon_client.delete("/api/appearance/icon", headers=AUTH)).json()["custom"] is False
    assert (await icon_client.get("/app-icon-512.png")).status_code == 404


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (png(512, 400), "cuadrado"),
        (png(32), "entre"),
        (png(2048), "entre"),
        (b"<svg/>", "PNG"),
        (b"\xff\xd8" + b"0" * 100, "PNG"),
    ],
)
async def test_app_icon_rejects_invalid(icon_client, data, message):
    response = await icon_client.put(
        "/api/appearance/icon", files={"file": ("x.png", data, "image/png")}, headers=AUTH
    )
    assert response.status_code == 422 and message in response.json()["detail"]


def test_new_looks_and_background():
    look = AppearanceSettings(
        preset="oled",
        theme="schedule",
        theme_dark_from="21:30",
        chat_background="image",
        chat_background_image="data:image/webp;base64," + "A" * 4000,
        animations="subtle",
    )
    assert (look.preset, look.theme, look.chat_background, look.animations) == (
        "oled",
        "schedule",
        "image",
        "subtle",
    )
    # Sin imagen, el fondo "image" vuelve a liso en vez de quedar vacio.
    assert AppearanceSettings(chat_background="image").chat_background == "plain"


def test_holo_look_with_boot_and_sounds():
    look = AppearanceSettings(preset="holo", ui_feedback="both")
    assert (look.preset, look.boot_animation, look.ui_feedback) == ("holo", True, "both")
    # Por defecto: arranque activado (solo se ve con Holograma), sonidos apagados.
    defaults = AppearanceSettings()
    assert defaults.boot_animation and defaults.ui_feedback == "off"


def test_old_sound_switch_becomes_feedback_mode():
    # 2.9 guardaba ui_sounds (si/no); 2.10 lo convierte en un modo.
    assert AppearanceSettings.model_validate({"ui_sounds": True}).ui_feedback == "sound"
    assert AppearanceSettings.model_validate({"ui_sounds": False}).ui_feedback == "off"
    with pytest.raises(ValidationError):
        AppearanceSettings(ui_feedback="fuerte")  # pyright: ignore[reportArgumentType]


def test_holo_hue_intensity_and_motion():
    defaults = AppearanceSettings()
    assert (defaults.holo_hue, defaults.holo_intensity, defaults.holo_motion) == ("cian", "media", True)
    look = AppearanceSettings(preset="holo", holo_hue="ambar", holo_intensity="alta", holo_motion=False)
    assert (look.holo_hue, look.holo_intensity, look.holo_motion) == ("ambar", "alta", False)
    with pytest.raises(ValidationError):
        AppearanceSettings(holo_hue="morado")  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValidationError):
        AppearanceSettings(holo_intensity="maxima")  # pyright: ignore[reportArgumentType]


def test_live_avatars():
    for style in ("nucleo", "ondas", "particulas", "anillos"):
        assert AppearanceSettings(assistant_avatar=f"live:{style}").assistant_avatar == f"live:{style}"
    with pytest.raises(ValidationError):
        AppearanceSettings(assistant_avatar="live:otro")
