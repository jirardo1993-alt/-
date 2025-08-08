import os
import logging
import sqlite3
import datetime
import matplotlib.pyplot as plt
import requests
from aiogram import Bot, Dispatcher, types
from aiogram.types import Message, InputFile, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils import executor
from dotenv import load_dotenv

# --- Загрузка окружения ---
load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

# --- Настройка логов ---
logging.basicConfig(level=logging.INFO)

# --- Инициализация бота ---
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher(bot)

# --- База данных ---
conn = sqlite3.connect("users.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY,
    weight REAL,
    height REAL,
    age INTEGER,
    gender TEXT,
    activity INTEGER
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    date TEXT,
    weight REAL,
    waist REAL,
    chest REAL,
    hips REAL
)
""")
conn.commit()

# --- Главное меню ---
def main_menu():
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("💬 Общение с ботом"))
    kb.add(KeyboardButton("🍽 Расчёт КБЖУ"), KeyboardButton("📅 План питания"))
    kb.add(KeyboardButton("📈 Прогресс"), KeyboardButton("📊 График веса"))
    return kb

# --- GPT через OpenRouter (Gemini) ---
async def get_gpt_response(user_message):
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "google/gemini-pro-1.5",
        "messages": [
            {"role": "system", "content": "Ты — опытный эксперт по спортивной нутрициологии и фитнесу. Опираешься на научную литературу."},
            {"role": "user", "content": user_message}
        ],
        "max_tokens": 5000
    }
    response = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)
    if response.status_code == 200:
        return response.json()["choices"][0]["message"]["content"]
    else:
        return f"Ошибка при запросе к ИИ: {response.text}"

# --- КБЖУ ---
def calculate_kbju(weight, height, age, gender, activity_level):
    if gender.lower() == "м":
        bmr = 10 * weight + 6.25 * height - 5 * age + 5
    else:
        bmr = 10 * weight + 6.25 * height - 5 * age - 161

    activity_map = {1: 1.2, 2: 1.375, 3: 1.55, 4: 1.725, 5: 1.9}
    calories = int(bmr * activity_map.get(activity_level, 1.2))

    protein = round((calories * 0.3) / 4, 1)
    fat = round((calories * 0.3) / 9, 1)
    carbs = round((calories * 0.4) / 4, 1)

    return calories, protein, fat, carbs

# --- План питания ---
def generate_meal_plan(calories):
    protein = round((calories * 0.3) / 4)
    fat = round((calories * 0.3) / 9)
    carbs = round((calories * 0.4) / 4)
    return (
        f"🍽 *План питания* на {calories} ккал:\n\n"
        f"🍳 Завтрак: овсянка, омлет, банан\n"
        f"🥗 Обед: куриная грудка, гречка, салат\n"
        f"🥪 Перекус: творог, орехи\n"
        f"🍲 Ужин: рыба на пару, овощи\n\n"
        f"*КБЖУ*: Б {protein}г / Ж {fat}г / У {carbs}г"
    )

# --- Работа с профилем ---
def save_profile(user_id, weight, height, age, gender, activity):
    cursor.execute("""
    INSERT INTO profiles (user_id, weight, height, age, gender, activity)
    VALUES (?, ?, ?, ?, ?, ?)
    ON CONFLICT(user_id) DO UPDATE SET
    weight=excluded.weight, height=excluded.height,
    age=excluded.age, gender=excluded.gender, activity=excluded.activity
    """, (user_id, weight, height, age, gender, activity))
    conn.commit()

def get_profile(user_id):
    cursor.execute("SELECT weight, height, age, gender, activity FROM profiles WHERE user_id=?", (user_id,))
    return cursor.fetchone()

# --- Прогресс ---
def add_progress(user_id, weight, waist, chest, hips):
    date = datetime.date.today().isoformat()
    cursor.execute("""
    INSERT INTO progress (user_id, date, weight, waist, chest, hips)
    VALUES (?, ?, ?, ?, ?, ?)
    """, (user_id, date, weight, waist, chest, hips))
    conn.commit()

def get_progress(user_id):
    cursor.execute("SELECT date, weight, waist, chest, hips FROM progress WHERE user_id=? ORDER BY date", (user_id,))
    return cursor.fetchall()

def generate_progress_chart(user_id):
    data = get_progress(user_id)
    if not data:
        return None

    dates = [d[0] for d in data]
    weights = [d[1] for d in data]

    plt.figure(figsize=(6, 4))
    plt.plot(dates, weights, marker="o", color="blue")
    plt.title("Прогресс веса 📊")
    plt.xlabel("Дата")
    plt.ylabel("Вес (кг)")
    plt.grid(True)
    plt.tight_layout()

    chart_path = f"progress_{user_id}.png"
    plt.savefig(chart_path)
    plt.close()
    return chart_path

# --- Команды ---
@dp.message_handler(commands=["start"])
async def start_cmd(message: Message):
    await message.answer(
        "👋 Привет! Я твой фитнес-ассистент!\n"
        "Выбери действие ниже:",
        reply_markup=main_menu()
    )

@dp.message_handler(lambda m: m.text == "🍽 Расчёт КБЖУ")
async def kbju_btn(message: Message):
    profile = get_profile(message.from_user.id)
    if profile:
        w, h, a, g, act = profile
        calories, p, f, c = calculate_kbju(w, h, a, g, act)
        await message.answer(f"🔥 *Твоя норма:*\nКкал: {calories}\nБ: {p}г\nЖ: {f}г\nУ: {c}г", parse_mode="Markdown")
    else:
        await message.answer("❗ Сначала задай профиль через /setprofile", reply_markup=main_menu())

@dp.message_handler(lambda m: m.text == "📅 План питания")
async def plan_btn(message: Message):
    profile = get_profile(message.from_user.id)
    if profile:
        w, h, a, g, act = profile
        calories, _, _, _ = calculate_kbju(w, h, a, g, act)
        await message.answer(generate_meal_plan(calories), parse_mode="Markdown")
    else:
        await message.answer("❗ Сначала задай профиль через /setprofile", reply_markup=main_menu())

@dp.message_handler(lambda m: m.text == "📈 Прогресс")
async def progress_btn(message: Message):
    data = get_progress(message.from_user.id)
    if not data:
        await message.answer("Нет данных о прогрессе 📉", reply_markup=main_menu())
        return
    text = "📈 *Прогресс:*\n" + "\n".join(
        [f"{d} — Вес: {w} кг, Талия: {wa} см, Грудь: {c} см, Бёдра: {h} см"
         for d, w, wa, c, h in data]
    )
    await message.answer(text, parse_mode="Markdown", reply_markup=main_menu())

@dp.message_handler(lambda m: m.text == "📊 График веса")
async def stats_btn(message: Message):
    chart_path = generate_progress_chart(message.from_user.id)
    if chart_path:
        await message.answer_photo(InputFile(chart_path), reply_markup=main_menu())
        os.remove(chart_path)
    else:
        await message.answer("Нет данных для графика 📉", reply_markup=main_menu())

@dp.message_handler(lambda m: m.text == "💬 Общение с ботом")
async def chat_mode(message: Message):
    await message.answer("💬 Напиши мне любой вопрос о питании, тренировках или здоровье!", reply_markup=main_menu())

@dp.message_handler()
async def chat_handler(message: Message):
    reply = await get_gpt_response(message.text)
    await message.answer(reply, reply_markup=main_menu())

if __name__ == "__main__":
    executor.start_polling(dp, skip_updates=True)
