import unittest

from app.main import build_interview_prompt, should_reply_in_provocateur_mode


class LLMInterviewPromptTests(unittest.TestCase):
    def test_build_interview_prompt_includes_history_and_rules(self):
        history = [
            {"role": "user", "content": "Меня зовут Илья"},
            {"role": "assistant", "content": "Здравствуйте, Илья! Как к вам обращаться?"},
        ]
        answers = {"question_1": "Меня зовут Илья"}

        prompt = build_interview_prompt(history, answers)

        self.assertIn("интервьюер", prompt.lower())
        self.assertIn("один вопрос", prompt.lower())
        self.assertIn("Меня зовут Илья", prompt)
        self.assertIn("question_1", prompt)

    def test_provocateur_prompt_contains_provocation_rules(self):
        history = [{"role": "user", "content": "Ты вообще слушаешь?"}]
        prompt = build_interview_prompt(history, {}, mode="provocateur")

        self.assertIn("провокатор", prompt.lower())
        self.assertIn("прямые вопросы", prompt.lower())

    def test_provocateur_mode_replies_to_direct_questions(self):
        self.assertTrue(should_reply_in_provocateur_mode("Что ты думаешь об этом?", []))

    def test_provocateur_mode_skips_general_chat(self):
        self.assertFalse(should_reply_in_provocateur_mode("Сегодня прекрасная погода", []))


if __name__ == "__main__":
    unittest.main()
