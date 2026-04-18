import asyncio
import os
import aiosqlite
from datetime import datetime

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from dotenv import load_dotenv

# ================== CONFIG ==================
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

DB_NAME = "finance.db"
CURRENCY = "₸"

bot = Bot(token=TOKEN)
dp = Dispatcher()

# ================== FSM ==================
class AddOperation(StatesGroup):
    amount = State()
    category = State()
    type = State()

# ================== KEYBOARDS ==================
def dashboard_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="➕ Доход", callback_data="income"),
            InlineKeyboardButton(text="➖ Расход", callback_data="expense")
        ],
        [
            InlineKeyboardButton(text="🧾 Последние", callback_data="last"),
            InlineKeyboardButton(text="📊 Статистика", callback_data="stats")
        ],
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data="refresh")
        ]
    ])

def categories_kb():
    categories = [
        "🍔 Еда",
        "🚕 Транспорт",
        "🏠 Жильё",
        "🎮 Развлечения",
        "🛒 Покупки",
        "💼 Работа",
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=c, callback_data=c)] for c in categories]
    )

# ================== DATABASE ==================
async def init_db():
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS operations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                type TEXT,
                amount REAL,
                category TEXT,
                date TEXT
            )
        """)
        await db.commit()

async def add_operation(user_id, type_, amount, category):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO operations (user_id, type, amount, category, date) VALUES (?, ?, ?, ?, ?)",
            (user_id, type_, amount, category, datetime.now().strftime("%Y-%m-%d %H:%M"))
        )
        await db.commit()

async def get_balance(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cur = await db.execute("""
            SELECT type, SUM(amount)
            FROM operations
            WHERE user_id = ?
            GROUP BY type
        """, (user_id,))
        rows = await cur.fetchall()

    income = sum(r[1] for r in rows if r[0] == "income")
    expense = sum(r[1] for r in rows if r[0] == "expense")
    return income, expense, income - expense

async def get_last_operations(user_id, limit=5):
    async with aiosqlite.connect(DB_NAME) as db:
        cur = await db.execute("""
            SELECT type, amount, category, date
            FROM operations
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (user_id, limit))
        return await cur.fetchall()

# ================== DASHBOARD ==================
async def render_dashboard(user_id):
    income, expense, balance = await get_balance(user_id)

    mood = "🟢 Отлично держишься" if balance >= 0 else "🔴 Стоит сократить расходы"

    return (
        "💰 *Финансовый дашборд*\n\n"
        f"➕ Доходы: `{income} {CURRENCY}`\n"
        f"➖ Расходы: `{expense} {CURRENCY}`\n\n"
        f"💼 *Баланс:* `{balance} {CURRENCY}`\n"
        f"{mood}\n\n"
        "👇 Выбери действие"
    )

# ================== HANDLERS ==================
@dp.message(Command("start"))
async def start(message: types.Message):
    await message.answer(
        await render_dashboard(message.from_user.id),
        parse_mode="Markdown",
        reply_markup=dashboard_kb()
    )

@dp.callback_query(F.data == "refresh")
async def refresh(callback: types.CallbackQuery):
    await callback.message.edit_text(
        await render_dashboard(callback.from_user.id),
        parse_mode="Markdown",
        reply_markup=dashboard_kb()
    )
    await callback.answer("Обновлено")

@dp.callback_query(F.data.in_(["income", "expense"]))
async def choose_type(callback: types.CallbackQuery, state: FSMContext):
    await state.update_data(type=callback.data)
    await state.set_state(AddOperation.amount)
    await callback.message.answer("✍️ Введите сумму:")
    await callback.answer()

@dp.message(AddOperation.amount)
async def get_amount(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        data = await state.get_data()

        if data["type"] == "income":
            await add_operation(message.from_user.id, "income", amount, "Доход")
            await state.clear()
            await message.answer(
                "✅ Доход добавлен",
                reply_markup=dashboard_kb()
            )
            return

        await state.update_data(amount=amount)
        await state.set_state(AddOperation.category)
        await message.answer("🧾 Выберите категорию:", reply_markup=categories_kb())

    except ValueError:
        await message.answer("⚠️ Введите число")

@dp.callback_query(AddOperation.category)
async def get_category(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await add_operation(callback.from_user.id, "expense", data["amount"], callback.data)
    await state.clear()

    await callback.message.answer(
        "❌ Расход добавлен",
        reply_markup=dashboard_kb()
    )
    await callback.answer()

@dp.callback_query(F.data == "last")
async def last_ops(callback: types.CallbackQuery):
    ops = await get_last_operations(callback.from_user.id)

    if not ops:
        text = "🧾 Операций пока нет"
    else:
        text = "🧾 *Последние операции*\n\n"
        for t, a, c, d in ops:
            sign = "+" if t == "income" else "-"
            text += f"{sign}{a} {CURRENCY} — {c}\n"

    await callback.message.answer(text, parse_mode="Markdown", reply_markup=dashboard_kb())
    await callback.answer()

@dp.callback_query(F.data == "stats")
async def stats(callback: types.CallbackQuery):
    income, expense, balance = await get_balance(callback.from_user.id)
    await callback.message.answer(
        "📊 *Общая статистика*\n\n"
        f"➕ Доходы: `{income} {CURRENCY}`\n"
        f"➖ Расходы: `{expense} {CURRENCY}`\n"
        f"💰 Баланс: `{balance} {CURRENCY}`",
        parse_mode="Markdown",
        reply_markup=dashboard_kb()
    )
    await callback.answer()

# ================== START ==================
async def main():
    await init_db()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
