from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

APP_DIRECTORY = Path(__file__).parent
STATIC_DIRECTORY = APP_DIRECTORY / "static"
TEMPLATE_DIRECTORY = APP_DIRECTORY / "templates"

templates = Jinja2Templates(directory=str(TEMPLATE_DIRECTORY))
static_files = StaticFiles(directory=str(STATIC_DIRECTORY))


_HUMANIZED_OVERRIDES = {"wont_fix": "Won’t Fix"}


def humanize(value: Any) -> str:
    text = str(value)
    if text in _HUMANIZED_OVERRIDES:
        return _HUMANIZED_OVERRIDES[text]
    return text.replace("_", " ").replace("-", " ").title()


def format_datetime(value: Any) -> str:
    return value.strftime("%d %b %Y, %H:%M UTC").lstrip("0")


templates.env.filters["humanize"] = humanize
templates.env.filters["datetime"] = format_datetime
