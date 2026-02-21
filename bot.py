#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from telethon.tl.functions.account import UpdateStatusRequest
import asyncio
import json
import os
import sys
import logging
from datetime import datetime
import urllib3
import signal
import io

from dotenv import load_dotenv
load_dotenv()

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    from telethon import TelegramClient, events
    import speech_recognition as sr
    from pydub import AudioSegment
    from groq import Groq
except ImportError:
    print("Устанавливаю библиотеки...")
    os.system("pip install telethon speechrecognition pydub pillow groq python-dotenv --break-system-packages")
    sys.exit(1)


# ================== ПЕРЕМЕННЫЕ ИЗ .ENV ==================
API_ID = int(os.getenv("API_ID"))
API_HASH = os.getenv("API_HASH")
PHONE = os.getenv("PHONE")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

DB_FILE = "telegram_history.json"
SESSION_NAME = "telegram_ai_session"

ENABLED = True
IGNORE_GROUPS = True
IGNORE_CHANNELS = True
DELAY_BEFORE_REPLY = 2

GROQ_MODEL = "llama-3.3-70b-versatile"
MAX_TOKENS = 1024
TEMPERATURE = 0.7


# ================== ЛОГИ ==================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('telegram_bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# ================== GROQ ==================
def initialize_groq():
    if not GROQ_API_KEY:
        print("❌ Нет GROQ_API_KEY в .env")
        sys.exit(1)

    return Groq(api_key=GROQ_API_KEY)


# ================== БД ==================
class Database:
    def __init__(self, filename):
        self.filename = filename
        self.data = self.load()

    def load(self):
        if os.path.exists(self.filename):
            with open(self.filename, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"conversations": {}}

    def save(self):
        with open(self.filename, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def add_message(self, chat_id, role, content):
        chat_id = str(chat_id)
        self.data["conversations"].setdefault(chat_id, [])
        self.data["conversations"][chat_id].append({
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat()
        })
        self.data["conversations"][chat_id] = self.data["conversations"][chat_id][-20:]
        self.save()

    def get_history(self, chat_id, limit=10):
        chat_id = str(chat_id)
        return self.data["conversations"].get(chat_id, [])[-limit:]


# ================== AI ==================
class AIHandler:
    def __init__(self, client):
        self.client = client
        self.system_prompt = (
            "ты обычный человек, общайся естественно, пиши с маленькой буквы, "
            "коротко и по делу, без эмодзи"
        )

    async def ask(self, text, history):
        messages = [{"role": "system", "content": self.system_prompt}]
        messages += history
        messages.append({"role": "user", "content": text})

        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: self.client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE
            )
        )

        return response.choices[0].message.content.strip()


# ================== TELEGRAM ==================
class TelegramBot:
    def __init__(self, groq_client):
        self.client = TelegramClient(SESSION_NAME, API_ID, API_HASH)
        self.db = Database(DB_FILE)
        self.ai = AIHandler(groq_client)
        self.me = None
        self.running = True

    async def keep_online(self):
        while self.running:
            try:
                await self.client(UpdateStatusRequest(offline=False))
                await asyncio.sleep(30)
            except:
                await asyncio.sleep(10)

    async def start(self):
        if not API_ID or not API_HASH or not PHONE:
            print("❌ Заполни API_ID API_HASH PHONE в .env")
            sys.exit(1)

        await self.client.start(phone=PHONE)
        self.me = await self.client.get_me()

        print("Бот запущен как", self.me.first_name)

        @self.client.on(events.NewMessage(incoming=True))
        async def handler(event):
            if event.sender_id == self.me.id:
                return
            if event.is_group and IGNORE_GROUPS:
                return

            text = event.raw_text
            if not text:
                return

            self.db.add_message(event.chat_id, "user", text)
            history = self.db.get_history(event.chat_id)

            async with self.client.action(event.chat_id, 'typing'):
                reply = await self.ai.ask(text, history)
                await asyncio.sleep(DELAY_BEFORE_REPLY)

            await event.reply(reply)
            self.db.add_message(event.chat_id, "assistant", reply)

        asyncio.create_task(self.keep_online())
        await self.client.run_until_disconnected()


# ================== MAIN ==================
def main():
    groq_client = initialize_groq()
    bot = TelegramBot(groq_client)
    asyncio.run(bot.start())


if __name__ == "__main__":
    main()