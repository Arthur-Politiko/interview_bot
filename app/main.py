import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiohttp
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.filters.command import CommandObject
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
INTERVIEW_PROMPT_PATH = BASE_DIR / "prompts" / "interview_prompt.txt"
PROVOCATEUR_PROMPT_PATH = BASE_DIR / "prompts" / "provocateur_prompt.txt"
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DS_API_KEY = os.getenv("DS_API_KEY", "")
DS_API_BASE_URL = os.getenv("DS_API_BASE_URL", "https://api.deepseek.com/v1")
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


class InterviewState:
    def __init__(self):
        self.step = 0
        self.answers = {}
        self.started_at = None
        self.history = []
        self.mode = "interviewer"

    def reset(self):
        self.step = 0
        self.answers = {}
        self.started_at = None
        self.history = []
        self.mode = "interviewer"


states = {}

QUESTIONS = [
    "Здравствуйте! Как к Вам обращаться?",
    "Из какого Вы города?",
    "Ваша мотивация изучения марксизма?",
    "Какие книги по марксизму вы читали?",
]

WELCOME_TEXT = (
    "Привет! Я помогу собрать краткую информацию о человеке для сообщества. "
    "Мы проведём короткое интервью из 4 вопросов."
)


def build_interview_prompt(history: list[dict], answers: dict, mode: str = "interviewer") -> str:
    history_text = "\n".join(
        f"{item['role']}: {item['content']}" for item in history
    )
    answers_text = json.dumps(answers, ensure_ascii=False, indent=2)

    prompt_path = INTERVIEW_PROMPT_PATH if mode == "interviewer" else PROVOCATEUR_PROMPT_PATH
    template = prompt_path.read_text(encoding="utf-8")
    return template.format(history_text=history_text, answers_text=answers_text)


def should_reply_in_provocateur_mode(text: str, history: list[dict]) -> bool:
    lowered = (text or "").strip().lower()
    if not lowered:
        return False

    if any(token in lowered for token in ["ты", "тво", "что ты", "как ты", "зачем", "почему", "ответ", "думай", "считаешь"]):
        return True

    if history and len(history) >= 2:
        return True

    return False


async def ask_llm_question(history: list[dict], answers: dict, mode: str = "interviewer") -> str:
    if not DS_API_KEY:
        return ""

    payload = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": "Ты — интервьюер для короткой беседы в Telegram." if mode == "interviewer" else "Ты — язвительный, но не оскорбительный провокатор для Telegram."},
            {"role": "user", "content": build_interview_prompt(history, answers, mode=mode)},
        ],
        "temperature": 0.7,
    }

    headers = {
        "Authorization": f"Bearer {DS_API_KEY}",
        "Content-Type": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{DS_API_BASE_URL}/chat/completions", headers=headers, json=payload) as response:
            if response.status != 200:
                return ""
            data = await response.json()
            return data["choices"][0]["message"]["content"].strip()


async def save_answers(user_id: int, answers: dict, started_at: Optional[datetime]) -> None:
    file_path = DATA_DIR / f"{user_id}.json"
    payload = {
        "user_id": user_id,
        "started_at": started_at.isoformat() if started_at else None,
        "completed_at": datetime.utcnow().isoformat(),
        "answers": answers,
    }
    with open(file_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


async def ask_next_question(state: InterviewState, message: types.Message) -> str:
    if DS_API_KEY:
        history = state.history + [
            {"role": "user", "content": message.text or ""},
        ]
        response = await ask_llm_question(history, state.answers, mode=state.mode)
        if response:
            return response

    if state.step < len(QUESTIONS):
        return QUESTIONS[state.step]
    return "Спасибо! Я сохранил ваши ответы."


@dp.message(Command("start"))
async def start_handler(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    state = states.get(user_id, InterviewState())
    state.reset()
    state.started_at = datetime.utcnow()
    states[user_id] = state

    initial_greeting = "Здравствуйте! Давайте начнём короткое интервью."
    state.history.append({"role": "assistant", "content": initial_greeting})
    await message.answer(WELCOME_TEXT)
    await message.answer(initial_greeting)
    state.step = 1


@dp.message(Command("mode"))
async def mode_handler(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    state = states.get(user_id)
    if not state:
        await message.answer("Сначала начните беседу командой /start")
        return

    args = command.args or ""
    mode = args.strip().lower()
    if mode not in {"interviewer", "provocateur"}:
        await message.answer("Доступные режимы: /mode interviewer или /mode provocateur")
        return

    state.mode = mode
    await message.answer(f"Режим изменён на: {mode}")


@dp.message()
async def handle_message(message: types.Message):
    user_id = message.from_user.id
    state = states.get(user_id)
    if not state:
        await message.answer("Начните с команды /start")
        return

    if not message.text:
        await message.answer("Пожалуйста, ответьте текстом.")
        return

    current_question = state.step
    state.answers[f"question_{current_question}"] = message.text
    state.history.append({"role": "user", "content": message.text})

    if state.mode == "provocateur":
        if should_reply_in_provocateur_mode(message.text, state.history):
            if DS_API_KEY:
                reply = await ask_llm_question(state.history, state.answers, mode=state.mode)
                if reply:
                    state.history.append({"role": "assistant", "content": reply})
                    await message.answer(reply)
                    return

            await message.answer("Слушай, если хочешь спорить — давай по делу, а не в пустоту.")
            return

        return

    next_step = current_question + 1
    if next_step < len(QUESTIONS):
        next_question = await ask_next_question(state, message)
        state.history.append({"role": "assistant", "content": next_question})
        await message.answer(next_question)
        state.step = next_step
    else:
        await message.answer("Спасибо! Я сохранил ваши ответы.")
        await save_answers(user_id, state.answers, state.started_at)
        state.reset()
        states.pop(user_id, None)


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
