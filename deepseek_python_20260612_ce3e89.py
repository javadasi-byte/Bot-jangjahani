"""
World War Bot for Bale - UN Admin only UN menu, users must pick unique country name
"""

import requests
import sqlite3
import time
import json
import random
import threading
from datetime import datetime, timedelta

# ------------------------------------------------------------
class WorldWarBot:
    def __init__(self, token, un_admin_id):
        self.token = token
        self.base_url = f"https://tapi.bale.ai/bot{token}/"
        self.un_admin_id = str(un_admin_id)
        self.offset = 0

        self.weapons_base = {
            "موشک": {"cost": 50, "power": 15},
            "تانک": {"cost": 30, "power": 10},
            "سرباز": {"cost": 10, "power": 3},
            "هواپیما": {"cost": 45, "power": 12},
            "کشتی": {"cost": 40, "power": 8}
        }

        self.qualities = {
            "معمولی": {"cost_factor": 1.0, "power_factor": 1.0, "emoji": "🔹"},
            "پیشرفته": {"cost_factor": 2.0, "power_factor": 1.5, "emoji": "🔸"},
            "اتمی": {"cost_factor": 5.0, "power_factor": 3.0, "emoji": "💣"}
        }

        self.init_kingdoms()
        self.init_database()
        self.delete_webhook()

    def init_kingdoms(self):
        self.kingdoms = {
            "پارسیان": {"emoji": "🦁", "bonus": 1.2, "score": 0},
            "رومیان": {"emoji": "🦅", "bonus": 1.1, "score": 0},
            "مغولان": {"emoji": "🐺", "bonus": 1.15, "score": 0},
            "مصریان": {"emoji": "🐫", "bonus": 1.05, "score": 0},
        }

    def init_database(self):
        self.conn = sqlite3.connect('world_war_bot.db', check_same_thread=False)
        c = self.conn.cursor()
        # جدول users با فیلد country_name منحصربفرد
        c.execute('''CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            username TEXT,
            country_name TEXT UNIQUE,
            power INTEGER DEFAULT 100,
            resources INTEGER DEFAULT 200,
            weapons TEXT DEFAULT '{"موشک":{"معمولی":0,"پیشرفته":0,"اتمی":0},"تانک":{"معمولی":0,"پیشرفته":0,"اتمی":0},"سرباز":{"معمولی":0,"پیشرفته":0,"اتمی":0},"هواپیما":{"معمولی":0,"پیشرفته":0,"اتمی":0},"کشتی":{"معمولی":0,"پیشرفته":0,"اتمی":0}}',
            kingdom TEXT DEFAULT 'none',
            total_kills INTEGER DEFAULT 0,
            last_attack TEXT,
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS sanctions (
            user_id TEXT PRIMARY KEY,
            reason TEXT,
            until TIMESTAMP
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS war_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attacker_id TEXT,
            defender_id TEXT,
            result TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS bot_config (
            key TEXT PRIMARY KEY,
            value TEXT
        )''')
        c.execute("INSERT OR IGNORE INTO bot_config (key, value) VALUES ('required_channel', '')")

        # برای دیتابیس‌های قدیمی که فیلد country_name ندارند (migration)
        try:
            c.execute("ALTER TABLE users ADD COLUMN country_name TEXT UNIQUE")
        except:
            pass
        self.conn.commit()

    # ------------------------------------------------------------
    def get_required_channel(self):
        c = self.conn.cursor()
        c.execute("SELECT value FROM bot_config WHERE key = 'required_channel'")
        row = c.fetchone()
        return row[0].strip() if row and row[0] else None

    def set_required_channel(self, channel):
        c = self.conn.cursor()
        c.execute("UPDATE bot_config SET value = ? WHERE key = 'required_channel'", (channel,))
        self.conn.commit()

    def get_user(self, user_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        if row:
            return {
                "user_id": row[0], "username": row[1], "country_name": row[2],
                "power": row[3], "resources": row[4], "weapons": json.loads(row[5]),
                "kingdom": row[6], "total_kills": row[7], "last_attack": row[8]
            }
        return None

    def get_or_create_user(self, user_id, username):
        user = self.get_user(user_id)
        if not user:
            default_weapons = {}
            for w in self.weapons_base:
                default_weapons[w] = {"معمولی": 0, "پیشرفته": 0, "اتمی": 0}
            default_weapons["سرباز"]["معمولی"] = 5
            default_weapons["تانک"]["معمولی"] = 2
            default_weapons["موشک"]["معمولی"] = 1
            c = self.conn.cursor()
            c.execute("INSERT INTO users (user_id, username, weapons) VALUES (?, ?, ?)",
                      (user_id, username, json.dumps(default_weapons)))
            self.conn.commit()
            user = self.get_user(user_id)
        return user

    def update_user(self, user_id, field, value):
        c = self.conn.cursor()
        if field == "weapons":
            value = json.dumps(value)
        c.execute(f"UPDATE users SET {field} = ? WHERE user_id = ?", (value, user_id))
        self.conn.commit()

    def set_country_name(self, user_id, country_name):
        c = self.conn.cursor()
        try:
            c.execute("UPDATE users SET country_name = ? WHERE user_id = ?", (country_name, user_id))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False  # نام تکراری

    def get_all_users(self):
        c = self.conn.cursor()
        c.execute("SELECT user_id, country_name, username FROM users")
        return c.fetchall()

    def is_sanctioned(self, user_id):
        c = self.conn.cursor()
        c.execute("SELECT until FROM sanctions WHERE user_id = ?", (user_id,))
        row = c.fetchone()
        if row:
            until = datetime.fromisoformat(row[0])
            if until > datetime.now():
                return True
            else:
                c.execute("DELETE FROM sanctions WHERE user_id = ?", (user_id,))
                self.conn.commit()
        return False

    def impose_sanction(self, user_id, reason, hours=48):
        until = datetime.now() + timedelta(hours=hours)
        c = self.conn.cursor()
        c.execute("INSERT OR REPLACE INTO sanctions (user_id, reason, until) VALUES (?, ?, ?)",
                  (user_id, reason, until.isoformat()))
        self.conn.commit()

    def log_war(self, attacker_id, defender_id, result):
        c = self.conn.cursor()
        c.execute("INSERT INTO war_logs (attacker_id, defender_id, result) VALUES (?, ?, ?)",
                  (attacker_id, defender_id, result))
        self.conn.commit()

    def update_kingdom_score(self, user_id, points):
        user = self.get_user(user_id)
        if user and user["kingdom"] in self.kingdoms:
            self.kingdoms[user["kingdom"]]["score"] += points

    def get_kingdom_bonus(self, user_id):
        user = self.get_user(user_id)
        if user and user["kingdom"] in self.kingdoms:
            return self.kingdoms[user["kingdom"]]["bonus"]
        return 1.0

    def get_display_name(self, user):
        return user["country_name"] if user["country_name"] else user["username"]

    # ------------------- API -------------------
    def delete_webhook(self):
        url = self.base_url + "deleteWebhook"
        try:
            requests.post(url, timeout=5)
        except:
            pass

    def send_message(self, chat_id, text, reply_markup=None):
        url = self.base_url + "sendMessage"
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            response = requests.post(url, json=payload, timeout=10)
            return response.json()
        except Exception as e:
            print(f"Error sending message: {e}")
            return None

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        url = self.base_url + "editMessageText"
        payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            response = requests.post(url, json=payload, timeout=10)
            return response.json()
        except Exception as e:
            print(f"Error editing message: {e}")
            return None

    def answer_callback_query(self, callback_id, text=None, show_alert=False):
        url = self.base_url + "answerCallbackQuery"
        payload = {"callback_query_id": callback_id}
        if text:
            payload["text"] = text
            payload["show_alert"] = show_alert
        try:
            requests.post(url, json=payload, timeout=5)
        except:
            pass

    def get_chat_member(self, user_id, chat_id=None):
        channel = self.get_required_channel()
        if not channel:
            return True
        target = chat_id if chat_id else channel
        url = self.base_url + "getChatMember"
        payload = {"chat_id": target, "user_id": user_id}
        try:
            response = requests.post(url, json=payload, timeout=10)
            data = response.json()
            if data.get("ok"):
                status = data["result"]["status"]
                return status in ["member", "administrator", "creator"]
            else:
                print(f"getChatMember error: {data}")
            return False
        except Exception as e:
            print(f"getChatMember exception: {e}")
            return False

    # ------------------- دریافت آپدیت -------------------
    def get_updates(self):
        url = self.base_url + "getUpdates"
        payload = {"offset": self.offset, "timeout": 30}
        try:
            response = requests.post(url, json=payload, timeout=35)
            data = response.json()
            if data.get("ok") and data.get("result"):
                for update in data["result"]:
                    self.offset = update["update_id"] + 1
                    self.process_update(update)
            return data
        except Exception as e:
            print(f"Error in get_updates: {e}")
            return None

    # ------------------- پردازش ورودی -------------------
    def process_update(self, update):
        if "callback_query" in update:
            self.handle_callback(update["callback_query"])
            return

        message = update.get("message")
        if not message:
            return

        chat_id = message["chat"]["id"]
        user_id = str(message["from"]["id"])
        username = message["from"].get("username", f"user_{user_id}")
        text = message.get("text", "")
        is_group = message["chat"].get("type") in ["group", "supergroup"]
        is_un = (user_id == self.un_admin_id)

        required_channel = self.get_required_channel()
        if required_channel and not self.get_chat_member(user_id):
            channel_link = required_channel.lstrip("@")
            self.send_message(chat_id, f"❌ ابتدا در کانال [{required_channel}](https://ble.ir/{channel_link}) عضو شوید.",
                              reply_markup={"inline_keyboard": [[{"text": "عضویت در کانال", "url": f"https://ble.ir/{channel_link}"}]]})
            return

        user = self.get_or_create_user(user_id, username)

        if self.is_sanctioned(user_id):
            self.send_message(chat_id, "⛔ شما تحریم هستید و نمی‌توانید از امکانات استفاده کنید.")
            return

        # ----------  دستورات ادمین ----------
        if is_un:
            if text == "/setchannel":
                self.send_message(chat_id, "لطفاً نام کانال را بدون @ ارسال کنید.")
                self.temp_channel_setting[user_id] = True
                return
            if text == "/start":
                self.show_main_menu(chat_id, True)
                return
            # پردازش وضعیت موقت ادمین
            if hasattr(self, 'temp_channel_setting') and user_id in self.temp_channel_setting:
                del self.temp_channel_setting[user_id]
                channel = text.strip().lstrip('@')
                if channel:
                    self.set_required_channel(channel)
                    self.send_message(chat_id, f"✅ کانال عضویت اجباری به @{channel} تغییر کرد.")
                else:
                    self.send_message(chat_id, "❌ نام کانال نامعتبر.")
                return
            # اگر ادمین بود و موردی نبود فقط منو
            self.show_main_menu(chat_id, True)
            return

        # ----------  کاربران عادی ----------
        # اگر کاربر نام کشور ندارد، ابتدا نام بخواه
        if not user["country_name"]:
            if hasattr(self, 'temp_country_name') and user_id in self.temp_country_name:
                # در حال دریافت نام کشور
                candidate = text.strip()
                if not candidate:
                    self.send_message(chat_id, "❌ نام کشور نمی‌تواند خالی باشد. لطفاً یک نام وارد کنید:")
                    return
                # بررسی عدم تکراری
                c = self.conn.cursor()
                c.execute("SELECT user_id FROM users WHERE country_name = ? AND user_id != ?", (candidate, user_id))
                if c.fetchone():
                    self.send_message(chat_id, "⚠️ این نام قبلاً توسط کشور دیگری انتخاب شده است. لطفاً نام دیگری وارد کنید:")
                    return
                # ذخیره نام کشور
                if self.set_country_name(user_id, candidate):
                    del self.temp_country_name[user_id]
                    self.send_message(chat_id, f"🎉 نام کشور شما «{candidate}» ثبت شد. اکنون می‌توانید بازی را شروع کنید.")
                    self.show_main_menu(chat_id, False)
                else:
                    self.send_message(chat_id, "❌ خطا در ثبت نام. لطفاً دوباره تلاش کنید.")
                return
            else:
                # درخواست نام کشور
                if not hasattr(self, 'temp_country_name'):
                    self.temp_country_name = {}
                self.temp_country_name[user_id] = True
                self.send_message(chat_id, "🌍 به ربات جنگ جهانی خوش آمدید!\nلطفاً نام کشور خود را وارد کنید (این نام باید یکتا باشد و بعداً قابل تغییر نیست):")
                return

        # حالا کاربر نام کشور دارد، می‌تواند از منو استفاده کند
        if text == "/start":
            self.show_main_menu(chat_id, False)
            return

        # پردازش ساخت سلاح (تعداد) و بیانیه و ...
        if hasattr(self, 'temp_build') and user_id in self.temp_build:
            try:
                count = int(text.strip())
                if count <= 0:
                    raise ValueError
                weapon = self.temp_build[user_id]
                quality = self.temp_quality.get(user_id, "معمولی")
                del self.temp_build[user_id]
                if user_id in self.temp_quality:
                    del self.temp_quality[user_id]
                self.build_weapon(chat_id, user_id, weapon, quality, count)
            except:
                self.send_message(chat_id, "❌ تعداد نامعتبر. لطفاً یک عدد مثبت وارد کنید.")
            return

        if hasattr(self, 'temp_declare') and user_id in self.temp_declare:
            del self.temp_declare[user_id]
            self.send_declaration(chat_id, user_id, text, False, is_group)
            return

        # اگر هیچکدام، منوی اصلی
        self.send_message(chat_id, "از دکمه‌های زیر استفاده کنید:", reply_markup=self.get_main_menu(False))

    # ------------------- منوها -------------------
    def get_main_menu(self, is_un):
        if is_un:
            return self.get_un_menu()
        else:
            keyboard = [
                [{"text": "⚔️ وضعیت من", "callback_data": "status"}],
                [{"text": "🏭 ساخت سلاح", "callback_data": "build_menu"}, {"text": "📢 بیانیه", "callback_data": "declare"}],
                [{"text": "⚡ حمله", "callback_data": "attack_list"}, {"text": "👑 پادشاهی", "callback_data": "kingdom_menu"}],
                [{"text": "🏆 رتبه‌بندی", "callback_data": "leaderboard"}],
                [{"text": "❓ راهنما", "callback_data": "help"}]
            ]
            return {"inline_keyboard": keyboard}

    def get_un_menu(self):
        return {"inline_keyboard": [
            [{"text": "📢 پیام همگانی (خبر)", "callback_data": "broadcast_prompt"}],
            [{"text": "⛔ تحریم کشور", "callback_data": "sanction_prompt"}],
            [{"text": "🌍 بیانیه سازمان ملل", "callback_data": "un_announce_prompt"}],
            [{"text": "🔧 تنظیم کانال عضویت اجباری", "callback_data": "set_channel_prompt"}],
            [{"text": "🔄 بازخوانی منو", "callback_data": "refresh_un"}]
        ]}

    def get_build_menu(self):
        buttons = []
        for weapon in self.weapons_base.keys():
            buttons.append([{"text": f"🔫 {weapon}", "callback_data": f"build_weapon_{weapon}"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "back_to_main"}])
        return {"inline_keyboard": buttons}

    def get_quality_menu(self, weapon):
        buttons = []
        for quality, data in self.qualities.items():
            buttons.append([{"text": f"{data['emoji']} {quality} (هزینه×{data['cost_factor']} قدرت×{data['power_factor']})", "callback_data": f"build_quality_{weapon}_{quality}"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "build_menu"}])
        return {"inline_keyboard": buttons}

    def get_kingdom_menu(self):
        buttons = []
        for k in self.kingdoms.keys():
            buttons.append([{"text": f"{self.kingdoms[k]['emoji']} پیوستن به {k}", "callback_data": f"kingdom_join_{k}"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "back_to_main"}])
        return {"inline_keyboard": buttons}

    def get_attack_list(self, user_id):
        c = self.conn.cursor()
        # فقط کاربرانی که نام کشور دارند و غیر از خودش
        c.execute("SELECT user_id, country_name FROM users WHERE country_name IS NOT NULL AND user_id != ? LIMIT 10", (user_id,))
        users = c.fetchall()
        if not users:
            return None
        buttons = []
        for uid, name in users:
            buttons.append([{"text": f"⚔️ حمله به {name}", "callback_data": f"attack_{uid}"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "back_to_main"}])
        return {"inline_keyboard": buttons}

    def show_main_menu(self, chat_id, is_un):
        if is_un:
            self.send_message(chat_id, "🌐 منوی مدیریت سازمان ملل:", reply_markup=self.get_un_menu())
        else:
            self.send_message(chat_id, "🌍 به بازی جنگ جهانی خوش آمدید! از دکمه‌ها استفاده کنید:",
                              reply_markup=self.get_main_menu(False))

    # ------------------- توابع بازی -------------------
    def show_status(self, chat_id, message_id, user_id):
        user = self.get_user(user_id)
        if not user:
            text = "خطا"
        else:
            weapons = user["weapons"]
            kingdom = user["kingdom"]
            k_text = f"\n👑 پادشاهی: {kingdom} {self.kingdoms.get(kingdom, {}).get('emoji', '')}" if kingdom != "none" else ""
            text = f"⚔️ <b>وضعیت کشور {user['country_name']}</b> ⚔️\n💪 قدرت: {user['power']}\n💰 منابع: {user['resources']}\n🗡️ سلاح‌ها:\n"
            for w, quals in weapons.items():
                text += f"   • {w}: {quals['معمولی']}/{quals['پیشرفته']}/{quals['اتمی']}\n"
            text += f"🏆 پیروزی‌ها: {user['total_kills']}{k_text}"
        self.edit_message_text(chat_id, message_id, text, reply_markup=self.get_main_menu(False))

    def build_weapon(self, chat_id, user_id, weapon, quality, count):
        user = self.get_user(user_id)
        if not user:
            return
        base_cost = self.weapons_base[weapon]["cost"]
        factor = self.qualities[quality]["cost_factor"]
        total_cost = int(base_cost * factor * count)
        if user["resources"] < total_cost:
            self.send_message(chat_id, f"❌ منابع کافی ندارید! نیاز به {total_cost} واحد منابع.")
            return
        new_res = user["resources"] - total_cost
        self.update_user(user_id, "resources", new_res)
        weapons = user["weapons"]
        weapons[weapon][quality] = weapons[weapon].get(quality, 0) + count
        self.update_user(user_id, "weapons", weapons)
        self.send_message(chat_id, f"✅ {count} عدد {weapon} با کیفیت {quality} ساخته شد. منابع باقی: {new_res}")

    def send_declaration(self, chat_id, user_id, text, is_un, is_group):
        if not text.strip():
            self.send_message(chat_id, "متن بیانیه خالی است.")
            return
        user = self.get_user(user_id)
        display = self.get_display_name(user) if user else "ناشناس"
        full = f"📢 بیانیه کشور {display}:\n{text}"
        if is_group:
            self.send_message(chat_id, full)
        else:
            for uid, cname, uname in self.get_all_users():
                if uid != self.un_admin_id and cname:
                    self.send_message(uid, full)
        self.send_message(chat_id, "بیانیه ارسال شد.")

    def do_attack(self, chat_id, message_id, attacker_id, defender_id):
        attacker = self.get_user(attacker_id)
        defender = self.get_user(defender_id)
        if not attacker or not defender:
            self.edit_message_text(chat_id, message_id, "خطا در اطلاعات.", reply_markup=self.get_main_menu(False))
            return
        if attacker_id == defender_id:
            self.edit_message_text(chat_id, message_id, "نمی‌توانید به خودتان حمله کنید!", reply_markup=self.get_main_menu(False))
            return

        attack_power = attacker["power"] * self.get_kingdom_bonus(attacker_id)
        for w, quals in attacker["weapons"].items():
            base_power = self.weapons_base[w]["power"]
            for q, count in quals.items():
                power_factor = self.qualities[q]["power_factor"]
                attack_power += base_power * power_factor * count

        defend_power = defender["power"]
        for w, quals in defender["weapons"].items():
            base_power = self.weapons_base[w]["power"]
            for q, count in quals.items():
                power_factor = self.qualities[q]["power_factor"]
                defend_power += base_power * power_factor * count

        attack_roll = attack_power * random.uniform(0.8, 1.2)
        defend_roll = defend_power * random.uniform(0.8, 1.2)

        if attack_roll > defend_roll:
            loot = int(defender["resources"] * 0.3)
            new_att_res = attacker["resources"] + loot
            new_def_res = defender["resources"] - loot
            self.update_user(attacker_id, "resources", new_att_res)
            self.update_user(defender_id, "resources", new_def_res)
            self.update_user(attacker_id, "power", attacker["power"] + 10)
            self.update_user(defender_id, "power", defender["power"] - 10)
            self.update_user(attacker_id, "total_kills", attacker["total_kills"] + 1)
            self.update_kingdom_score(attacker_id, 10)
            result = f"🎉 پیروزی! شما {loot} واحد منابع غنیمت گرفتید. قدرت شما +۱۰."
        else:
            loss = int(attacker["resources"] * 0.2)
            new_att_res = attacker["resources"] - loss
            self.update_user(attacker_id, "resources", new_att_res)
            self.update_user(attacker_id, "power", attacker["power"] - 5)
            self.update_kingdom_score(defender_id, 5)
            result = f"💔 شکست! شما {loss} واحد منابع از دست دادید. قدرت شما -۵."

        self.log_war(attacker_id, defender_id, "victory" if attack_roll > defend_roll else "defeat")
        att_name = self.get_display_name(attacker)
        def_name = self.get_display_name(defender)
        self.edit_message_text(chat_id, message_id, f"نتیجه حمله به {def_name}:\n{result}", reply_markup=self.get_main_menu(False))
        self.send_message(defender_id, f"⚠️ کشور {att_name} به شما حمله کرد!\n{result}")

    def show_leaderboard(self, chat_id, message_id):
        c = self.conn.cursor()
        c.execute("SELECT country_name, total_kills, power FROM users WHERE country_name IS NOT NULL ORDER BY total_kills DESC LIMIT 10")
        top = c.fetchall()
        txt = "<b>🏆 برترین کشورها</b>\n"
        for i, (name, kills, p) in enumerate(top, 1):
            txt += f"{i}. {name} - {kills} پیروزی | قدرت {p}\n"
        txt += "\n<b>👑 رتبه پادشاهی‌ها</b>\n"
        sorted_k = sorted(self.kingdoms.items(), key=lambda x: x[1]["score"], reverse=True)
        for i, (name, data) in enumerate(sorted_k, 1):
            txt += f"{i}. {data['emoji']} {name} - امتیاز {data['score']}\n"
        self.edit_message_text(chat_id, message_id, txt, reply_markup=self.get_main_menu(False))

    def join_kingdom(self, chat_id, message_id, user_id, kingdom):
        if kingdom not in self.kingdoms:
            text = "پادشاهی نامعتبر."
        else:
            self.update_user(user_id, "kingdom", kingdom)
            self.kingdoms[kingdom]["score"] += 100
            text = f"🎉 شما به پادشاهی {kingdom} {self.kingdoms[kingdom]['emoji']} پیوستید!"
        self.edit_message_text(chat_id, message_id, text, reply_markup=self.get_main_menu(False))

    def show_help(self, chat_id, message_id):
        txt = ("<b>📖 راهنمای بازی</b>\n"
               "• سلاح‌ها سه کیفیت دارند: معمولی، پیشرفته، اتمی\n"
               "• ساخت سلاح: ابتدا نوع، سپس کیفیت، سپس تعداد\n"
               "• حمله: قدرت شما با کیفیت سلاح‌ها محاسبه می‌شود.\n"
               "• هر ساعت +۵۰ منابع.\n"
               "• پادشاهی‌ها پاداش جنگی می‌دهند.\n"
               "• از دکمه‌ها استفاده کنید.")
        self.edit_message_text(chat_id, message_id, txt, reply_markup=self.get_main_menu(False))

    # ------------------- دستورات ادمین -------------------
    def broadcast_message(self, chat_id, text, is_group):
        final = f"📢 خبر همگانی (سازمان ملل):\n{text}"
        if is_group:
            self.send_message(chat_id, final)
        else:
            for uid, cname, uname in self.get_all_users():
                if uid != self.un_admin_id and cname:
                    self.send_message(uid, final)
        self.send_message(chat_id, "خبر همگانی ارسال شد.")

    def un_announce(self, chat_id, text, is_group):
        final = f"🌐 بیانیه رسمی سازمان ملل:\n{text}"
        if is_group:
            self.send_message(chat_id, final)
        else:
            for uid, cname, uname in self.get_all_users():
                if uid != self.un_admin_id and cname:
                    self.send_message(uid, final)
        self.send_message(chat_id, "بیانیه سازمان ملل ارسال شد.")

    def sanction_user(self, chat_id, text):
        parts = text.split(maxsplit=1)
        if len(parts) < 1:
            self.send_message(chat_id, "فرمان: @username دلیل (اختیاری)")
            return
        target_uname = parts[0].lstrip("@")
        reason = parts[1] if len(parts) > 1 else "بدون دلیل"
        c = self.conn.cursor()
        c.execute("SELECT user_id FROM users WHERE username = ? OR country_name = ?", (target_uname, target_uname))
        row = c.fetchone()
        if not row:
            self.send_message(chat_id, "کاربر یافت نشد.")
            return
        self.impose_sanction(row[0], reason, hours=48)
        self.send_message(chat_id, f"⛔ {target_uname} به مدت ۴۸ ساعت تحریم شد. دلیل: {reason}")
        self.send_message(row[0], f"⛔ شما توسط سازمان ملل تحریم شدید. دلیل: {reason}")

    # ------------------- پردازش کالبک -------------------
    def handle_callback(self, callback):
        callback_id = callback["id"]
        data = callback["data"]
        from_user = callback["from"]
        user_id = str(from_user["id"])
        username = from_user.get("username", f"user_{user_id}")
        message = callback.get("message")
        if not message:
            return
        chat_id = message["chat"]["id"]
        message_id = message["message_id"]

        required_channel = self.get_required_channel()
        if required_channel and not self.get_chat_member(user_id):
            self.answer_callback_query(callback_id, "ابتدا در کانال عضو شوید!", True)
            return

        user = self.get_or_create_user(user_id, username)
        if self.is_sanctioned(user_id):
            self.answer_callback_query(callback_id, "شما تحریم هستید!", True)
            return
        is_un = (user_id == self.un_admin_id)

        # ادمین
        if is_un:
            if data == "broadcast_prompt":
                self.answer_callback_query(callback_id, "متن خبر را ارسال کنید.", False)
                self.temp_broadcast[user_id] = True
                self.send_message(chat_id, "📢 متن خبر را ارسال کنید.")
            elif data == "sanction_prompt":
                self.answer_callback_query(callback_id, "نام کاربری و دلیل را ارسال کنید.", False)
                self.temp_sanction[user_id] = True
                self.send_message(chat_id, "⛔ دستور تحریم: @username دلیل")
            elif data == "un_announce_prompt":
                self.answer_callback_query(callback_id, "متن بیانیه UN را ارسال کنید.", False)
                self.temp_un_announce[user_id] = True
                self.send_message(chat_id, "🌍 متن بیانیه را بنویسید.")
            elif data == "set_channel_prompt":
                self.answer_callback_query(callback_id, "نام کانال را بدون @ ارسال کنید.", False)
                self.temp_channel_setting[user_id] = True
                self.send_message(chat_id, "🔧 نام کانال را وارد کنید (بدون @):")
            elif data == "refresh_un":
                self.edit_message_text(chat_id, message_id, "🌐 منوی مدیریت:", reply_markup=self.get_un_menu())
            else:
                self.answer_callback_query(callback_id, "دستور نامعتبر!")
            self.answer_callback_query(callback_id)
            return

        # کاربر عادی: اگر نام کشور ندارد، اجازه نده
        if not user["country_name"]:
            self.answer_callback_query(callback_id, "لطفاً ابتدا نام کشور خود را وارد کنید.", True)
            self.send_message(chat_id, "لطفاً نام کشور خود را با ارسال یک متن وارد کنید.")
            return

        # پردازش دکمه‌های کاربر عادی
        if data == "status":
            self.show_status(chat_id, message_id, user_id)
        elif data == "build_menu":
            self.edit_message_text(chat_id, message_id, "🔨 نوع سلاح را انتخاب کنید:", reply_markup=self.get_build_menu())
        elif data == "declare":
            self.answer_callback_query(callback_id, "متن بیانیه را ارسال کنید.", False)
            self.temp_declare[user_id] = True
            self.send_message(chat_id, "📝 متن بیانیه خود را ارسال کنید.")
        elif data == "attack_list":
            kb = self.get_attack_list(user_id)
            if kb:
                self.edit_message_text(chat_id, message_id, "⚡ انتخاب حریف:", reply_markup=kb)
            else:
                self.answer_callback_query(callback_id, "هیچ کشور دیگری یافت نشد!", True)
        elif data == "kingdom_menu":
            self.edit_message_text(chat_id, message_id, "👑 به کدام پادشاهی بپیوندید؟", reply_markup=self.get_kingdom_menu())
        elif data == "leaderboard":
            self.show_leaderboard(chat_id, message_id)
        elif data == "help":
            self.show_help(chat_id, message_id)
        elif data == "back_to_main":
            self.edit_message_text(chat_id, message_id, "🌍 منوی اصلی:", reply_markup=self.get_main_menu(False))
        elif data.startswith("build_weapon_"):
            weapon = data.split("_", 2)[2]
            self.edit_message_text(chat_id, message_id, f"🔧 کیفیت {weapon}:", reply_markup=self.get_quality_menu(weapon))
        elif data.startswith("build_quality_"):
            parts = data.split("_", 3)
            weapon = parts[2]
            quality = parts[3]
            self.temp_build[user_id] = weapon
            self.temp_quality[user_id] = quality
            self.answer_callback_query(callback_id, f"تعداد {weapon} را وارد کنید:", False)
            self.send_message(chat_id, f"🔢 تعداد {weapon} (کیفیت {quality}) را عدد وارد کنید.")
        elif data.startswith("kingdom_join_"):
            kingdom = data.split("_", 2)[2]
            self.join_kingdom(chat_id, message_id, user_id, kingdom)
        elif data.startswith("attack_"):
            target_id = data.split("_", 1)[1]
            self.do_attack(chat_id, message_id, user_id, target_id)
        else:
            self.answer_callback_query(callback_id, "دستور نامعتبر!")
        self.answer_callback_query(callback_id)

    # ------------------- افزایش خودکار منابع -------------------
    def auto_resource(self):
        while True:
            time.sleep(3600)
            for uid, cname, uname in self.get_all_users():
                if uid == self.un_admin_id or not cname:
                    continue
                user = self.get_user(uid)
                if user:
                    self.update_user(uid, "resources", user["resources"] + 50)

    # ------------------- اجرا -------------------
    def run(self):
        self.temp_build = {}
        self.temp_quality = {}
        self.temp_declare = {}
        self.temp_broadcast = {}
        self.temp_un_announce = {}
        self.temp_sanction = {}
        self.temp_channel_setting = {}
        self.temp_country_name = {}
        threading.Thread(target=self.auto_resource, daemon=True).start()
        print("✅ ربات جنگ جهانی - با انتخاب نام یکتا برای هر کشور")
        while True:
            try:
                self.get_updates()
                time.sleep(1)
            except KeyboardInterrupt:
                print("ربات متوقف شد.")
                break
            except Exception as e:
                print(f"خطا: {e}")
                time.sleep(5)


if __name__ == "__main__":
    TOKEN = "1707463045:U9-jT3KjevoUgY6S5hE90iZRgKJkWsN4YLk"
    UN_ADMIN_ID = "1240624834"
    bot = WorldWarBot(TOKEN, UN_ADMIN_ID)
    bot.run()