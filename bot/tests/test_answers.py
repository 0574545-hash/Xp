"""Тесты поиска ответов: проверяем, что бот узнаёт вопросы клиентов."""

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import answers  # noqa: E402
import knowledge as kn  # noqa: E402

MSK = ZoneInfo("Europe/Moscow")


class AnswerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = kn.load()

    def assert_intent(self, question: str, expected: str):
        reply = answers.answer(question, self.kb)
        self.assertEqual(reply.intent, expected, f"вопрос: {question!r} → {reply.text[:60]!r}")
        return reply

    def test_faq_questions_in_different_wordings(self):
        cases = {
            "faq:wifi": ["Есть ли Wi-Fi?", "у вас есть вайфай", "интернет ловит?", "какой пароль от сети"],
            "faq:pets": ["Можно с собакой?", "пускаете с животными?", "а если я с псом приду"],
            "faq:lactose_free": ["Есть ли безлактозное молоко?", "делаете на молоке без лактозы?"],
            "faq:booking": ["Бронирование столиков?", "можно забронировать стол", "хочу зарезервировать столик"],
            "faq:kids_menu": ["Есть ли детское меню?", "чем покормить ребенка", "что есть для детей"],
        }
        for intent, questions in cases.items():
            for question in questions:
                with self.subTest(question=question):
                    self.assert_intent(question, intent)

    def test_faq_answers_contain_facts(self):
        self.assertIn("бесплатн", self.assert_intent("wi-fi есть?", "faq:wifi").text.lower())
        self.assertIn("терраса", self.assert_intent("можно с собакой", "faq:pets").text.lower())
        self.assertIn("50", self.assert_intent("безлактозное молоко", "faq:lactose_free").text)
        self.assertIn("5 позиций", self.assert_intent("детское меню", "faq:kids_menu").text)

    def test_kids_menu_lists_five_items(self):
        text = self.assert_intent("что есть для детей", "faq:kids_menu").text
        for item in ("Панкейки", "Куриный суп", "Молочный коктейль", "Какао детское", "Фруктовая тарелка"):
            self.assertIn(item, text)

    def test_address_and_contacts(self):
        for question in ["Какой адрес?", "где вы находитесь", "как до вас добраться"]:
            with self.subTest(question=question):
                self.assertIn("Ленина 42", self.assert_intent(question, "address").text)
        self.assertIn("+7 (999) 123-45-67", self.assert_intent("дайте телефон", "contacts").text)

    def test_hours(self):
        for question in ["Режим работы?", "во сколько открываетесь", "до скольки работаете", "вы работаете в выходные?"]:
            with self.subTest(question=question):
                self.assertIn("7:00", self.assert_intent(question, "hours").text)

    def test_open_status_depends_on_time(self):
        self.assertIn("открыто", kn.open_status(self.kb, datetime(2026, 8, 30, 9, 0, tzinfo=MSK)))
        self.assertIn("откроемся сегодня", kn.open_status(self.kb, datetime(2026, 8, 30, 6, 0, tzinfo=MSK)))
        self.assertIn("откроемся завтра", kn.open_status(self.kb, datetime(2026, 8, 30, 23, 0, tzinfo=MSK)))

    def test_menu_and_prices(self):
        menu = self.assert_intent("покажите меню", "menu").text
        self.assertIn("Капучино — 190 ₽", menu)
        self.assertIn("Безлактозное молоко", menu)

        self.assertIn("190 ₽", self.assert_intent("сколько стоит капучино", "price").text)
        self.assertIn("210 ₽", self.assert_intent("латте", "price").text)
        self.assertIn("340 ₽", self.assert_intent("почем сырники", "price").text)
        self.assertIn("240 ₽", self.assert_intent("цена облепихового чая", "price").text)

    def test_price_answer_mentions_milk_surcharge_for_drinks(self):
        self.assertIn("Безлактозное", self.assert_intent("сколько стоит латте", "price").text)
        self.assertNotIn("Безлактозное", self.assert_intent("сколько стоит чизкейк", "price").text)

    def test_general_menu_question_beats_single_item(self):
        self.assert_intent("какой у вас кофе", "menu")
        self.assert_intent("что у вас есть из еды", "menu")

    def test_two_topics_in_one_message(self):
        reply = answers.answer("во сколько открываетесь и есть ли вайфай", self.kb)
        self.assertIn("hours", reply.intent)
        self.assertIn("faq:wifi", reply.intent)
        self.assertIn("7:00", reply.text)
        self.assertIn("Wi-Fi", reply.text)

    def test_second_answer_is_dropped_when_it_repeats_the_first(self):
        reply = self.assert_intent("адрес и телефон", "address")
        self.assertIn("Ленина 42", reply.text)
        self.assertIn("+7 (999) 123-45-67", reply.text)
        self.assertEqual(reply.text.count("Ленина 42"), 1)

    def test_greeting_and_thanks(self):
        self.assert_intent("Здравствуйте!", "greeting")
        self.assert_intent("спасибо большое", "thanks")

    def test_terrace_and_plant_milk_are_separate_topics(self):
        self.assert_intent("есть ли веранда", "faq:terrace")
        reply = self.assert_intent("а овсяное молоко есть?", "faq:plant_milk")
        self.assertIn("уточнить", reply.text)
        self.assert_intent("безлактозное молоко есть?", "faq:lactose_free")

    def test_facts_outside_knowledge_base_are_not_invented(self):
        for question in ["можно оплатить картой", "у вас есть парковка", "делаете доставку?"]:
            with self.subTest(question=question):
                self.assert_intent(question, "fallback")

    def test_unknown_question_falls_back_with_phone(self):
        reply = self.assert_intent("у вас есть парковка для машины?", "fallback")
        self.assertIn("+7 (999) 123-45-67", reply.text)
        self.assert_intent("", "fallback")

    def test_normalization_handles_case_and_yo(self):
        self.assertEqual(answers.normalize("Ещё  РАЗ, Wi-Fi!"), "еще раз wi fi")
        self.assertEqual(answers.stem("собакой"), "собак")


if __name__ == "__main__":
    unittest.main()
