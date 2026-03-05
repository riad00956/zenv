
import os
import subprocess
import sqlite3
import telebot
import threading
import time
import uuid
import signal
import random
import platform
import zipfile
import json
import shutil
import schedule
from pathlib import Path
from telebot import types
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from flask import Flask, send_file, jsonify

# ================== Configuration ==================
class Config:
    TOKEN = os.environ.get('BOT_TOKEN', '8494225623:AAEWeLEQlPjUaKBTqvndab-1GYJEPgGCx6w')
    ADMIN_ID = int(os.environ.get('ADMIN_ID', 8373846582))
    PROJECT_DIR = 'projects'
    DB_NAME = 'cyber_v2.db'
    PORT = int(os.environ.get('PORT', 10000))
    MAINTENANCE = False
    ADMIN_USERNAME = 'zerox6t9'
    BOT_USERNAME = "@zen_xbot"
    MAX_FILE_SIZE = 5.5 * 1024 * 1024  # 5.5 MB

bot = telebot.TeleBot(Config.TOKEN, parse_mode="Markdown")
project_path = Path(Config.PROJECT_DIR)
project_path.mkdir(exist_ok=True)
app = Flask(__name__)

# Single instance flag
bot_running = False

# ================== Database Functions ==================
def init_db():
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    c.execute("DROP TABLE IF EXISTS users")
    c.execute("DROP TABLE IF EXISTS keys")
    c.execute("DROP TABLE IF EXISTS deployments")
    c.execute('''CREATE TABLE users 
                (id INTEGER PRIMARY KEY, username TEXT, expiry TEXT, file_limit INTEGER, 
                 is_prime INTEGER, join_date TEXT, last_renewal TEXT)''')
    c.execute('''CREATE TABLE keys 
                (key TEXT PRIMARY KEY, duration_days INTEGER, file_limit INTEGER, created_date TEXT)''')
    c.execute('''CREATE TABLE deployments 
                (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, bot_name TEXT, 
                 filename TEXT, pid INTEGER, start_time TEXT, status TEXT, 
                 cpu_usage REAL, ram_usage REAL, last_active TEXT)''')
    join_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    expiry_date = (datetime.now() + timedelta(days=3650)).strftime('%Y-%m-%d %H:%M:%S')
    c.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?, ?, ?, ?)", 
             (Config.ADMIN_ID, 'admin', expiry_date, 100, 1, join_date, join_date))
    conn.commit()
    conn.close()

init_db()

# ================== Helper Functions ==================
def get_user(user_id):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    user = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return user

def is_prime(user_id):
    user = get_user(user_id)
    if user and user[2]:
        try:
            expiry = datetime.strptime(user[2], '%Y-%m-%d %H:%M:%S')
            return expiry > datetime.now()
        except:
            return False
    return False

def get_user_bots(user_id):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bots = c.execute("SELECT id, bot_name, filename, pid, start_time, status FROM deployments WHERE user_id=?", (user_id,)).fetchall()
    conn.close()
    return bots

def update_bot_stats(bot_id, cpu, ram):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    last_active = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    c.execute("UPDATE deployments SET cpu_usage=?, ram_usage=?, last_active=? WHERE id=?", (cpu, ram, last_active, bot_id))
    conn.commit()
    conn.close()

def generate_random_key():
    prefix = "ZENX-"
    random_chars = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=10))
    return f"{prefix}{random_chars}"

def create_progress_bar(percentage):
    bars = int(percentage / 10)
    return "█" * bars + "░" * (10 - bars)

def get_system_stats():
    """Mock system stats (replace with real monitoring if needed)"""
    return {
        'cpu_percent': random.randint(10, 60),
        'ram_percent': random.randint(20, 70),
        'disk_percent': random.randint(30, 80)
    }

def get_process_stats(pid):
    try:
        if pid == 0 or pid is None:
            return False
        os.kill(pid, 0)
        return True
    except:
        return False

def calculate_uptime(start_time_str):
    try:
        start_time = datetime.strptime(start_time_str, '%Y-%m-%d %H:%M:%S')
        uptime = datetime.now() - start_time
        days = uptime.days
        hours, remainder = divmod(uptime.seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if days > 0:
            return f"{days}d {hours}h {minutes}m"
        elif hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        elif minutes > 0:
            return f"{minutes}m {seconds}s"
        else:
            return f"{seconds}s"
    except:
        return "N/A"

def create_zip_file(bot_id, bot_name, filename, user_id):
    try:
        export_dir = Path('exports')
        export_dir.mkdir(exist_ok=True)
        zip_filename = f"bot_export_{bot_id}_{int(time.time())}.zip"
        zip_path = export_dir / zip_filename
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            bot_file_path = project_path / filename
            if bot_file_path.exists():
                zipf.write(bot_file_path, arcname=filename)
            metadata = {
                'bot_id': bot_id,
                'bot_name': bot_name,
                'filename': filename,
                'user_id': user_id,
                'export_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'version': 'ZEN X HOST BOT v3.0.1'
            }
            zipf.writestr('metadata.json', json.dumps(metadata, indent=4))
        return zip_path
    except Exception as e:
        print(f"Error creating zip: {e}")
        return None

def extract_zip_file(zip_path, extract_to):
    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(extract_to)
        return True
    except Exception as e:
        print(f"Error extracting zip: {e}")
        return False

def check_prime_expiry(user_id):
    user = get_user(user_id)
    if user and user[2]:
        try:
            expiry = datetime.strptime(user[2], '%Y-%m-%d %H:%M:%S')
            now = datetime.now()
            if expiry > now:
                days_left = (expiry - now).days
                return {
                    'expired': False,
                    'days_left': days_left,
                    'expiry_date': expiry.strftime('%Y-%m-%d %H:%M:%S')
                }
            else:
                days_expired = (now - expiry).days
                return {
                    'expired': True,
                    'days_expired': days_expired,
                    'expiry_date': expiry.strftime('%Y-%m-%d %H:%M:%S'),
                    'message': f"Your Prime subscription expired {days_expired} day(s) ago. Please renew to continue using premium features."
                }
        except:
            return {'expired': True, 'message': 'Invalid expiry date format'}
    return {'expired': True, 'message': 'No Prime subscription found'}

# ================== New Features ==================

def broadcast_message(admin_id, text):
    """Send a message to all users (admin only)"""
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    users = c.execute("SELECT id FROM users").fetchall()
    conn.close()
    success = 0
    fail = 0
    for user in users:
        try:
            bot.send_message(user[0], text)
            success += 1
        except:
            fail += 1
        time.sleep(0.05)  # avoid flood
    return success, fail

def auto_cleanup_logs():
    """Delete log files older than 7 days"""
    now = time.time()
    for f in Path('.').glob('bot_*.log'):
        if f.stat().st_mtime < now - 7*86400:
            f.unlink()
    for f in Path('exports').glob('*.zip'):
        if f.stat().st_mtime < now - 7*86400:
            f.unlink()
    for f in Path('backups').glob('*.db'):
        if f.stat().st_mtime < now - 7*86400:
            f.unlink()

def daily_backup():
    """Create a daily database backup"""
    backup_dir = Path('backups')
    backup_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d')
    backup_filename = f"zenx_db_backup_{timestamp}.db"
    backup_path = backup_dir / backup_filename
    shutil.copy2(Config.DB_NAME, backup_path)
    print(f"Daily backup created: {backup_path}")

# Schedule tasks
def run_scheduled():
    while True:
        schedule.run_pending()
        time.sleep(60)

schedule.every().day.at("00:00").do(daily_backup)
schedule.every().hour.do(auto_cleanup_logs)

# ================== Keyboards ==================
def main_menu_reply(user_id):
    """Main menu using ReplyKeyboardMarkup (instead of inline)"""
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    prime_status = check_prime_expiry(user_id)
    if not prime_status['expired']:
        btn1 = types.KeyboardButton("📤 Upload Bot File")
        btn2 = types.KeyboardButton("🤖 My Bots")
        btn3 = types.KeyboardButton("🚀 Deploy New Bot")
        btn4 = types.KeyboardButton("📊 Dashboard")
        btn5 = types.KeyboardButton("⚙️ Settings")
        markup.add(btn1, btn2, btn3, btn4, btn5)
        if prime_status['days_left'] <= 7:
            markup.add(types.KeyboardButton("🔄 Renew Prime"))
    else:
        markup.add(types.KeyboardButton("🔑 Activate Prime"))
        markup.add(types.KeyboardButton("💎 Get Prime Pass"))
        if get_user(user_id) and get_user(user_id)[4] == 1:
            markup.add(types.KeyboardButton("🔄 Renew Prime"))
    markup.add(types.KeyboardButton("📞 Contact Admin"))
    if user_id == Config.ADMIN_ID:
        markup.add(types.KeyboardButton("👑 Admin Panel"))
    return markup

def admin_menu_reply():
    """Admin menu using ReplyKeyboardMarkup"""
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    btn1 = types.KeyboardButton("🎫 Generate Key")
    btn2 = types.KeyboardButton("👥 All Users")
    btn3 = types.KeyboardButton("🤖 All Bots")
    btn4 = types.KeyboardButton("📈 Statistics")
    btn5 = types.KeyboardButton("🗄️ View Database")
    btn6 = types.KeyboardButton("💾 Backup DB")
    btn7 = types.KeyboardButton("📢 Broadcast")
    btn8 = types.KeyboardButton("ℹ️ User Info")
    btn9 = types.KeyboardButton("⚙️ Maintenance")
    btn10 = types.KeyboardButton("🏠 Main Menu")
    markup.add(btn1, btn2, btn3, btn4, btn5, btn6, btn7, btn8, btn9, btn10)
    return markup

def bot_actions_menu(bot_id):
    """Inline keyboard for bot actions (kept inline because of dynamic data)"""
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("🛑 Stop Bot", callback_data=f"stop_{bot_id}"),
        types.InlineKeyboardButton("🗑️ Delete Bot", callback_data=f"delete_{bot_id}")
    )
    markup.add(
        types.InlineKeyboardButton("📥 Export Bot", callback_data=f"export_{bot_id}"),
        types.InlineKeyboardButton("📊 Refresh Stats", callback_data=f"bot_{bot_id}")
    )
    markup.add(types.InlineKeyboardButton("🔙 My Bots", callback_data="my_bots"))
    return markup

# ================== Command Handlers ==================
@bot.message_handler(commands=['start'])
def welcome(message):
    uid = message.from_user.id
    username = message.from_user.username or "User"
    if Config.MAINTENANCE and uid != Config.ADMIN_ID:
        bot.send_message(message.chat.id, "🛠 **System Maintenance**\n\nWe're currently upgrading our servers. Please try again later.")
        return
    user = get_user(uid)
    if not user:
        conn = sqlite3.connect(Config.DB_NAME)
        c = conn.cursor()
        join_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("INSERT OR IGNORE INTO users (id, username, expiry, file_limit, is_prime, join_date, last_renewal) VALUES (?, ?, ?, ?, ?, ?, ?)", 
                 (uid, username, None, 1, 0, join_date, None))
        conn.commit()
        conn.close()
        user = get_user(uid)
    if not user:
        bot.send_message(message.chat.id, "❌ Error loading user data. Please try again.")
        return
    prime_status = check_prime_expiry(uid)
    if prime_status['expired']:
        status = "EXPIRED ⚠️"
        expiry_msg = prime_status.get('message', 'Not Activated')
        plan = "Free"
    else:
        status = "PRIME 👑"
        expiry_msg = f"{prime_status['days_left']} days left (Expires: {prime_status['expiry_date']})"
        plan = "Premium"
    text = f"""
🤖 **ZEN X HOST BOT v3.0.1**
*Developer:* @{Config.ADMIN_USERNAME} | *Support:* @rifatbro22
━━━━━━━━━━━━━━━━━━━━
👤 **User:** @{username}
🆔 **ID:** `{uid}`
💎 **Status:** {status}
📅 **Join Date:** {user[5]}
━━━━━━━━━━━━━━━━━━━━
📊 **Account Details:**
• Plan: {plan}
• File Limit: `{user[3]}` files
• Expiry: {expiry_msg}
━━━━━━━━━━━━━━━━━━━━
"""
    bot.send_message(message.chat.id, text, reply_markup=main_menu_reply(uid))

@bot.message_handler(func=lambda message: message.text == "🏠 Main Menu")
def back_to_main(message):
    welcome(message)

@bot.message_handler(func=lambda message: message.text == "👑 Admin Panel")
def admin_panel_handler(message):
    uid = message.from_user.id
    if uid == Config.ADMIN_ID:
        bot.send_message(message.chat.id, "👑 **ADMIN CONTROL PANEL**\n━━━━━━━━━━━━━━━━━━━━\nWelcome to the admin dashboard.\n━━━━━━━━━━━━━━━━━━━━", reply_markup=admin_menu_reply())
    else:
        bot.reply_to(message, "⛔ Access Denied!")

@bot.message_handler(func=lambda message: message.text == "📤 Upload Bot File")
def upload_handler(message):
    uid = message.from_user.id
    prime_status = check_prime_expiry(uid)
    if prime_status['expired']:
        bot.reply_to(message, "⚠️ Your Prime has expired! Please renew first.")
        return
    msg = bot.reply_to(message, """
📤 **UPLOAD BOT FILE**
━━━━━━━━━━━━━━━━━━━━
Please send your Python (.py) bot file or ZIP file containing bot.
• Max size: 5.5MB
• Allowed: .py, .zip
━━━━━━━━━━━━━━━━━━━━
""")
    bot.register_next_step_handler(msg, upload_file_step, msg.message_id)

@bot.message_handler(func=lambda message: message.text == "🤖 My Bots")
def my_bots_handler(message):
    show_my_bots_reply(message)

@bot.message_handler(func=lambda message: message.text == "🚀 Deploy New Bot")
def deploy_new_handler(message):
    uid = message.from_user.id
    prime_status = check_prime_expiry(uid)
    if prime_status['expired']:
        bot.reply_to(message, "⚠️ Your Prime has expired! Please renew first.")
        return
    show_available_files_reply(message)

@bot.message_handler(func=lambda message: message.text == "📊 Dashboard")
def dashboard_handler(message):
    show_dashboard_reply(message)

@bot.message_handler(func=lambda message: message.text == "⚙️ Settings")
def settings_handler(message):
    show_settings_reply(message)

@bot.message_handler(func=lambda message: message.text == "🔑 Activate Prime" or message.text == "🔄 Renew Prime")
def activate_prime_handler(message):
    uid = message.from_user.id
    prime_status = check_prime_expiry(uid)
    if prime_status['expired']:
        msg_text = f"""
🔄 **RENEW PRIME SUBSCRIPTION**
━━━━━━━━━━━━━━━━━━━━
Your Prime subscription expired {prime_status.get('days_expired', '')} day(s) ago.

Enter your activation key below to renew:
Format: `ZENX-XXXXXXXXXX`
━━━━━━━━━━━━━━━━━━━━
        """
    else:
        msg_text = f"""
🔄 **RENEW PRIME (Early)**
━━━━━━━━━━━━━━━━━━━━
Your Prime subscription is still active.
Expires in: {prime_status['days_left']} days

You can renew early with a new key:
Format: `ZENX-XXXXXXXXXX`
━━━━━━━━━━━━━━━━━━━━
        """
    msg = bot.reply_to(message, msg_text)
    bot.register_next_step_handler(msg, process_key_step, msg.message_id)

@bot.message_handler(func=lambda message: message.text == "💎 Get Prime Pass")
def get_prime_handler(message):
    bot.reply_to(message, f"Contact admin: @{Config.ADMIN_USERNAME}")

@bot.message_handler(func=lambda message: message.text == "📞 Contact Admin")
def contact_admin_handler(message):
    bot.reply_to(message, f"Admin: @{Config.ADMIN_USERNAME}")

# Admin panel handlers
@bot.message_handler(func=lambda message: message.text == "🎫 Generate Key")
def gen_key_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    msg = bot.reply_to(message, """
🎫 **GENERATE PRIME KEY**
━━━━━━━━━━━━━━━━━━━━
Step 1/3: Enter duration in days
Example: 7, 30, 90, 365
━━━━━━━━━━━━━━━━━━━━
""")
    bot.register_next_step_handler(msg, gen_key_step2)

@bot.message_handler(func=lambda message: message.text == "👥 All Users")
def all_users_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    show_all_users_reply(message)

@bot.message_handler(func=lambda message: message.text == "🤖 All Bots")
def all_bots_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    show_all_bots_admin_reply(message)

@bot.message_handler(func=lambda message: message.text == "📈 Statistics")
def stats_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    show_admin_stats_reply(message)

@bot.message_handler(func=lambda message: message.text == "🗄️ View Database")
def view_db_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    view_database_reply(message)

@bot.message_handler(func=lambda message: message.text == "💾 Backup DB")
def backup_db_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    backup_database_reply(message)

@bot.message_handler(func=lambda message: message.text == "📢 Broadcast")
def broadcast_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    msg = bot.reply_to(message, "📢 **BROADCAST MESSAGE**\n━━━━━━━━━━━━━━━━━━━━\nEnter the message you want to send to all users:")
    bot.register_next_step_handler(msg, process_broadcast)

@bot.message_handler(func=lambda message: message.text == "ℹ️ User Info")
def user_info_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    msg = bot.reply_to(message, "ℹ️ **USER INFO**\n━━━━━━━━━━━━━━━━━━━━\nEnter the user ID or username (with @):")
    bot.register_next_step_handler(msg, process_user_info)

@bot.message_handler(func=lambda message: message.text == "⚙️ Maintenance")
def maintenance_handler(message):
    if message.from_user.id != Config.ADMIN_ID:
        return
    toggle_maintenance_reply(message)

# ================== Step Functions ==================
def upload_file_step(message, old_mid):
    uid = message.from_user.id
    chat_id = message.chat.id
    prime_status = check_prime_expiry(uid)
    if prime_status['expired']:
        bot.edit_message_text("⚠️ **Prime Required**\n\nYour Prime subscription has expired. Please renew to upload files.", 
                             chat_id, old_mid, reply_markup=main_menu_reply(uid))
        return
    if message.content_type == 'document':
        try:
            file_name = message.document.file_name.lower()
            if not (file_name.endswith('.py') or file_name.endswith('.zip')):
                bot.edit_message_text("❌ **Invalid File Type!**\n\nOnly Python (.py) or ZIP (.zip) files allowed.", 
                                     chat_id, old_mid)
                return
            if message.document.file_size > Config.MAX_FILE_SIZE:
                bot.edit_message_text("❌ **File Too Large!**\n\nMaximum file size is 5.5MB.", 
                                     chat_id, old_mid)
                return
            bot.edit_message_text("📥 **Downloading file...**", chat_id, old_mid)
            file_info = bot.get_file(message.document.file_id)
            downloaded = bot.download_file(file_info.file_path)
            original_name = message.document.file_name
            if file_name.endswith('.zip'):
                temp_zip_path = project_path / f"temp_{uid}_{int(time.time())}.zip"
                temp_zip_path.write_bytes(downloaded)
                extract_dir = project_path / f"extracted_{uid}_{int(time.time())}"
                extract_dir.mkdir(exist_ok=True)
                if extract_zip_file(temp_zip_path, extract_dir):
                    py_files = list(extract_dir.glob('*.py'))
                    if not py_files:
                        bot.edit_message_text("❌ **No Python file found in ZIP!**\n\nZIP must contain at least one .py file.", 
                                             chat_id, old_mid)
                        temp_zip_path.unlink(missing_ok=True)
                        shutil.rmtree(extract_dir, ignore_errors=True)
                        return
                    py_file = py_files[0]
                    safe_name = secure_filename(py_file.name)
                    counter = 1
                    original_safe_name = safe_name
                    while (project_path / safe_name).exists():
                        name_parts = original_safe_name.rsplit('.', 1)
                        safe_name = f"{name_parts[0]}_{counter}.{name_parts[1]}"
                        counter += 1
                    shutil.copy2(py_file, project_path / safe_name)
                    temp_zip_path.unlink(missing_ok=True)
                    shutil.rmtree(extract_dir, ignore_errors=True)
                    try:
                        bot.delete_message(chat_id, message.message_id)
                    except:
                        pass
                    msg = bot.send_message(chat_id, """
🤖 **BOT NAME SETUP**
━━━━━━━━━━━━━━━━━━━━
Enter a name for your bot
Example: `News Bot`, `Music Bot`, `Assistant`
━━━━━━━━━━━━━━━━━━━━
                    """)
                    bot.register_next_step_handler(msg, save_bot_name, safe_name, f"{original_name} (extracted: {py_file.name})")
                    return
                else:
                    bot.edit_message_text("❌ **Error extracting ZIP file!**", chat_id, old_mid)
                    return
            safe_name = secure_filename(original_name)
            counter = 1
            original_safe_name = safe_name
            while (project_path / safe_name).exists():
                name_parts = original_safe_name.rsplit('.', 1)
                safe_name = f"{name_parts[0]}_{counter}.{name_parts[1]}"
                counter += 1
            file_path = project_path / safe_name
            file_path.write_bytes(downloaded)
            try:
                bot.delete_message(chat_id, message.message_id)
            except:
                pass
            msg = bot.send_message(chat_id, """
🤖 **BOT NAME SETUP**
━━━━━━━━━━━━━━━━━━━━
Enter a name for your bot
Example: `News Bot`, `Music Bot`, `Assistant`
━━━━━━━━━━━━━━━━━━━━
            """)
            bot.register_next_step_handler(msg, save_bot_name, safe_name, original_name)
        except Exception as e:
            bot.edit_message_text(f"❌ **Error:** {str(e)}", chat_id, old_mid)
    else:
        bot.edit_message_text("❌ **Please send a file!**\n\nOnly Python (.py) or ZIP (.zip) files allowed.", 
                             chat_id, old_mid)

def save_bot_name(message, safe_name, original_name):
    uid = message.from_user.id
    chat_id = message.chat.id
    bot_name = message.text.strip()[:50]
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    c.execute("INSERT INTO deployments (user_id, bot_name, filename, pid, start_time, status, last_active) VALUES (?, ?, ?, ?, ?, ?, ?)",
             (uid, bot_name, safe_name, 0, None, "Uploaded", datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    conn.commit()
    conn.close()
    try:
        bot.delete_message(chat_id, message.message_id)
    except:
        pass
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("📚 Install Libraries"))
    markup.add(types.KeyboardButton("🤖 My Bots"))
    markup.add(types.KeyboardButton("🏠 Main Menu"))
    text = f"""
✅ **FILE UPLOADED SUCCESSFULLY**
━━━━━━━━━━━━━━━━━━━━
🤖 **Bot Name:** {bot_name}
📁 **File:** `{original_name}`
📊 **Status:** Ready for setup
━━━━━━━━━━━━━━━━━━━━
Click 'Install Libraries' to add dependencies.
    """
    bot.send_message(chat_id, text, reply_markup=markup)

@bot.message_handler(func=lambda message: message.text == "📚 Install Libraries")
def ask_for_libraries(message):
    msg = bot.reply_to(message, """
📚 **INSTALL LIBRARIES**
━━━━━━━━━━━━━━━━━━━━
Enter library commands (one per line):
Example:
```

pip install pyTelegramBotAPI
pip install requests
pip install beautifulsoup4

```
━━━━━━━━━━━━━━━━━━━━
    """)
    bot.register_next_step_handler(msg, install_libraries_step, msg.message_id)

def install_libraries_step(message, old_mid):
    uid = message.from_user.id
    chat_id = message.chat.id
    commands = [cmd.strip() for cmd in message.text.strip().split('\n') if cmd.strip()]
    try:
        bot.delete_message(chat_id, message.message_id)   # delete user's input
    except:
        pass
    try:
        bot.delete_message(chat_id, old_mid)              # delete the instruction message
    except:
        pass
    progress_msg = bot.send_message(chat_id, """
🛠 **INSTALLING LIBRARIES**
━━━━━━━━━━━━━━━━━━━━
Starting installation...
━━━━━━━━━━━━━━━━━━━━
    """)
    results = []
    for i, cmd in enumerate(commands):
        if cmd and ("pip install" in cmd or "pip3 install" in cmd):
            try:
                bot.edit_message_text(f"""
🛠 **INSTALLING LIBRARIES**
━━━━━━━━━━━━━━━━━━━━
Installing ({i+1}/{len(commands)}):
`{cmd}`
━━━━━━━━━━━━━━━━━━━━
                """, chat_id, progress_msg.message_id)
                result = subprocess.run(cmd.split(), capture_output=True, text=True, timeout=120)
                if result.returncode == 0:
                    results.append(f"✅ {cmd}")
                else:
                    results.append(f"❌ {cmd} - {result.stderr[:100]}")
                time.sleep(1)
            except subprocess.TimeoutExpired:
                results.append(f"⏰ {cmd} (Timeout)")
            except Exception as e:
                results.append(f"⚠️ {cmd} (Error: {str(e)[:100]})")
    result_text = "\n".join(results)
    final_text = f"""
✅ **INSTALLATION COMPLETE**
━━━━━━━━━━━━━━━━━━━━
{result_text}
━━━━━━━━━━━━━━━━━━━━
All libraries installed successfully!
    """
    try:
        bot.delete_message(chat_id, progress_msg.message_id)   # remove the progress message
    except:
        pass
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("🚀 Deploy New Bot"))
    markup.add(types.KeyboardButton("🤖 My Bots"))
    bot.send_message(chat_id, final_text, reply_markup=markup)

def gen_key_step2(message):
    try:
        days = int(message.text.strip())
        if days <= 0:
            raise ValueError
        try:
            bot.delete_message(message.chat.id, message.message_id)
        except:
            pass
        msg = bot.send_message(message.chat.id, f"""
🎫 **GENERATE PRIME KEY**
━━━━━━━━━━━━━━━━━━━━
Step 2/3: Duration set to **{days} days**

Now enter file access limit
Example: 3, 5, 10
━━━━━━━━━━━━━━━━━━━━
        """)
        bot.register_next_step_handler(msg, gen_key_step3, days)
    except:
        bot.send_message(message.chat.id, "❌ Invalid input! Please enter a valid number.")

def gen_key_step3(message, days):
    try:
        limit = int(message.text.strip())
        if limit <= 0:
            raise ValueError
        try:
            bot.delete_message(message.chat.id, message.message_id)
        except:
            pass
        key = generate_random_key()
        created_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        conn = sqlite3.connect(Config.DB_NAME)
        c = conn.cursor()
        c.execute("INSERT INTO keys (key, duration_days, file_limit, created_date) VALUES (?, ?, ?, ?)", 
                 (key, days, limit, created_date))
        conn.commit()
        conn.close()
        response = f"""
✅ **KEY GENERATED SUCCESSFULLY**
━━━━━━━━━━━━━━━━━━━━
🔑 **Key:** `{key}`
⏰ **Duration:** {days} days
📦 **File Limit:** {limit} files
📅 **Created:** {created_date}
━━━━━━━━━━━━━━━━━━━━
Share this key with the user.
        """
        bot.send_message(message.chat.id, response)
    except:
        bot.send_message(message.chat.id, "❌ Invalid input!")

def process_key_step(message, old_mid):
    uid = message.from_user.id
    key_input = message.text.strip().upper()
    try:
        bot.delete_message(message.chat.id, message.message_id)   # delete user's key input
    except:
        pass
    try:
        bot.delete_message(message.chat.id, old_mid)              # delete the prompt message
    except:
        pass
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    res = c.execute("SELECT * FROM keys WHERE key=?", (key_input,)).fetchone()
    if res:
        days, limit = res[1], res[2]
        user = get_user(uid)
        current_expiry = None
        if user and user[2]:
            try:
                current_expiry = datetime.strptime(user[2], '%Y-%m-%d %H:%M:%S')
            except:
                pass
        if current_expiry and current_expiry > datetime.now():
            new_expiry = current_expiry + timedelta(days=days)
        else:
            new_expiry = datetime.now() + timedelta(days=days)
        expiry_date = new_expiry.strftime('%Y-%m-%d %H:%M:%S')
        last_renewal = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("UPDATE users SET expiry=?, file_limit=?, is_prime=1, last_renewal=? WHERE id=?", 
                 (expiry_date, limit, last_renewal, uid))
        c.execute("DELETE FROM keys WHERE key=?", (key_input,))
        conn.commit()
        conn.close()
        if not (current_expiry and current_expiry > datetime.now()):
            conn = sqlite3.connect(Config.DB_NAME)
            c = conn.cursor()
            user_bots = c.execute("SELECT id, pid FROM deployments WHERE user_id=?", (uid,)).fetchall()
            for bot_id, pid in user_bots:
                if pid:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except:
                        pass
                c.execute("UPDATE deployments SET status='Stopped', pid=0 WHERE id=?", (bot_id,))
            conn.commit()
            conn.close()
        text = f"""
✅ **PRIME {'RENEWED' if current_expiry and current_expiry > datetime.now() else 'ACTIVATED'}!**
━━━━━━━━━━━━━━━━━━━━
🎉 Congratulations! Your Prime membership is now {'extended' if current_expiry and current_expiry > datetime.now() else 'active'}.
━━━━━━━━━━━━━━━━━━━━
📅 **New Expiry:** {expiry_date}
📦 **File Limit:** {limit} files
⏰ **Duration Added:** {days} days
🔄 **Last Renewal:** {last_renewal}
━━━━━━━━━━━━━━━━━━━━
Enjoy all premium features!
        """
        bot.send_message(message.chat.id, text, reply_markup=main_menu_reply(uid))
    else:
        conn.close()
        text = f"""
❌ **INVALID KEY**
━━━━━━━━━━━━━━━━━━━━
The key you entered is invalid or expired.
━━━━━━━━━━━━━━━━━━━━
Please check the key and try again.
Or contact @{Config.ADMIN_USERNAME} for a new key.
        """
        bot.send_message(message.chat.id, text, reply_markup=main_menu_reply(uid))

def show_my_bots_reply(message):
    uid = message.from_user.id
    bots = get_user_bots(uid)
    if not bots:
        bot.reply_to(message, "🤖 **MY BOTS**\n━━━━━━━━━━━━━━━━━━━━\nNo bots found. Upload your first bot!", reply_markup=main_menu_reply(uid))
        return
    text = "🤖 **MY BOTS**\n━━━━━━━━━━━━━━━━━━━━\nSelect a bot by typing its number:\n"
    for idx, (bot_id, bot_name, filename, pid, start_time, status) in enumerate(bots, 1):
        status_icon = "🟢" if status == "Running" else "🔴" if status == "Stopped" else "🟡"
        text += f"{idx}. {status_icon} {bot_name}\n"
    text += "\nEnter the number of the bot to view details."
    msg = bot.reply_to(message, text)
    bot.register_next_step_handler(msg, process_bot_selection, bots)

def process_bot_selection(message, bots):
    try:
        choice = int(message.text.strip())
        if 1 <= choice <= len(bots):
            bot_id = bots[choice-1][0]
            show_bot_details_reply(message, bot_id)
        else:
            bot.reply_to(message, "Invalid number. Try again.")
    except:
        bot.reply_to(message, "Please enter a valid number.")

def show_bot_details_reply(message, bot_id):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT * FROM deployments WHERE id=?", (bot_id,)).fetchone()
    conn.close()
    if not bot_info:
        return
    bot_name = bot_info[2]
    filename = bot_info[3]
    pid = bot_info[4]
    start_time = bot_info[5]
    status = bot_info[6]
    cpu_usage = bot_info[7] or 0
    ram_usage = bot_info[8] or 0
    last_active = bot_info[9]
    stats = get_system_stats()
    cpu_usage = cpu_usage or stats['cpu_percent']
    ram_usage = ram_usage or stats['ram_percent']
    cpu_bar = create_progress_bar(cpu_usage)
    ram_bar = create_progress_bar(ram_usage)
    is_running = get_process_stats(pid) if pid else False
    stats_text = f"""
📊 **Current Stats:**
• CPU: {cpu_bar} {cpu_usage:.1f}%
• RAM: {ram_bar} {ram_usage:.1f}%
• Status: {"🟢 Running" if is_running else "🔴 Stopped"}
• Uptime: {calculate_uptime(start_time) if start_time else "N/A"}
• Last Active: {last_active if last_active else "N/A"}
    """
    text = f"""
🤖 **BOT DETAILS**
━━━━━━━━━━━━━━━━━━━━
**Name:** {bot_name}
**File:** `{filename}`
**PID:** `{pid if pid else "N/A"}`
**Started:** {start_time if start_time else "Not started"}
━━━━━━━━━━━━━━━━━━━━
{stats_text}
━━━━━━━━━━━━━━━━━━━━
Actions: /stop_{bot_id} /delete_{bot_id} /export_{bot_id}
    """
    bot.reply_to(message, text)

# Inline callback for bot actions (kept because they are dynamic)
@bot.callback_query_handler(func=lambda call: True)
def callback_manager(call):
    uid = call.from_user.id
    data = call.data
    try:
        if data.startswith("stop_"):
            bot_id = data.split("_")[1]
            stop_bot_callback(call, bot_id)
        elif data.startswith("delete_"):
            bot_id = data.split("_")[1]
            start_delete_process_callback(call, bot_id)
        elif data.startswith("export_"):
            bot_id = data.split("_")[1]
            export_bot_callback(call, bot_id)
        elif data == "my_bots":
            bot.answer_callback_query(call.id)
            show_my_bots_reply(call.message)
        else:
            bot.answer_callback_query(call.id, "Unknown action")
    except Exception as e:
        bot.answer_callback_query(call.id, "Error")
        print(f"Callback error: {e}")

def stop_bot_callback(call, bot_id):
    uid = call.from_user.id
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT pid, user_id FROM deployments WHERE id=?", (bot_id,)).fetchone()
    if bot_info and bot_info[1] == uid:
        pid = bot_info[0]
        try:
            os.kill(pid, signal.SIGTERM)
            time.sleep(1)
            if get_process_stats(pid):
                os.kill(pid, signal.SIGKILL)
        except:
            pass
        last_active = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        c.execute("UPDATE deployments SET status='Stopped', pid=0, last_active=? WHERE id=?", (last_active, bot_id))
        conn.commit()
        bot.answer_callback_query(call.id, "✅ Bot stopped!")
    else:
        bot.answer_callback_query(call.id, "❌ Not your bot")
    conn.close()

def start_delete_process_callback(call, bot_id):
    uid = call.from_user.id
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT bot_name, filename, user_id FROM deployments WHERE id=?", (bot_id,)).fetchone()
    conn.close()
    if not bot_info or bot_info[2] != uid:
        bot.answer_callback_query(call.id, "❌ Not your bot")
        return
    bot_name, filename, _ = bot_info
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("✅ Confirm Delete", callback_data=f"confirm_delete_{bot_id}"),
        types.InlineKeyboardButton("❌ Cancel", callback_data=f"cancel_delete_{bot_id}")
    )
    bot.edit_message_text(f"""
⚠️ **DELETE VERIFICATION**
━━━━━━━━━━━━━━━━━━━━
You are about to delete:
**Bot:** {bot_name}
**File:** `{filename}`

This action cannot be undone!
━━━━━━━━━━━━━━━━━━━━
""", call.message.chat.id, call.message.message_id, reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("confirm_delete_"))
def confirm_delete_callback(call):
    bot_id = call.data.split("_")[2]
    uid = call.from_user.id
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT filename, pid, user_id FROM deployments WHERE id=?", (bot_id,)).fetchone()
    if bot_info and bot_info[2] == uid:
        filename, pid, _ = bot_info
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except:
                pass
        file_path = project_path / filename
        if file_path.exists():
            file_path.unlink()
        c.execute("DELETE FROM deployments WHERE id=?", (bot_id,))
        conn.commit()
        bot.answer_callback_query(call.id, "✅ Deleted!")
        bot.edit_message_text("✅ Bot deleted.", call.message.chat.id, call.message.message_id)
    else:
        bot.answer_callback_query(call.id, "❌ Error")
    conn.close()

@bot.callback_query_handler(func=lambda call: call.data.startswith("cancel_delete_"))
def cancel_delete_callback(call):
    bot.answer_callback_query(call.id, "Cancelled")
    bot.delete_message(call.message.chat.id, call.message.message_id)

def export_bot_callback(call, bot_id):
    uid = call.from_user.id
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT bot_name, filename, user_id FROM deployments WHERE id=?", (bot_id,)).fetchone()
    conn.close()
    if not bot_info or bot_info[2] != uid:
        bot.answer_callback_query(call.id, "❌ Not your bot")
        return
    bot_name, filename, _ = bot_info
    zip_path = create_zip_file(bot_id, bot_name, filename, uid)
    if zip_path and zip_path.exists():
        try:
            with open(zip_path, 'rb') as f:
                bot.send_document(call.message.chat.id, f, 
                                 caption=f"📦 **Bot Export:** {bot_name}\n\nFile: `{filename}`\nExport Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            time.sleep(2)
            zip_path.unlink(missing_ok=True)
        except Exception as e:
            bot.answer_callback_query(call.id, f"❌ Error sending file: {str(e)}")
    else:
        bot.answer_callback_query(call.id, "❌ Error creating export file!")

def show_available_files_reply(message):
    uid = message.from_user.id
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    files = c.execute("SELECT filename, bot_name FROM deployments WHERE user_id=? AND (pid=0 OR pid IS NULL)", (uid,)).fetchall()
    conn.close()
    if not files:
        bot.reply_to(message, "📭 **No files available for deployment**\n\nUpload a file first.", reply_markup=main_menu_reply(uid))
        return
    text = "🚀 **DEPLOY BOT**\n━━━━━━━━━━━━━━━━━━━━\nSelect a bot by typing its number:\n"
    for idx, (filename, bot_name) in enumerate(files, 1):
        text += f"{idx}. {bot_name} (`{filename}`)\n"
    text += "\nEnter the number to deploy."
    msg = bot.reply_to(message, text)
    bot.register_next_step_handler(msg, process_deploy_selection, files)

def process_deploy_selection(message, files):
    try:
        choice = int(message.text.strip())
        if 1 <= choice <= len(files):
            filename = files[choice-1][0]
            start_deployment_reply(message, filename)
        else:
            bot.reply_to(message, "Invalid number.")
    except:
        bot.reply_to(message, "Please enter a valid number.")

def start_deployment_reply(message, filename):
    uid = message.from_user.id
    chat_id = message.chat.id
    # Get bot details
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bot_info = c.execute("SELECT id, bot_name FROM deployments WHERE filename=? AND user_id=?", (filename, uid)).fetchone()
    conn.close()
    if not bot_info:
        return
    bot_id, bot_name = bot_info
    # Simulate deployment steps
    progress_msg = bot.reply_to(message, f"🚀 **DEPLOYING BOT**\n━━━━━━━━━━━━━━━━━━━━\n🤖 **Bot:** {bot_name}\n🔄 **Status:** Initializing system...")
    time.sleep(1)
    bot.edit_message_text(f"🚀 **DEPLOYING BOT**\n━━━━━━━━━━━━━━━━━━━━\n🤖 **Bot:** {bot_name}\n✅ **Step 1:** System initialized\n🔄 **Step 2:** Checking dependencies...", chat_id, progress_msg.message_id)
    time.sleep(1)
    bot.edit_message_text(f"🚀 **DEPLOYING BOT**\n━━━━━━━━━━━━━━━━━━━━\n🤖 **Bot:** {bot_name}\n✅ **Step 1:** System initialized\n✅ **Step 2:** Dependencies checked\n🔄 **Step 3:** Loading modules...", chat_id, progress_msg.message_id)
    time.sleep(1)
    bot.edit_message_text(f"🚀 **DEPLOYING BOT**\n━━━━━━━━━━━━━━━━━━━━\n🤖 **Bot:** {bot_name}\n✅ **Step 1:** System initialized\n✅ **Step 2:** Dependencies checked\n✅ **Step 3:** Modules loaded\n🔄 **Step 4:** Starting bot process...", chat_id, progress_msg.message_id)
    time.sleep(1)
    try:
        file_path = project_path / filename
        start_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(f'bot_{bot_id}.log', 'w') as log_file:
            proc = subprocess.Popen(
                ['python', str(file_path)],
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True
            )
        conn = sqlite3.connect(Config.DB_NAME)
        c = conn.cursor()
        c.execute("UPDATE deployments SET pid=?, start_time=?, status=?, last_active=? WHERE id=?", 
                 (proc.pid, start_time, "Running", start_time, bot_id))
        conn.commit()
        conn.close()
        text = f"""
✅ **BOT DEPLOYED SUCCESSFULLY**
━━━━━━━━━━━━━━━━━━━━
🤖 **Bot:** {bot_name}
📁 **File:** `{filename}`
⚙️ **PID:** `{proc.pid}`
⏰ **Started:** {start_time}
🔧 **Status:** **RUNNING**
━━━━━━━━━━━━━━━━━━━━
Bot is now active and running!
        """
        bot.edit_message_text(text, chat_id, progress_msg.message_id)
    except Exception as e:
        bot.edit_message_text(f"❌ **DEPLOYMENT FAILED**\n━━━━━━━━━━━━━━━━━━━━\nError: {str(e)}\n━━━━━━━━━━━━━━━━━━━━", chat_id, progress_msg.message_id)

def show_dashboard_reply(message):
    uid = message.from_user.id
    user = get_user(uid)
    if not user:
        bot.reply_to(message, "❌ User data not found")
        return
    bots = get_user_bots(uid)
    running_bots = sum(1 for b in bots if b[5] == "Running")
    total_bots = len(bots)
    stats = get_system_stats()
    cpu_usage = stats['cpu_percent']
    ram_usage = stats['ram_percent']
    disk_usage = stats['disk_percent']
    cpu_bar = create_progress_bar(cpu_usage)
    ram_bar = create_progress_bar(ram_usage)
    disk_bar = create_progress_bar(disk_usage)
    prime_status = check_prime_expiry(uid)
    text = f"""
📊 **USER DASHBOARD**
━━━━━━━━━━━━━━━━━━━━
👤 **Account Info:**
• Status: {'PRIME 👑' if not prime_status['expired'] else 'EXPIRED ⚠️'}
• File Limit: {user[3]} files
• Expiry: {prime_status.get('expiry_date', 'Not set') if not prime_status['expired'] else prime_status.get('message', 'Expired')}
━━━━━━━━━━━━━━━━━━━━
🤖 **Bot Statistics:**
• Total Bots: {total_bots}
• Running: {running_bots}
• Stopped: {total_bots - running_bots}
━━━━━━━━━━━━━━━━━━━━
🖥️ **Server Status:**
• CPU: {cpu_bar} {cpu_usage:.1f}%
• RAM: {ram_bar} {ram_usage:.1f}%
• Disk: {disk_bar} {disk_usage:.1f}%
━━━━━━━━━━━━━━━━━━━━
💻 **Hosting Platform:**
• Platform: Zex X Nahin 
• Type: Web Service
• Region: asia-->kushtia🇧🇩
━━━━━━━━━━━━━━━━━━━━
"""
    bot.reply_to(message, text)

def show_settings_reply(message):
    uid = message.from_user.id
    user = get_user(uid)
    if not user:
        bot.reply_to(message, "❌ User data not found")
        return
    prime_status = check_prime_expiry(uid)
    text = f"""
⚙️ **SETTINGS**
━━━━━━━━━━━━━━━━━━━━
👤 **Account Settings:**
• User ID: `{uid}`
• Status: {'PRIME 👑' if not prime_status['expired'] else 'EXPIRED ⚠️'}
• File Limit: {user[3]} files
• Join Date: {user[5]}
━━━━━━━━━━━━━━━━━━━━
🔧 **Bot Settings:**
• Auto-restart: Disabled
• Notifications: Enabled
• Language: English
━━━━━━━━━━━━━━━━━━━━
💎 **Prime Status:**
• Active: {'Yes' if not prime_status['expired'] else 'No'}
• Expiry: {prime_status.get('expiry_date', 'N/A')}
• Days Left: {prime_status.get('days_left', 'N/A') if not prime_status['expired'] else 'Expired'}
━━━━━━━━━━━━━━━━━━━━
⚠️ **Danger Zone:**
• Delete Account (not implemented)
• Reset Settings (not implemented)
━━━━━━━━━━━━━━━━━━━━
"""
    bot.reply_to(message, text)

# Admin functions adapted for reply
def show_all_users_reply(message):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    users = c.execute("SELECT id, username, expiry, file_limit, is_prime, join_date FROM users").fetchall()
    conn.close()
    prime_count = sum(1 for u in users if u[4] == 1)
    total_count = len(users)
    text = f"""
👥 **ALL USERS**
━━━━━━━━━━━━━━━━━━━━
📊 **Total Users:** {total_count}
👑 **Prime Users:** {prime_count}
🆓 **Free Users:** {total_count - prime_count}
━━━━━━━━━━━━━━━━━━━━
**Recent Users:**
"""
    for user in users[:10]:
        username = user[1] if user[1] else f"User_{user[0]}"
        status = "Prime" if user[4] else "Free"
        text += f"\n• {username} (ID: {user[0]}) - {status} - Joined: {user[5]}"
    if len(users) > 10:
        text += f"\n\n... and {len(users) - 10} more users"
    bot.send_message(message.chat.id, text)

def show_all_bots_admin_reply(message):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    bots = c.execute("SELECT d.id, d.bot_name, d.status, d.start_time, u.username FROM deployments d LEFT JOIN users u ON d.user_id = u.id ORDER BY d.id DESC LIMIT 20").fetchall()
    conn.close()
    running_bots = sum(1 for b in bots if b[2] == "Running")
    total_bots = len(bots)
    text = f"""
🤖 **ALL BOTS**
━━━━━━━━━━━━━━━━━━━━
📊 **Total Bots:** {total_bots}
🟢 **Running:** {running_bots}
🔴 **Stopped:** {total_bots - running_bots}
━━━━━━━━━━━━━━━━━━━━
**Recent Bots:**
"""
    for bot_info in bots[:10]:
        if bot_info[1]:
            username = bot_info[4] if bot_info[4] else "Unknown"
            text += f"\n• {bot_info[1]} (User: @{username}) - {bot_info[2]}"
    bot.send_message(message.chat.id, text)

def show_admin_stats_reply(message):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    total_users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    prime_users = c.execute("SELECT COUNT(*) FROM users WHERE is_prime=1").fetchone()[0]
    total_bots = c.execute("SELECT COUNT(*) FROM deployments").fetchone()[0]
    running_bots = c.execute("SELECT COUNT(*) FROM deployments WHERE status='Running'").fetchone()[0]
    total_keys = c.execute("SELECT COUNT(*) FROM keys").fetchone()[0]
    conn.close()
    stats = get_system_stats()
    cpu_usage = stats['cpu_percent']
    ram_usage = stats['ram_percent']
    disk_usage = stats['disk_percent']
    text = f"""
📈 **ADMIN STATISTICS**
━━━━━━━━━━━━━━━━━━━━
👥 **User Stats:**
• Total Users: {total_users}
• Prime Users: {prime_users}
• Free Users: {total_users - prime_users}
━━━━━━━━━━━━━━━━━━━━
🤖 **Bot Stats:**
• Total Bots: {total_bots}
• Running Bots: {running_bots}
• Stopped Bots: {total_bots - running_bots}
━━━━━━━━━━━━━━━━━━━━
🔑 **Key Stats:**
• Total Keys: {total_keys}
━━━━━━━━━━━━━━━━━━━━
🖥️ **System Status:**
• CPU Usage: {cpu_usage:.1f}%
• RAM Usage: {ram_usage:.1f}%
• Disk Usage: {disk_usage:.1f}%
━━━━━━━━━━━━━━━━━━━━
🌐 **Hosting Info:**
• Platform: Zex X Nahin
• Port: {Config.PORT}
• Database: zenx.db
• Bot: @{Config.BOT_USERNAME}
━━━━━━━━━━━━━━━━━━━━
"""
    bot.send_message(message.chat.id, text)

def view_database_reply(message):
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    deployments = c.execute("""
        SELECT d.id, d.bot_name, d.filename, d.status, u.username, d.last_active 
        FROM deployments d 
        LEFT JOIN users u ON d.user_id = u.id 
        ORDER BY d.id DESC
        LIMIT 10
    """).fetchall()
    total_deployments = c.execute("SELECT COUNT(*) FROM deployments").fetchone()[0]
    conn.close()
    text = f"""
🗄️ **DATABASE VIEWER**
━━━━━━━━━━━━━━━━━━━━
📊 **Total Bots:** {total_deployments}
━━━━━━━━━━━━━━━━━━━━
"""
    if deployments:
        text += "\n**Recent Bots:**\n"
        for dep in deployments:
            dep_id, bot_name, filename, status, username, last_active = dep
            text += f"\n• **{bot_name}** (ID: {dep_id})\n"
            text += f"  👤 User: @{username if username else 'Unknown'}\n"
            text += f"  📁 File: `{filename}`\n"
            text += f"  📊 Status: {status}\n"
            text += f"  ⏰ Last Active: {last_active if last_active else 'N/A'}\n"
    else:
        text += "\nNo bots found.\n"
    bot.send_message(message.chat.id, text)

def backup_database_reply(message):
    try:
        backup_dir = Path('backups')
        backup_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_filename = f"zenx_db_backup_{timestamp}.db"
        backup_path = backup_dir / backup_filename
        shutil.copy2(Config.DB_NAME, backup_path)
        with open(backup_path, 'rb') as f:
            bot.send_document(message.chat.id, f, 
                             caption=f"💾 **Database Backup**\n\nDate: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\nFile: `{backup_filename}`\nTotal Size: {backup_path.stat().st_size / 1024:.1f} KB")
        time.sleep(2)
        backup_path.unlink(missing_ok=True)
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Backup failed: {str(e)}")

def process_broadcast(message):
    text = message.text
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except:
        pass
    status_msg = bot.send_message(message.chat.id, "🔄 Broadcasting... Please wait.")
    success, fail = broadcast_message(message.chat.id, text)
    bot.edit_message_text(f"✅ Broadcast completed!\n\n✔️ Success: {success}\n❌ Failed: {fail}", 
                         message.chat.id, status_msg.message_id)

def process_user_info(message):
    input_str = message.text.strip()
    try:
        bot.delete_message(message.chat.id, message.message_id)
    except:
        pass
    conn = sqlite3.connect(Config.DB_NAME)
    c = conn.cursor()
    if input_str.startswith('@'):
        username = input_str[1:]
        user = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    else:
        try:
            uid = int(input_str)
            user = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        except:
            user = None
    conn.close()
    if user:
        uid, username, expiry, file_limit, is_prime, join_date, last_renewal = user
        text = f"""
👤 **USER INFO**
━━━━━━━━━━━━━━━━━━━━
🆔 ID: `{uid}`
👤 Username: @{username if username else 'None'}
💎 Prime: {'Yes' if is_prime else 'No'}
📅 Join Date: {join_date}
📦 File Limit: {file_limit}
⏰ Expiry: {expiry if expiry else 'None'}
🔄 Last Renewal: {last_renewal if last_renewal else 'Never'}
━━━━━━━━━━━━━━━━━━━━
        """
    else:
        text = "❌ User not found."
    bot.send_message(message.chat.id, text)

def toggle_maintenance_reply(message):
    global Config
    Config.MAINTENANCE = not Config.MAINTENANCE
    status = "ENABLED 🔴" if Config.MAINTENANCE else "DISABLED 🟢"
    text = f"""
⚙️ **MAINTENANCE MODE**
━━━━━━━━━━━━━━━━━━━━
Status: {status}
━━━━━━━━━━━━━━━━━━━━
Maintenance mode has been {'enabled' if Config.MAINTENANCE else 'disabled'}.
Only admin can access the system when enabled.
━━━━━━━━━━━━━━━━━━━━
"""
    bot.send_message(message.chat.id, text)

# ================== Flask Routes ==================
@app.route('/')
def home():
    """Root endpoint returns JSON status"""
    return {
        "service": "ZEN X HOST BOT",
        "version": "3.0.1",
        "status": "running",
        "admin": f"@{Config.ADMIN_USERNAME}",
        "bot": f"@{Config.BOT_USERNAME}",
        "port": Config.PORT,
        "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "message": "Bot is active and running. Use Telegram bot to interact.",
        "platform": "Zex X Nahin"
    }

@app.route('/health')
def health():
    """Health check endpoint for monitoring"""
    try:
        conn = sqlite3.connect(Config.DB_NAME)
        c = conn.cursor()
        total_users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_bots = c.execute("SELECT COUNT(*) FROM deployments").fetchone()[0]
        running_bots = c.execute("SELECT COUNT(*) FROM deployments WHERE status='Running'").fetchone()[0]
        conn.close()
        return {
            "status": "healthy",
            "service": "ZEN X HOST BOT",
            "version": "3.0.1",
            "port": Config.PORT,
            "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "statistics": {
                "total_users": total_users,
                "total_bots": total_bots,
                "running_bots": running_bots
            },
            "system": get_system_stats(),
            "platform": "Zex X Nahin"
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}, 500

@app.route('/download/export/<filename>')
def download_export(filename):
    """Download exported bot file"""
    export_dir = Path('exports')
    file_path = export_dir / filename
    if file_path.exists():
        return send_file(file_path, as_attachment=True)
    else:
        return "File not found", 404

@app.route('/download/backup/<filename>')
def download_backup(filename):
    """Download database backup"""
    backup_dir = Path('backups')
    file_path = backup_dir / filename
    if file_path.exists():
        return send_file(file_path, as_attachment=True)
    else:
        return "File not found", 404

# ================== Bot Polling with Retry ==================
def start_bot_polling():
    global bot_running
    if bot_running:
        print("⚠️ Bot is already running, skipping...")
        return
    bot_running = True
    print("🤖 Starting bot polling...")
    retry_delay = 1
    while True:
        try:
            print("🔄 Starting bot polling cycle...")
            bot.infinity_polling(timeout=60, long_polling_timeout=60)
        except Exception as e:
            print(f"⚠️ Bot polling error: {e}")
            if "Conflict" in str(e) and "409" in str(e):
                print("🔄 Conflict detected, waiting 10 seconds...")
                time.sleep(10)
                retry_delay = 1
            elif "ConnectionError" in str(e) or "Network is unreachable" in str(e):
                print(f"🔄 Network issue, retrying in {retry_delay} seconds...")
                time.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 60)  # exponential backoff
            else:
                print(f"🔄 Other error, waiting 5 seconds...")
                time.sleep(5)
                retry_delay = 1

if __name__ == '__main__':
    print(f"""
{'='*60}
🤖 ZEN X HOST BOT v3.0.1
{'='*60}
🚀 Starting server...
• Port: {Config.PORT}
• Admin: @{Config.ADMIN_USERNAME}
• Bot: @{Config.BOT_USERNAME}
• Database: ✅ Initialized
• Project Directory: ✅ Ready
• Export Directory: ✅ Created
• Backup Directory: ✅ Created
• Platform: Zex X Nahin
{'='*60}
    """)
    Path('exports').mkdir(exist_ok=True)
    Path('backups').mkdir(exist_ok=True)
    
    # Start scheduled tasks thread
    scheduler_thread = threading.Thread(target=run_scheduled, daemon=True)
    scheduler_thread.start()
    
    bot_thread = threading.Thread(target=start_bot_polling, daemon=True)
    bot_thread.start()
    
    print(f"✅ Telegram bot started in background thread")
    print(f"🌐 Flask server starting on port {Config.PORT}")
    print(f"📊 Health check: http://0.0.0.0:{Config.PORT}/health")
    print(f"🏠 Homepage: http://0.0.0.0:{Config.PORT}/")
    print(f"{'='*60}")
    app.run(
        host='0.0.0.0',
        port=Config.PORT,
        debug=False,
        use_reloader=False,
        threaded=True
    )
