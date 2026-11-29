import asyncio
import json
import os
from dotenv import load_dotenv

loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

from pyrogram import Client, filters
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
import yt_dlp

load_dotenv(override=True)


def get_env_var(var_name: str, default: str = "", is_int: bool = False):
    val = os.getenv(var_name, default).strip()
    if not val:
        raise ValueError(
            f"CRITICAL ERROR: Environment variable '{var_name}' is missing or"
            " empty."
        )
    return int(val) if is_int else val


try:
    API_ID = get_env_var("API_ID", is_int=True)
    API_HASH = get_env_var("API_HASH")
    BOT_TOKEN = get_env_var("BOT_TOKEN")
    ADMIN_ID = get_env_var("ADMIN_ID", is_int=True)
except ValueError as e:
    print(e)
    exit(1)

DOWNLOADS_DIR = "downloads"
CONFIG_FILE = "bot_config.json"

os.makedirs(DOWNLOADS_DIR, exist_ok=True)


def load_config() -> dict:
    default_config = {
        "welcome_text": (
            "أهلاً بك في بوت تحميل الصوتيات!\n"
            "استخدم أمر (بحث) أو (يوت) متبوعاً باسم"
            " الأغنية أو الرابط.\nمثال: بحث عمرو دياب"
        ),
        "commands": {},
        "buttons": [],
    }
    if not os.path.exists(CONFIG_FILE):
        save_config(default_config)
        return default_config
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                default_config.update(data)
            return default_config
    except Exception:
        return default_config


def save_config(data: dict) -> None:
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cleanup_downloads() -> None:
    try:
        for file in os.listdir(DOWNLOADS_DIR):
            file_path = os.path.join(DOWNLOADS_DIR, file)
            if os.path.isfile(file_path):
                os.remove(file_path)
    except Exception as e:
        print(f"[CLEANUP ERROR] {e}")


def build_welcome_keyboard(config: dict) -> InlineKeyboardMarkup | None:
    rows = []
    for idx, btn in enumerate(config.get("buttons", [])):
        label = str(btn.get("label", "زر"))
        btn_type = btn.get("type", "url")
        value = str(btn.get("value", ""))
        if btn_type == "url" and value.startswith(("http://", "https://")):
            rows.append([InlineKeyboardButton(label, url=value)])
        else:
            rows.append(
                [
                    InlineKeyboardButton(
                        label, callback_data=f"dyn_btn:{idx}"
                    )
                ]
            )
    return InlineKeyboardMarkup(rows) if rows else None


def is_admin(_, __, message: Message) -> bool:
    return bool(message.from_user and message.from_user.id == ADMIN_ID)


admin_filter = filters.create(is_admin)

bot = Client(
    "music_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN
)


def download_youtube_mp3(query: str) -> dict:
    cleanup_downloads()
    target = (
        query
        if query.startswith(("http://", "https://"))
        else f"ytsearch1:{query}"
    )
    ydl_opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "quiet": True,
        "socket_timeout": 30,
        "retries": 5,
        "ffmpeg_location": ".",
        "outtmpl": f"{DOWNLOADS_DIR}/%(id)s.%(ext)s",
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "128",
            }
        ],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(target, download=False)
        if "entries" in info and info["entries"]:
            info = info["entries"][0]

        ydl.download([info.get("webpage_url") or target])
        file_path = f"{DOWNLOADS_DIR}/{info['id']}.mp3"

        return {
            "title": info.get("title", "مقطع صوتي"),
            "duration": int(info.get("duration") or 0),
            "file_path": file_path,
        }


@bot.on_message(filters.command(["start", "help"]))
async def welcome_command(_, message: Message):
    config = load_config()
    text = config["welcome_text"]
    if config.get("commands"):
        custom_list = "\n".join(
            f"• {cmd}" for cmd in config["commands"].keys()
        )
        text += f"\n\nالأوامر الإضافية المتاحة:\n{custom_list}"
    keyboard = build_welcome_keyboard(config)
    await message.reply_text(text, reply_markup=keyboard)


@bot.on_callback_query(filters.regex(r"^dyn_btn:(\d+)$"))
async def dynamic_button_callback(_, query: CallbackQuery):
    idx = int(query.matches[0].group(1))
    config = load_config()
    buttons = config.get("buttons", [])
    if 0 <= idx < len(buttons):
        await query.answer(str(buttons[idx].get("value", "")), show_alert=True)
    else:
        await query.answer("الزر غير متاح.", show_alert=True)


@bot.on_message(filters.command(["بحث", "يوت"], prefixes=["/", ""]))
async def download_command(_, message: Message):
    if not message.text:
        return
    parts = message.text.strip().split(None, 1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text("اكتب اسم المقطع أو الرابط بعد أمر بحث أو يوت.")
        return

    query = parts[1].strip()
    print(f"[LOG] Received query: {query}")
    status = await message.reply_text("جاري البحث والتحميل...")
    try:
        data = await asyncio.to_thread(download_youtube_mp3, query)
        await status.edit_text("جاري إرسال ملف MP3...")
        await message.reply_audio(
            audio=data["file_path"],
            title=data["title"],
            duration=data["duration"],
        )
        await status.delete()
        cleanup_downloads()
    except Exception as e:
        print(f"[ERROR] {e}")
        await status.edit_text(f"حدث خطأ أثناء التحميل: {e}")


@bot.on_message(filters.command("admin") & admin_filter)
async def admin_panel(_, message: Message):
    config = load_config()
    panel_text = (
        "لوحة تحكم المطور:\n\n"
        "1. إضافة/تعديل أمر مخصص:\n/addcmd اسم_الأمر | نص الرد\n\n"
        "2. حذف أمر مخصص:\n/delcmd اسم_الأمر\n\n"
        "3. إضافة زر لقائمة الترحيب (رابط أو رسالة منبثقة):\n/addbtn نص_الزر |"
        " الرابط_أو_الرسالة\n\n"
        "4. حذف زر برقم ترتيبه (يبدأ من 1):\n/delbtn رقم_الزر\n\n"
        "5. تعديل رسالة الترحيب:\n/setwelcome نص الترحيب الجديد\n\n"
        "6. تنظيف مجلد التحميلات يدوياً:\n/clean\n\n"
        f"الأوامر المخصصة الحالية: {len(config.get('commands', {}))}\n"
        f"الأزرار الحالية: {len(config.get('buttons', []))}"
    )
    await message.reply_text(panel_text)


@bot.on_message(filters.command("addcmd") & admin_filter)
async def add_custom_command(_, message: Message):
    if not message.text:
        return
    parts = message.text.split(None, 1)
    if len(parts) < 2 or "|" not in parts[1]:
        await message.reply_text("الصيغة الصحيحة:\n/addcmd اسم_الأمر | نص الرد")
        return
    cmd_name, reply_text = [x.strip() for x in parts[1].split("|", 1)]
    cmd_name = cmd_name.lstrip("/")
    if not cmd_name or not reply_text:
        await message.reply_text("اسم الأمر ونص الرد مطلوبان.")
        return
    config = load_config()
    config["commands"][cmd_name] = reply_text
    save_config(config)
    await message.reply_text(f"تم حفظ الأمر {cmd_name} بنجاح.")


@bot.on_message(filters.command("delcmd") & admin_filter)
async def delete_custom_command(_, message: Message):
    if not message.text:
        return
    parts = message.text.split(None, 1)
    if len(parts) < 2:
        await message.reply_text("الصيغة الصحيحة:\n/delcmd اسم_الأمر")
        return
    cmd_name = parts[1].strip().lstrip("/")
    config = load_config()
    if cmd_name in config["commands"]:
        del config["commands"][cmd_name]
        save_config(config)
        await message.reply_text(f"تم حذف الأمر {cmd_name}.")
    else:
        await message.reply_text("الأمر غير موجود.")


@bot.on_message(filters.command("addbtn") & admin_filter)
async def add_dynamic_button(_, message: Message):
    if not message.text:
        return
    parts = message.text.split(None, 1)
    if len(parts) < 2 or "|" not in parts[1]:
        await message.reply_text(
            "الصيغة الصحيحة:\n/addbtn نص_الزر | الرابط_أو_النص"
        )
        return
    label, value = [x.strip() for x in parts[1].split("|", 1)]
    if not label or not value:
        await message.reply_text("نص الزر والقيمة مطلوبان.")
        return
    btn_type = (
        "url" if value.startswith(("http://", "https://")) else "alert"
    )
    config = load_config()
    config["buttons"].append(
        {"label": label, "type": btn_type, "value": value}
    )
    save_config(config)
    await message.reply_text(f"تم إضافة الزر {label} بنجاح.")


@bot.on_message(filters.command("delbtn") & admin_filter)
async def delete_dynamic_button(_, message: Message):
    if not message.text:
        return
    parts = message.text.split(None, 1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await message.reply_text("الصيغة الصحيحة:\n/delbtn رقم_الزر")
        return
    idx = int(parts[1].strip()) - 1
    config = load_config()
    if 0 <= idx < len(config["buttons"]):
        removed = config["buttons"].pop(idx)
        save_config(config)
        await message.reply_text(f"تم حذف الزر {removed['label']}.")
    else:
        await message.reply_text("رقم الزر غير صحيح.")


@bot.on_message(filters.command("setwelcome") & admin_filter)
async def set_welcome_text(_, message: Message):
    if not message.text:
        return
    parts = message.text.split(None, 1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text(
            "الصيغة الصحيحة:\n/setwelcome نص الترحيب الجديد"
        )
        return
    config = load_config()
    config["welcome_text"] = parts[1].strip()
    save_config(config)
    await message.reply_text("تم تحديث رسالة الترحيب بنجاح.")


@bot.on_message(filters.command("clean") & admin_filter)
async def manual_cleanup(_, message: Message):
    cleanup_downloads()
    await message.reply_text("تم تنظيف مجلد التحميلات.")


@bot.on_message(
    filters.text
    & ~filters.command(
        [
            "start",
            "help",
            "admin",
            "addcmd",
            "delcmd",
            "addbtn",
            "delbtn",
            "setwelcome",
            "clean",
            "بحث",
            "يوت",
        ],
        prefixes=["/", ""],
    )
)
async def handle_custom_commands(_, message: Message):
    if not message.text:
        return
    text = message.text.strip().lstrip("/")
    config = load_config()
    if text in config.get("commands", {}):
        await message.reply_text(config["commands"][text])


if __name__ == "__main__":
    print("Bot is starting...")
    bot.run()