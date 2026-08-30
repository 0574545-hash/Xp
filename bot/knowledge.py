"""Загрузка базы знаний кофейни и форматирование справочных ответов."""

from __future__ import annotations

import json
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

KNOWLEDGE_PATH = Path(__file__).with_name("knowledge.json")

WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


def load(path: Path | str = KNOWLEDGE_PATH) -> dict[str, Any]:
    """Читает knowledge.json. Файл — единственный источник фактов для бота."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---- Форматирование блоков ответа -------------------------------------------------

def company_line(kb: dict) -> str:
    c = kb["company"]
    return f"«{c['name']}» — {c['kind']} на {c['address']}"


def address_text(kb: dict) -> str:
    c = kb["company"]
    return (
        f"📍 Мы находимся по адресу: {c['address']}.\n"
        f"Работаем {c['hours']['text']}.\n"
        f"Телефон: {c['phone']}"
    )


def hours_text(kb: dict, now: datetime | None = None) -> str:
    c = kb["company"]
    text = f"🕗 Работаем {c['hours']['text']}."
    status = open_status(kb, now)
    return f"{text}\n{status}" if status else text


def contacts_text(kb: dict) -> str:
    c = kb["company"]
    return (
        f"☎️ Телефон: {c['phone']}\n"
        f"📍 Адрес: {c['address']}\n"
        f"🕗 Режим работы: {c['hours']['text']}"
    )


def open_status(kb: dict, now: datetime | None = None) -> str:
    """«Сейчас открыто / закрыто» с учётом часового пояса кофейни."""
    hours = kb["company"]["hours"]
    tz = ZoneInfo(hours.get("timezone", "Europe/Moscow"))
    now = now.astimezone(tz) if now else datetime.now(tz)

    opens = _parse_time(hours["open"])
    closes = _parse_time(hours["close"])
    current = now.time()

    if opens <= current < closes:
        return f"Сейчас открыто — ждём вас до {hours['close']} ✅"
    if current < opens:
        return f"Сейчас закрыто, откроемся сегодня в {hours['open']} 🌅"
    return f"Сейчас закрыто, откроемся завтра в {hours['open']} 🌙"


def _parse_time(value: str) -> time:
    hh, mm = value.split(":")
    return time(int(hh), int(mm))


def menu_text(kb: dict) -> str:
    menu = kb["menu"]
    lines: list[str] = ["📋 <b>Меню</b>"]
    for category in menu["categories"]:
        emoji = category.get("emoji", "•")
        lines.append(f"\n{emoji} <b>{category['title']}</b>")
        for item in category["items"]:
            lines.append(f"  {item['name']} — {item['price']} ₽")
    for extra in menu.get("extras", []):
        lines.append(f"\n➕ {extra}")
    if menu.get("note"):
        lines.append(f"\n<i>{menu['note']}</i>")
    return "\n".join(lines)


def kids_menu_text(kb: dict) -> str:
    for category in kb["menu"]["categories"]:
        if "детск" in category["title"].lower():
            items = "\n".join(f"  {i['name']} — {i['price']} ₽" for i in category["items"])
            return f"🧒 <b>{category['title']}</b> ({len(category['items'])} позиций)\n{items}"
    return ""


def iter_menu_items(kb: dict):
    for category in kb["menu"]["categories"]:
        for item in category["items"]:
            yield category, item
