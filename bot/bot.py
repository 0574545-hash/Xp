"""Telegram-бот кофейни «Бодрое утро».

Отвечает на вопросы клиентов по базе знаний (knowledge.json) и принимает
заявки на бронирование столика.

Запуск:  TELEGRAM_BOT_TOKEN=... python3 bot.py
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

import answers
import knowledge as kn

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("cafe-bot")

BTN_MENU = "📋 Меню"
BTN_HOURS = "🕗 Часы работы"
BTN_ADDRESS = "📍 Адрес"
BTN_BOOK = "🪑 Забронировать столик"
BTN_FAQ = "❓ Частые вопросы"

KB = kn.load()

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_MENU), KeyboardButton(text=BTN_HOURS)],
        [KeyboardButton(text=BTN_ADDRESS), KeyboardButton(text=BTN_BOOK)],
        [KeyboardButton(text=BTN_FAQ)],
    ],
    resize_keyboard=True,
    input_field_placeholder="Задайте вопрос о кофейне…",
)

phone_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📱 Отправить мой номер", request_contact=True)]],
    resize_keyboard=True,
    one_time_keyboard=True,
)

dp = Dispatcher()


def load_dotenv(path: Path = Path(__file__).with_name(".env")) -> None:
    """Минимальный разбор .env, чтобы не тянуть лишнюю зависимость."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


class Booking(StatesGroup):
    """Шаги заявки на бронь столика."""

    name = State()
    phone = State()
    when = State()


# ---- Команды и кнопки -------------------------------------------------------------

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        f"Доброе утро! ☕\nЯ бот кофейни «{KB['company']['name']}» — {KB['company']['address']}.\n\n"
        "Спрашивайте что угодно своими словами: про меню и цены, Wi-Fi, "
        "можно ли с собакой, безлактозное молоко, детское меню, режим работы.\n"
        "А ещё я приму заявку на бронь столика — /book.",
        reply_markup=main_keyboard,
    )


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "Что я умею:\n"
        "/menu — меню и цены\n"
        "/hours — режим работы\n"
        "/address — адрес и как нас найти\n"
        "/contacts — телефон и контакты\n"
        "/faq — частые вопросы\n"
        "/book — забронировать столик\n"
        "/cancel — отменить бронирование\n\n"
        "Или просто напишите вопрос обычным текстом.",
        reply_markup=main_keyboard,
    )


@dp.message(Command("menu"))
@dp.message(F.text == BTN_MENU)
async def cmd_menu(message: Message) -> None:
    await message.answer(kn.menu_text(KB), reply_markup=main_keyboard)


@dp.message(Command("hours"))
@dp.message(F.text == BTN_HOURS)
async def cmd_hours(message: Message) -> None:
    await message.answer(kn.hours_text(KB), reply_markup=main_keyboard)


@dp.message(Command("address"))
@dp.message(F.text == BTN_ADDRESS)
async def cmd_address(message: Message) -> None:
    await message.answer(kn.address_text(KB), reply_markup=main_keyboard)


@dp.message(Command("contacts"))
async def cmd_contacts(message: Message) -> None:
    await message.answer(kn.contacts_text(KB), reply_markup=main_keyboard)


@dp.message(Command("faq"))
@dp.message(F.text == BTN_FAQ)
async def cmd_faq(message: Message) -> None:
    lines = ["❓ <b>Частые вопросы</b>"]
    for entry in KB["faq"]:
        lines.append(f"\n<b>{entry['question']}</b>\n{entry['answer']}")
    await message.answer("\n".join(lines), reply_markup=main_keyboard)


# ---- Бронирование столика ---------------------------------------------------------

@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    if await state.get_state() is None:
        await message.answer("Сейчас нечего отменять 🙂", reply_markup=main_keyboard)
        return
    await state.clear()
    await message.answer("Бронирование отменил. Если что — я на связи ☕", reply_markup=main_keyboard)


@dp.message(Command("book"))
@dp.message(F.text == BTN_BOOK)
async def booking_start(message: Message, state: FSMContext) -> None:
    await state.set_state(Booking.name)
    await message.answer(
        "Забронируем столик 🪑\nКак вас зовут?\n\n<i>Отменить — /cancel</i>",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(Booking.name, F.text)
async def booking_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=message.text.strip())
    await state.set_state(Booking.phone)
    await message.answer("Оставьте телефон для подтверждения:", reply_markup=phone_keyboard)


@dp.message(Booking.phone, F.contact)
async def booking_phone_contact(message: Message, state: FSMContext) -> None:
    await _booking_save_phone(message, state, message.contact.phone_number)


@dp.message(Booking.phone, F.text)
async def booking_phone_text(message: Message, state: FSMContext) -> None:
    phone = message.text.strip()
    if len(re.sub(r"\D", "", phone)) < 10:
        await message.answer("Не похоже на номер телефона. Напишите его в формате +7 999 123-45-67:")
        return
    await _booking_save_phone(message, state, phone)


async def _booking_save_phone(message: Message, state: FSMContext, phone: str) -> None:
    await state.update_data(phone=phone)
    await state.set_state(Booking.when)
    await message.answer(
        "На какой день, время и сколько гостей?\n"
        "<i>Например: завтра в 10:00, 3 человека</i>",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(Booking.when, F.text)
async def booking_when(message: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()

    lines = [
        "🪑 <b>Новая заявка на бронь</b>",
        f"Имя: {data.get('name', '—')}",
        f"Телефон: {data.get('phone', '—')}",
        f"Когда: {message.text.strip()}",
    ]
    if message.from_user.username:
        lines.append(f"Гость в Telegram: @{message.from_user.username}")
    request = "\n".join(lines)

    admin_chat_id = os.getenv("ADMIN_CHAT_ID")
    delivered = False
    if admin_chat_id:
        try:
            await bot.send_message(admin_chat_id, request)
            delivered = True
        except Exception:  # заявку нельзя терять — пишем в лог и отвечаем гостю
            logger.exception("Не удалось отправить заявку администратору")
    else:
        logger.warning("ADMIN_CHAT_ID не задан, заявка только в логе:\n%s", request)

    reply = (
        "Заявку принял! ✅\n"
        f"{data.get('name', 'Гость')}, ждём вас: {message.text.strip()}.\n"
    )
    reply += (
        "Администратор перезвонит для подтверждения."
        if delivered
        else f"Чтобы подтвердить бронь наверняка, позвоните нам: {KB['company']['phone']}."
    )
    await message.answer(reply, reply_markup=main_keyboard)


@dp.message(Booking.name)
@dp.message(Booking.phone)
@dp.message(Booking.when)
async def booking_expects_text(message: Message) -> None:
    await message.answer("Напишите ответ текстом, пожалуйста 🙂")


# ---- Свободные вопросы ------------------------------------------------------------

@dp.message(F.text)
async def free_question(message: Message) -> None:
    reply = answers.answer(message.text, KB)
    logger.info("Вопрос: %r → интент: %s", message.text, reply.intent)
    await message.answer(reply.text, reply_markup=main_keyboard)


@dp.message()
async def unsupported(message: Message) -> None:
    await message.answer(
        "Я понимаю только текст 🙂 Напишите вопрос словами — например, «во сколько вы открываетесь?»",
        reply_markup=main_keyboard,
    )


async def main() -> None:
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit(
            "Не задан TELEGRAM_BOT_TOKEN. Получите токен у @BotFather и укажите его "
            "в переменной окружения или в файле bot/.env"
        )

    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await bot.set_my_commands(
        [
            BotCommand(command="menu", description="Меню и цены"),
            BotCommand(command="hours", description="Режим работы"),
            BotCommand(command="address", description="Адрес"),
            BotCommand(command="contacts", description="Контакты"),
            BotCommand(command="faq", description="Частые вопросы"),
            BotCommand(command="book", description="Забронировать столик"),
            BotCommand(command="help", description="Что умеет бот"),
        ]
    )
    logger.info("Бот запущен: %s", kn.company_line(KB))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
