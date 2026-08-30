"""Поиск ответа на вопрос клиента по базе знаний.

Логика полностью офлайновая: вопрос нормализуется, приводится к основам слов
и сопоставляется с ключевыми словами интентов и FAQ из knowledge.json.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

import knowledge as kn

# Слова, которые встречаются почти в любом вопросе и не помогают его различить.
STOPWORDS = {
    "а", "бы", "в", "вы", "да", "для", "до", "же", "и", "из", "или", "к", "как",
    "ко", "ли", "мне", "мы", "на", "не", "но", "ну", "о", "он", "от", "по", "при",
    "с", "так", "там", "то", "у", "что", "чтобы", "это", "я", "ваш", "вам",
    "есть", "быть", "мочь", "можно", "хочу", "хотеть", "скажи", "подскажи",
}

# Окончания отсекаются от длинных слов, чтобы «собакой» и «собака» совпали.
SUFFIXES = (
    "ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ое",
    "ее", "ые", "ие", "ой", "ей", "ом", "ем", "ах", "ях", "ов", "ев", "ий",
    "ый", "ую", "юю", "ть", "а", "я", "о", "е", "ы", "и", "у", "ю", "й", "ь",
)

PRICE_WORDS = ("сколько", "стоит", "стоимость", "цена", "цены", "почем", "прайс", "руб")


@dataclass
class Reply:
    """Ответ бота: текст и идентификатор сработавшего интента."""

    text: str
    intent: str


def normalize(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^0-9a-zа-я]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def stems(text: str) -> set[str]:
    return {stem(w) for w in normalize(text).split() if w not in STOPWORDS}


def _score(question: str, keywords: list[str]) -> float:
    """Фразы дают больший вес, чем отдельные слова: они точнее определяют тему."""
    normalized = normalize(question)
    question_stems = stems(question)
    score = 0.0
    for keyword in keywords:
        normalized_keyword = normalize(keyword)
        if not normalized_keyword:
            continue
        words = normalized_keyword.split()
        if len(words) > 1:
            if normalized_keyword in normalized:
                score += 1.5 * len(words)
        elif normalized_keyword in STOPWORDS:
            continue
        elif stem(normalized_keyword) in question_stems:
            score += 1.0
    return score


def _name_matches(normalized_name: str, normalized_question: str, question_stems: set[str]) -> bool:
    """Название найдено дословно или по основам значимых слов («облепихового чая»)."""
    if normalized_name in normalized_question:
        return True
    significant = [word for word in normalized_name.split() if len(word) >= 4]
    return bool(significant) and all(stem(word) in question_stems for word in significant)


def _overlaps(text: str, other: str, threshold: float = 0.4) -> bool:
    """Второй ответ не нужен, если он почти повторяет уже сказанное."""
    words = set(normalize(text).split())
    other_words = set(normalize(other).split())
    if not words:
        return True
    return len(words & other_words) / len(words) >= threshold


def find_menu_item(question: str, kb: dict) -> tuple[dict, dict] | None:
    """Ищет в вопросе позицию меню; при нескольких совпадениях берёт самое длинное."""
    normalized = normalize(question)
    question_stems = stems(question)
    best: tuple[dict, dict] | None = None
    best_length = 0
    for category, item in kn.iter_menu_items(kb):
        names = [item["name"], *item.get("aliases", [])]
        for name in names:
            normalized_name = normalize(name)
            if not normalized_name or len(normalized_name) <= best_length:
                continue
            if _name_matches(normalized_name, normalized, question_stems):
                best, best_length = (category, item), len(normalized_name)
    return best


def _menu_item_reply(category: dict, item: dict, kb: dict) -> Reply:
    text = f"{category.get('emoji', '•')} {item['name']} — {item['price']} ₽"
    if category["title"] in ("Кофе", "Чай"):
        for extra in kb["menu"].get("extras", []):
            text += f"\n➕ {extra}"
    return Reply(text, "price")


def _intents(kb: dict) -> list[tuple[str, list[str], Callable[[datetime | None], str]]]:
    """Встроенные интенты + вопросы из FAQ, приведённые к одному виду."""
    intents: list[tuple[str, list[str], Callable[[datetime | None], str]]] = [
        (
            "greeting",
            ["привет", "здравствуйте", "добрый день", "доброе утро", "добрый вечер", "хай", "ку"],
            lambda now: (
                f"Доброе утро в любое время суток! ☕\n{kn.company_line(kb)}.\n"
                "Спросите про меню, адрес, режим работы или бронь столика."
            ),
        ),
        (
            "thanks",
            ["спасибо", "благодарю", "спс", "супер", "отлично"],
            lambda now: "Пожалуйста! Будем рады видеть вас в «Бодром утре» ☕",
        ),
        (
            "address",
            ["адрес", "где", "находитесь", "как добраться", "добраться", "доехать", "дойти",
             "метро", "улица", "расположены", "локация", "ленина"],
            lambda now: kn.address_text(kb),
        ),
        (
            "hours",
            ["режим", "работаете", "работает", "часы работы", "график", "открыто", "закрыто",
             "открываетесь", "закрываетесь", "во сколько", "до скольки", "со скольки",
             "рано", "поздно", "выходные", "круглосуточно"],
            lambda now: kn.hours_text(kb, now),
        ),
        (
            "contacts",
            ["телефон", "позвонить", "номер", "контакты", "связаться", "созвониться"],
            lambda now: kn.contacts_text(kb),
        ),
        (
            "menu",
            ["меню", "цены", "прайс", "ассортимент", "стоимость", "сколько стоит",
             "кофе", "чай", "выпечка", "десерт", "завтрак", "поесть", "перекусить",
             "напитки", "еда", "что у вас есть"],
            lambda now: kn.menu_text(kb),
        ),
    ]

    for entry in kb["faq"]:
        keywords = list(entry.get("keywords", []))
        intents.append((f"faq:{entry['id']}", keywords, _faq_answer(kb, entry)))
    return intents


def _faq_answer(kb: dict, entry: dict) -> Callable[[datetime | None], str]:
    def answer(now: datetime | None) -> str:
        text = entry["answer"]
        if entry["id"] == "kids_menu":
            kids = kn.kids_menu_text(kb)
            if kids:
                text = f"{text}\n\n{kids}"
        return text

    return answer


def fallback_text(kb: dict) -> str:
    questions = "\n".join(f"• {entry['question']}" for entry in kb["faq"])
    return (
        "Не нашёл ответ на этот вопрос 🤔\n"
        "Вот о чём меня чаще всего спрашивают:\n"
        f"{questions}\n"
        "• Что в меню и сколько стоит?\n"
        "• Где вы находитесь и до скольки работаете?\n\n"
        f"А на всё остальное ответят по телефону {kb['company']['phone']}."
    )


def answer(question: str, kb: dict, now: datetime | None = None) -> Reply:
    """Главная точка входа: возвращает ответ на произвольный вопрос клиента."""
    normalized = normalize(question)
    if not normalized:
        return Reply(fallback_text(kb), "fallback")

    # Вопрос про конкретную позицию меню: «сколько стоит капучино», «латте».
    found = find_menu_item(question, kb)
    if found:
        category, item = found
        asks_price = any(word in normalized for word in PRICE_WORDS)
        item_words = len(normalize(item["name"]).split())
        if asks_price or len(normalized.split()) <= item_words + 1:
            return _menu_item_reply(category, item, kb)

    scored = []
    for intent, keywords, build in _intents(kb):
        score = _score(question, keywords)
        if score >= 1.0:
            scored.append((score, intent, build))
    scored.sort(key=lambda item: -item[0])

    if scored:
        # В одном сообщении часто спрашивают о двух вещах сразу
        # («во сколько открываетесь и есть ли вайфай») — отвечаем на обе темы,
        # но только если второй ответ добавляет новую информацию.
        best_score = scored[0][0]
        texts: list[str] = []
        intents: list[str] = []
        for score, intent, build in scored[:2]:
            if intents and score < max(1.0, best_score * 0.25):
                break
            text = build(now)
            # Два ответа с ценами подряд («детское меню» + всё меню) — перебор.
            if any(_overlaps(text, previous) or ("₽" in text and "₽" in previous) for previous in texts):
                continue
            texts.append(text)
            intents.append(intent)
        return Reply("\n\n".join(texts), "+".join(intents))

    if found:  # позицию узнали, но вопрос сформулирован иначе — покажем хотя бы цену
        category, item = found
        return _menu_item_reply(category, item, kb)

    return Reply(fallback_text(kb), "fallback")
