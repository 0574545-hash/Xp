"""Проверка ответов бота без Telegram: python3 demo.py [вопрос]

Без аргументов запускает диалог в консоли — удобно проверять базу знаний
после правок knowledge.json.
"""

import re
import sys

import answers
import knowledge as kn


def strip_html(text: str) -> str:
    return re.sub(r"</?[a-z]+>", "", text)


def main() -> None:
    kb = kn.load()
    if len(sys.argv) > 1:
        print(strip_html(answers.answer(" ".join(sys.argv[1:]), kb).text))
        return

    print(f"Бот кофейни «{kb['company']['name']}». Пустая строка — выход.\n")
    while True:
        try:
            question = input("Вы: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        reply = answers.answer(question, kb)
        print(f"Бот [{reply.intent}]: {strip_html(reply.text)}\n")


if __name__ == "__main__":
    main()
