# ============================================================
# MI ASSIST AGENT — PHASE 1
# BASIC PACKAGE — 10 CORE FEATURES
# ============================================================
# FEATURE 1:  Interactive WhatsApp Menus
# FEATURE 2:  Appointment Request Booking
# FEATURE 3:  Services & Pricing Information
# FEATURE 4:  Arabic + English Support
# FEATURE 5:  AI-Powered Free-Text Replies
# FEATURE 6:  Human Handover
# FEATURE 7:  Emergency Alerts
# FEATURE 8:  Clinic Information
# FEATURE 9:  Appointment Reminders
# FEATURE 10: Google Sheets Lead Management
# ============================================================

from flask import Flask, request
from openai import OpenAI
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler
import os, requests, gspread, pytz, json
from google.oauth2.service_account import Credentials
from datetime import datetime, timedelta

load_dotenv()

app        = Flask(__name__)
KUWAIT_TZ  = pytz.timezone("Asia/Kuwait")

# ── Groq Client ──────────────────────────────────────────────
ai_client = OpenAI(
    api_key  = os.getenv("GROQ_API_KEY"),
    base_url = "https://api.groq.com/openai/v1",
)
# NEW ✅
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# ── Environment ───────────────────────────────────────────────
VERIFY_TOKEN    = os.getenv("VERIFY_TOKEN")
WHATSAPP_TOKEN  = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")
MANAGER_PHONE   = os.getenv("MANAGER_PHONE")
DOCTOR_PHONE    = os.getenv("DOCTOR_PHONE")
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID")

# ── Clinic Config ─────────────────────────────────────────────
CLINIC = {
    "name"    : "عيادة الابتسامة الذهبية",
    "name_en" : "Al Ibtisama Al Thahabiya Dental Clinic",
    "area"    : "السالمية",
    "address" : "شارع حمد المبارك، بناية الفاطمة، الطابق الثاني",
    "address_en": "Hamad Al Mubarak St, Al Fatima Bldg, 2nd Floor, Salmiya",
    "parking" : "مواقف مجانية خلف البناية",
    "phone"   : "1234-5678",
    "doctor"  : "د. أحمد",
    "bot"     : "فهد",
}

HOURS = {
    "sat": "9ص–9م", "sun": "9ص–9م", "mon": "9ص–9م",
    "tue": "9ص–9م", "wed": "9ص–9م", "thu": "9ص–6م",
    "fri": "مغلق ❌",
}

# ── In-Memory Storage ─────────────────────────────────────────
sessions       = {}   # { phone: { step, language, booking, name, history } }
processed_ids  = set()
known_patients = set()
reminders_sent = set()

# ============================================================
# HELPERS — TIME
# ============================================================
def now_kuwait():
    return datetime.now(KUWAIT_TZ)

def is_open():
    t = now_kuwait()
    d, h = t.weekday(), t.hour
    if d == 4: return False          # Friday
    if d == 3: return 9 <= h < 18   # Thursday
    return 9 <= h < 21              # Sat-Wed

def fmt_time():
    return now_kuwait().strftime("%Y-%m-%d %H:%M")

# ============================================================
# HELPERS — SESSION
# ============================================================
def session(sender):
    if sender not in sessions:
        sessions[sender] = {
            "step": "idle", "language": "ar",
            "booking": {}, "name": "", "history": []
        }
    return sessions[sender]

def reset(sender):
    lang = sessions.get(sender, {}).get("language", "ar")
    name = sessions.get(sender, {}).get("name", "")
    sessions[sender] = {
        "step": "idle", "language": lang,
        "booking": {}, "name": name, "history": []
    }

# ============================================================
# FEATURE 10 — GOOGLE SHEETS LEAD MANAGEMENT
# ============================================================
def get_sheet(tab="Leads"):
    try:
        scopes = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = Credentials.from_service_account_file(
            "credentials.json", scopes=scopes
        )
        gc  = gspread.authorize(creds)
        wb  = gc.open_by_key(GOOGLE_SHEET_ID)
        try:
            return wb.worksheet(tab)
        except:
            ws = wb.add_worksheet(title=tab, rows=1000, cols=10)
            if tab == "Leads":
                ws.append_row(["Timestamp","Phone","Message","Type","Status","Notes"])
            elif tab == "Appointments":
                ws.append_row(["Timestamp","Phone","Name","Service","Day","Time","Reminder Sent","Status","Notes"])
            return ws
    except Exception as e:
        print(f"[Sheets] {e}")
        return None

def log_lead(sender, msg, lead_type):
    try:
        ws = get_sheet("Leads")
        if ws:
            ws.append_row([fmt_time(), sender, str(msg)[:120],
                           lead_type, "New", ""])
            print(f"[Sheets] Lead saved → {lead_type}")
    except Exception as e:
        print(f"[Sheets lead] {e}")

def log_appointment(data):
    try:
        ws = get_sheet("Appointments")
        if ws:
            ws.append_row([
                fmt_time(),
                data.get("phone",""),
                data.get("name",""),
                data.get("service",""),
                data.get("date",""),
                data.get("time",""),
                "No", "Pending", ""
            ])
            print(f"[Sheets] Appointment saved → {data.get('name','')}")
    except Exception as e:
        print(f"[Sheets appt] {e}")

# ============================================================
# FEATURE 9 — APPOINTMENT REMINDERS (Scheduler)
# ============================================================
def send_reminders():
    """Runs every hour — sends reminders for tomorrow's appointments"""
    try:
        ws = get_sheet("Appointments")
        if not ws:
            return
        rows = ws.get_all_records()
        tomorrow = (now_kuwait() + timedelta(days=1)).strftime("%Y-%m-%d")

        for i, row in enumerate(rows, start=2):
            if (str(row.get("Status","")) == "Pending"
                    and str(row.get("Reminder Sent","")) == "No"
                    and str(row.get("Day","")) == tomorrow):

                phone   = str(row.get("Phone",""))
                name    = str(row.get("Name",""))
                service = str(row.get("Service",""))
                time_   = str(row.get("Time",""))

                reminder_ar = (
                    f"تذكير بموعدك 🔔\n\n"
                    f"هلا {name}!\n"
                    f"عندك موعد بكرة 📅\n\n"
                    f"🦷 الخدمة: {service}\n"
                    f"⏰ الوقت: {time_}\n"
                    f"📍 {CLINIC['name']}\n\n"
                    f"تأكيد أو تغيير الموعد؟\n"
                    f"📞 {CLINIC['phone']}"
                )
                send_text(phone, reminder_ar)
                ws.update_cell(i, 7, "Yes")
                print(f"[Reminder] Sent to {phone}")
    except Exception as e:
        print(f"[Reminder job] {e}")

scheduler = BackgroundScheduler(timezone=KUWAIT_TZ)
scheduler.add_job(send_reminders, "interval", hours=1)
scheduler.start()

# ============================================================
# WHATSAPP SEND FUNCTIONS
# ============================================================
def _post(payload):
    url     = f"https://graph.facebook.com/v21.0/{PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}",
               "Content-Type": "application/json"}
    try:
        r = requests.post(url, headers=headers,
                          json=payload, timeout=15)
        if r.status_code != 200:
            print(f"[WA] {r.status_code} {r.text[:200]}")
    except Exception as e:
        print(f"[WA send] {e}")

def send_text(to, text):
    _post({
        "messaging_product": "whatsapp",
        "to": to, "type": "text",
        "text": {"body": text}
    })

def send_buttons(to, body, buttons):
    """Max 3 buttons"""
    _post({
        "messaging_product": "whatsapp",
        "to": to, "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": body},
            "action": {"buttons": [
                {"type": "reply",
                 "reply": {"id": b["id"], "title": b["title"][:20]}}
                for b in buttons[:3]
            ]}
        }
    })

def send_list(to, body, btn_label, sections):
    """List menu — up to 10 items"""
    _post({
        "messaging_product": "whatsapp",
        "to": to, "type": "interactive",
        "interactive": {
            "type": "list",
            "body": {"text": body},
            "action": {"button": btn_label, "sections": sections}
        }
    })

# ============================================================
# FEATURE 7 — EMERGENCY ALERTS
# ============================================================
EMERGENCY_WORDS = [
    "ألم شديد","انكسر سني","تورم","نزيف","لا أتحمل",
    "emergency","urgent","وجع مو طبيعي","سقط سني","ضربة",
    "ما أقدر أنام","خايف","severe pain","broken tooth","swelling"
]
COMPLAINT_WORDS = [
    "زين مو","مشكلة","complaint","مو راضي","وجع بعد",
    "ما عجبني","سيء","غلط","مو صح","خسارة"
]

def is_emergency(text):
    t = text.lower()
    return any(w in t for w in EMERGENCY_WORDS)

def is_complaint(text):
    t = text.lower()
    return any(w in t for w in COMPLAINT_WORDS)

def alert_doctor(sender, msg):
    if DOCTOR_PHONE:
        send_text(DOCTOR_PHONE,
            f"🚨 EMERGENCY ALERT!\n"
            f"Patient: +{sender}\n"
            f"Message: {msg[:200]}\n"
            f"Time: {fmt_time()} (Kuwait)"
        )
        print(f"[Alert] Emergency → doctor")

def alert_manager(sender, msg, reason="Complaint"):
    if MANAGER_PHONE:
        send_text(MANAGER_PHONE,
            f"⚠️ {reason.upper()}!\n"
            f"Patient: +{sender}\n"
            f"Message: {msg[:200]}\n"
            f"Time: {fmt_time()} (Kuwait)"
        )
        print(f"[Alert] {reason} → manager")

# ============================================================
# FEATURE 1 — INTERACTIVE WHATSAPP MENUS
# ============================================================
def main_menu(to, lang, name=""):
    greet = (f"هلا {name}! 👋" if name else "هلا وغلا! 👋") if lang == "ar" else \
            (f"Hello {name}! 👋" if name else "Hello! 👋")

    if lang == "ar":
        send_list(to,
            f"{greet}\n"
            f"أنا {CLINIC['bot']}، مساعدك الذكي في\n"
            f"{CLINIC['name']} 😊\n\n"
            "كيف أقدر أساعدك اليوم؟",
            "اختر من القائمة 👇",
            [{"title": "خدماتنا", "rows": [
                {"id": "M_BOOK",      "title": "📅 حجز موعد",           "description": "احجز موعدك الحين"},
                {"id": "M_SERVICES",  "title": "🦷 خدماتنا",             "description": "كل خدماتنا"},
                {"id": "M_PRICES",    "title": "💰 الأسعار",             "description": "قائمة أسعار كاملة"},
                {"id": "M_INSURANCE", "title": "🏥 التأمين",             "description": "التأمينات المقبولة"},
                {"id": "M_LOCATION",  "title": "📍 الموقع والأوقات",     "description": "وين نحن"},
                {"id": "M_EMERGENCY", "title": "🚨 طوارئ",               "description": "ألم أو حالة عاجلة"},
                {"id": "M_HUMAN",     "title": "👤 تكلم موظف",           "description": "تواصل مع فريقنا"},
                {"id": "M_AI",        "title": "🤖 اسأل الذكاء الاصطناعي","description": "أي سؤال ثاني"},
            ]}]
        )
    else:
        send_list(to,
            f"{greet}\n"
            f"I'm {CLINIC['bot']}, your AI assistant at\n"
            f"{CLINIC['name_en']} 😊\n\n"
            "How can I help you today?",
            "Choose an option 👇",
            [{"title": "Our Services", "rows": [
                {"id": "M_BOOK",      "title": "📅 Book Appointment",   "description": "Book your slot now"},
                {"id": "M_SERVICES",  "title": "🦷 Our Services",       "description": "View all services"},
                {"id": "M_PRICES",    "title": "💰 Prices",             "description": "Full price list"},
                {"id": "M_INSURANCE", "title": "🏥 Insurance",          "description": "Accepted insurance"},
                {"id": "M_LOCATION",  "title": "📍 Location & Hours",   "description": "Find us"},
                {"id": "M_EMERGENCY", "title": "🚨 Emergency",          "description": "Urgent dental pain"},
                {"id": "M_HUMAN",     "title": "👤 Talk to Staff",      "description": "Human support"},
                {"id": "M_AI",        "title": "🤖 Ask AI",             "description": "Any other question"},
            ]}]
        )

def service_menu(to, lang, prefix="S"):
    if lang == "ar":
        send_list(to, "🦷 اختر الخدمة:", "اختر 👇",
            [{"title": "الخدمات", "rows": [
                {"id": f"{prefix}_CHECKUP",    "title": "🔍 كشف وتنظيف",    "description": "10–25 KWD"},
                {"id": f"{prefix}_FILLING",    "title": "🦷 حشوات",         "description": "20–100 KWD"},
                {"id": f"{prefix}_EXTRACTION", "title": "🔧 خلع",           "description": "15–80 KWD"},
                {"id": f"{prefix}_WHITENING",  "title": "✨ تبييض",         "description": "80 KWD"},
                {"id": f"{prefix}_BRACES",     "title": "😁 تقويم",         "description": "250–900 KWD"},
                {"id": f"{prefix}_CROWN",      "title": "👑 تركيبات",       "description": "80–450 KWD"},
                {"id": f"{prefix}_IMPLANT",    "title": "🌱 زراعة",         "description": "350–500 KWD"},
                {"id": f"{prefix}_VENEER",     "title": "💎 فينير وهوليوود","description": "150–1,200 KWD"},
                {"id": "M_BACK",               "title": "🔙 رجوع",          "description": ""},
            ]}]
        )
    else:
        send_list(to, "🦷 Choose a service:", "Select 👇",
            [{"title": "Services", "rows": [
                {"id": f"{prefix}_CHECKUP",    "title": "🔍 Checkup & Cleaning","description": "10–25 KWD"},
                {"id": f"{prefix}_FILLING",    "title": "🦷 Fillings",          "description": "20–100 KWD"},
                {"id": f"{prefix}_EXTRACTION", "title": "🔧 Extraction",        "description": "15–80 KWD"},
                {"id": f"{prefix}_WHITENING",  "title": "✨ Whitening",         "description": "80 KWD"},
                {"id": f"{prefix}_BRACES",     "title": "😁 Braces",           "description": "250–900 KWD"},
                {"id": f"{prefix}_CROWN",      "title": "👑 Crown & Bridge",    "description": "80–450 KWD"},
                {"id": f"{prefix}_IMPLANT",    "title": "🌱 Implants",         "description": "350–500 KWD"},
                {"id": f"{prefix}_VENEER",     "title": "💎 Veneers & Hollywood","description": "150–1,200 KWD"},
                {"id": "M_BACK",               "title": "🔙 Back",             "description": ""},
            ]}]
        )

def day_menu(to, lang):
    if lang == "ar":
        send_list(to, "📅 أي يوم يناسبك؟", "اختر اليوم 👇",
            [{"title": "الأيام", "rows": [
                {"id": "D_TODAY",    "title": "📅 اليوم",    "description": ""},
                {"id": "D_TOMORROW", "title": "📅 بكرة",     "description": ""},
                {"id": "D_SAT",      "title": "📅 السبت",    "description": "9ص–9م"},
                {"id": "D_SUN",      "title": "📅 الأحد",    "description": "9ص–9م"},
                {"id": "D_MON",      "title": "📅 الاثنين",  "description": "9ص–9م"},
                {"id": "D_TUE",      "title": "📅 الثلاثاء", "description": "9ص–9م"},
                {"id": "D_WED",      "title": "📅 الأربعاء", "description": "9ص–9م"},
                {"id": "D_THU",      "title": "📅 الخميس",   "description": "9ص–6م"},
                {"id": "M_BACK",     "title": "🔙 رجوع",     "description": ""},
            ]}]
        )
    else:
        send_list(to, "📅 Which day works for you?", "Choose day 👇",
            [{"title": "Days", "rows": [
                {"id": "D_TODAY",    "title": "📅 Today",     "description": ""},
                {"id": "D_TOMORROW", "title": "📅 Tomorrow",  "description": ""},
                {"id": "D_SAT",      "title": "📅 Saturday",  "description": "9AM–9PM"},
                {"id": "D_SUN",      "title": "📅 Sunday",    "description": "9AM–9PM"},
                {"id": "D_MON",      "title": "📅 Monday",    "description": "9AM–9PM"},
                {"id": "D_TUE",      "title": "📅 Tuesday",   "description": "9AM–9PM"},
                {"id": "D_WED",      "title": "📅 Wednesday", "description": "9AM–9PM"},
                {"id": "D_THU",      "title": "📅 Thursday",  "description": "9AM–6PM"},
                {"id": "M_BACK",     "title": "🔙 Back",      "description": ""},
            ]}]
        )

def time_menu(to, lang):
    if lang == "ar":
        send_list(to, "⏰ أي وقت تفضل؟", "اختر الوقت 👇",
            [{"title": "الأوقات", "rows": [
                {"id": "T_0900", "title": "🕘 9:00 صباح",  "description": ""},
                {"id": "T_1000", "title": "🕙 10:00 صباح", "description": ""},
                {"id": "T_1100", "title": "🕚 11:00 صباح", "description": ""},
                {"id": "T_1200", "title": "🕛 12:00 ظهر",  "description": ""},
                {"id": "T_1400", "title": "🕑 2:00 عصر",   "description": ""},
                {"id": "T_1600", "title": "🕓 4:00 عصر",   "description": ""},
                {"id": "T_1800", "title": "🕕 6:00 مساء",  "description": ""},
                {"id": "T_2000", "title": "🕗 8:00 مساء",  "description": ""},
                {"id": "M_BACK", "title": "🔙 رجوع",       "description": ""},
            ]}]
        )
    else:
        send_list(to, "⏰ What time do you prefer?", "Choose time 👇",
            [{"title": "Times", "rows": [
                {"id": "T_0900", "title": "🕘 9:00 AM",  "description": ""},
                {"id": "T_1000", "title": "🕙 10:00 AM", "description": ""},
                {"id": "T_1100", "title": "🕚 11:00 AM", "description": ""},
                {"id": "T_1200", "title": "🕛 12:00 PM", "description": ""},
                {"id": "T_1400", "title": "🕑 2:00 PM",  "description": ""},
                {"id": "T_1600", "title": "🕓 4:00 PM",  "description": ""},
                {"id": "T_1800", "title": "🕕 6:00 PM",  "description": ""},
                {"id": "T_2000", "title": "🕗 8:00 PM",  "description": ""},
                {"id": "M_BACK", "title": "🔙 Back",     "description": ""},
            ]}]
        )

# ============================================================
# DATA MAPS
# ============================================================
DAYS = {
    "D_TODAY":    {"ar": "اليوم",      "en": "Today"},
    "D_TOMORROW": {"ar": "بكرة",       "en": "Tomorrow"},
    "D_SAT":      {"ar": "السبت",      "en": "Saturday"},
    "D_SUN":      {"ar": "الأحد",      "en": "Sunday"},
    "D_MON":      {"ar": "الاثنين",    "en": "Monday"},
    "D_TUE":      {"ar": "الثلاثاء",   "en": "Tuesday"},
    "D_WED":      {"ar": "الأربعاء",   "en": "Wednesday"},
    "D_THU":      {"ar": "الخميس",     "en": "Thursday"},
}
TIMES = {
    "T_0900": {"ar": "9:00 صباح",  "en": "9:00 AM"},
    "T_1000": {"ar": "10:00 صباح", "en": "10:00 AM"},
    "T_1100": {"ar": "11:00 صباح", "en": "11:00 AM"},
    "T_1200": {"ar": "12:00 ظهر",  "en": "12:00 PM"},
    "T_1400": {"ar": "2:00 عصر",   "en": "2:00 PM"},
    "T_1600": {"ar": "4:00 عصر",   "en": "4:00 PM"},
    "T_1800": {"ar": "6:00 مساء",  "en": "6:00 PM"},
    "T_2000": {"ar": "8:00 مساء",  "en": "8:00 PM"},
}
SERVICES = {
    "CHECKUP":    {"ar": "كشف وتنظيف",    "en": "Checkup & Cleaning"},
    "FILLING":    {"ar": "حشو",           "en": "Filling"},
    "EXTRACTION": {"ar": "خلع سن",        "en": "Extraction"},
    "WHITENING":  {"ar": "تبييض أسنان",   "en": "Whitening"},
    "BRACES":     {"ar": "تقويم",         "en": "Braces"},
    "CROWN":      {"ar": "تركيبات",       "en": "Crown & Bridge"},
    "IMPLANT":    {"ar": "زراعة أسنان",   "en": "Dental Implant"},
    "VENEER":     {"ar": "فينير وهوليوود","en": "Veneer & Hollywood"},
}

# ============================================================
# FEATURE 3 — SERVICES & PRICING INFORMATION
# ============================================================
SERVICE_DETAIL = {
    "CHECKUP": {
        "ar": (
            "🔍 *كشف وتنظيف الأسنان*\n\n"
            "• كشف شامل: 10 KWD\n"
            "• تنظيف وتلميع: 25 KWD\n"
            "• أشعة بانورامية: 15 KWD\n"
            "• أشعة عادية: 5 KWD\n\n"
            "⏱ المدة: 30–45 دقيقة\n"
            "✅ لا يحتاج تحضير مسبق"
        ),
        "en": (
            "🔍 *Checkup & Cleaning*\n\n"
            "• Full checkup: 10 KWD\n"
            "• Cleaning & polish: 25 KWD\n"
            "• Panoramic X-ray: 15 KWD\n"
            "• Single X-ray: 5 KWD\n\n"
            "⏱ Duration: 30–45 mins\n"
            "✅ No preparation needed"
        )
    },
    "FILLING": {
        "ar": (
            "🦷 *الحشوات*\n\n"
            "• حشو عادي: 20 KWD\n"
            "• حشو تجميلي: 35 KWD\n"
            "• حشو جذر بسيط: 60 KWD\n"
            "• حشو جذر معقد: 100 KWD\n\n"
            "⏱ المدة: 30–90 دقيقة"
        ),
        "en": (
            "🦷 *Fillings*\n\n"
            "• Regular filling: 20 KWD\n"
            "• Cosmetic filling: 35 KWD\n"
            "• Simple root canal: 60 KWD\n"
            "• Complex root canal: 100 KWD\n\n"
            "⏱ Duration: 30–90 mins"
        )
    },
    "EXTRACTION": {
        "ar": (
            "🔧 *الخلع*\n\n"
            "• خلع عادي: 15–20 KWD\n"
            "• خلع جراحي: 25–30 KWD\n"
            "• ضرس العقل: 40–80 KWD\n\n"
            "⏱ المدة: 20–60 دقيقة"
        ),
        "en": (
            "🔧 *Extraction*\n\n"
            "• Simple extraction: 15–20 KWD\n"
            "• Surgical extraction: 25–30 KWD\n"
            "• Wisdom tooth: 40–80 KWD\n\n"
            "⏱ Duration: 20–60 mins"
        )
    },
    "WHITENING": {
        "ar": (
            "✨ *تبييض الأسنان*\n\n"
            "• تبييض بالجهاز: 80 KWD\n\n"
            "⏱ جلسة واحدة — 60–90 دقيقة\n"
            "✅ نتيجة واضحة من أول يوم!\n"
            "💡 يُنصح بتنظيف الأسنان قبله"
        ),
        "en": (
            "✨ *Teeth Whitening*\n\n"
            "• Professional whitening: 80 KWD\n\n"
            "⏱ One session — 60–90 mins\n"
            "✅ Visible results same day!\n"
            "💡 Cleaning recommended before"
        )
    },
    "BRACES": {
        "ar": (
            "😁 *التقويم*\n\n"
            "• تقويم معدني: 450 KWD\n"
            "• انفيزالاين: 900+ KWD\n"
            "• تقويم ثابت (جهة): 250 KWD\n"
            "• استشارة: 20 KWD (تُخصم)\n\n"
            "⏱ 12–24 شهر إجمالي"
        ),
        "en": (
            "😁 *Braces*\n\n"
            "• Metal braces: 450 KWD\n"
            "• Invisalign: 900+ KWD\n"
            "• Fixed retainer: 250 KWD\n"
            "• Consultation: 20 KWD (deducted)\n\n"
            "⏱ Total: 12–24 months"
        )
    },
    "CROWN": {
        "ar": (
            "👑 *التركيبات والكراون*\n\n"
            "• كراون زركون: 120–180 KWD\n"
            "• كراون معدني: 80 KWD\n"
            "• جسر (3 وحدات): 300–450 KWD\n"
            "• طقم كامل: 300 KWD\n"
            "• طقم جزئي: 150–200 KWD"
        ),
        "en": (
            "👑 *Crowns & Bridges*\n\n"
            "• Zirconia crown: 120–180 KWD\n"
            "• Metal crown: 80 KWD\n"
            "• Bridge (3 units): 300–450 KWD\n"
            "• Full denture: 300 KWD\n"
            "• Partial denture: 150–200 KWD"
        )
    },
    "IMPLANT": {
        "ar": (
            "🌱 *زراعة الأسنان*\n\n"
            "• زراعة واحدة (شامل التاج): 350–500 KWD\n"
            "• زراعة متعددة: يُحدد بعد الكشف\n"
            "• استشارة زراعة: *مجانية* ✅\n\n"
            "⏱ العملية: 1–2 ساعة\n"
            "💡 الأفضل للسن المفقود"
        ),
        "en": (
            "🌱 *Dental Implants*\n\n"
            "• Single implant (with crown): 350–500 KWD\n"
            "• Multiple implants: assessed after checkup\n"
            "• Consultation: *FREE* ✅\n\n"
            "⏱ Procedure: 1–2 hours\n"
            "💡 Best permanent solution"
        )
    },
    "VENEER": {
        "ar": (
            "💎 *الفينير وهوليوود سمايل*\n\n"
            "• فينير (للسن): 150 KWD\n"
            "• فينير 6 أسنان: 800 KWD\n"
            "• هوليوود سمايل (10 أسنان): 1,200 KWD\n\n"
            "✨ نتيجة طبيعية ومذهلة\n"
            "⏱ جلستين في الغالب"
        ),
        "en": (
            "💎 *Veneers & Hollywood Smile*\n\n"
            "• Single veneer: 150 KWD\n"
            "• 6 front veneers: 800 KWD\n"
            "• Hollywood smile (10): 1,200 KWD\n\n"
            "✨ Natural stunning results\n"
            "⏱ Usually 2 sessions"
        )
    },
}

# ============================================================
# FEATURE 5 — AI-POWERED FREE-TEXT REPLIES (Groq)
# ============================================================
AI_SYSTEM = f"""
أنت "{CLINIC['bot']}" — مساعد ذكاء اصطناعي لـ {CLINIC['name']} في السالمية، الكويت.
رد دايماً بالكويتي الخليجي الأصيل.
استخدم: هلا، شنو، وين، تبي، أبي، بس، زين، الحين، ليش، شلونك.
أوقات الدوام: السبت–الأربعاء 9ص–9م، الخميس 9ص–6م، الجمعة مغلق.
الموقع: {CLINIC['address']}.
الهاتف: {CLINIC['phone']}.
ما تعطي أي تشخيص طبي.
ما ترسل أكثر من 5 أسطر.
نهاية كل رسالة بسؤال واحد.
"""

def ai_reply(sender, message, lang):
    s = session(sender)
    s["history"].append({"role": "user", "content": message})
    if len(s["history"]) > 10:
        s["history"] = s["history"][-10:]
    try:
        msgs = [{"role": "system", "content": AI_SYSTEM}]
        if lang == "en":
            msgs.append({"role": "system",
                "content": "Patient writes in English. Reply in friendly English."})
        msgs += s["history"]
        resp = ai_client.chat.completions.create(
            model=GROQ_MODEL, messages=msgs,
            max_tokens=300, temperature=0.7
        )
        reply = resp.choices[0].message.content.strip()
        s["history"].append({"role": "assistant", "content": reply})
        return reply
    except Exception as e:
        print(f"[Groq] {e}")
        return (f"عذراً، في مشكلة بسيطة 😅\nكلمونا: {CLINIC['phone']}" if lang == "ar"
                else f"Sorry, technical issue 😅\nCall us: {CLINIC['phone']}")

# ============================================================
# FEATURE 4 — LANGUAGE DETECTION
# ============================================================
def detect_lang(text):
    ar_chars = sum(1 for c in text if "\u0600" <= c <= "\u06FF")
    return "ar" if ar_chars > len(text) * 0.2 else "en"

MENU_TRIGGERS = [
    "hi","hello","hey","start","menu","مرحبا","هلا","السلام",
    "اهلا","مساء","صباح","ابدأ","القائمة","رجوع","main","back","مرحبا"
]

def wants_menu(text):
    return any(t in text.lower() for t in MENU_TRIGGERS)

# ============================================================
# BUTTON HANDLER
# ============================================================
def handle_button(sender, btn_id, s, lang):

    # ── BACK ──────────────────────────────────────────────────
    if btn_id == "M_BACK":
        reset(sender)
        main_menu(sender, lang, session(sender).get("name",""))
        return

    # ── MAIN MENU ─────────────────────────────────────────────
    if btn_id == "M_BOOK":
        s["step"] = "BOOK_SVC"
        s["booking"] = {}
        service_menu(sender, lang, prefix="B")
        return

    if btn_id == "M_SERVICES":
        service_menu(sender, lang, prefix="S")
        return

    # FEATURE 3 — Prices
    if btn_id == "M_PRICES":
        price_text_ar = (
            "💰 *قائمة الأسعار الكاملة*\n\n"
            "🔍 كشف شامل: 10 KWD\n"
            "🧹 تنظيف: 25 KWD\n"
            "🦷 حشو عادي: 20 KWD\n"
            "🦷 حشو تجميلي: 35 KWD\n"
            "🔧 خلع عادي: 15–20 KWD\n"
            "🔧 ضرس عقل: 40–80 KWD\n"
            "✨ تبييض: 80 KWD\n"
            "👑 كراون زركون: 120–180 KWD\n"
            "😁 تقويم معدني: 450 KWD\n"
            "😁 انفيزالاين: 900+ KWD\n"
            "🌱 زراعة: 350–500 KWD\n"
            "💎 فينير: 150 KWD/سن\n"
            "💎 هوليوود سمايل: 1,200 KWD\n\n"
            "💳 الدفع: كاش / KNET / فيزا / تقسيط"
        )
        price_text_en = (
            "💰 *Full Price List*\n\n"
            "🔍 Full checkup: 10 KWD\n"
            "🧹 Cleaning: 25 KWD\n"
            "🦷 Regular filling: 20 KWD\n"
            "🦷 Cosmetic filling: 35 KWD\n"
            "🔧 Simple extraction: 15–20 KWD\n"
            "🔧 Wisdom tooth: 40–80 KWD\n"
            "✨ Whitening: 80 KWD\n"
            "👑 Zirconia crown: 120–180 KWD\n"
            "😁 Metal braces: 450 KWD\n"
            "😁 Invisalign: 900+ KWD\n"
            "🌱 Implant: 350–500 KWD\n"
            "💎 Veneer: 150 KWD/tooth\n"
            "💎 Hollywood smile: 1,200 KWD\n\n"
            "💳 Payment: Cash / KNET / Visa / Installment"
        )
        send_text(sender, price_text_ar if lang == "ar" else price_text_en)
        send_buttons(sender,
            "تبي تحجز موعد؟ 😊" if lang == "ar" else "Want to book? 😊",
            [{"id": "M_BOOK",  "title": "📅 احجز الحين" if lang == "ar" else "📅 Book Now"},
             {"id": "M_BACK",  "title": "🏠 القائمة"    if lang == "ar" else "🏠 Menu"}]
        )
        return

    if btn_id == "M_INSURANCE":
        send_text(sender,
            "🏥 *التأمينات المقبولة*\n\n"
            "✅ GIG Insurance (ميدنت)\n"
            "✅ Bupa Arabia\n"
            "✅ Allianz Care\n"
            "✅ AXA Gulf\n"
            "✅ Warba Insurance\n"
            "✅ Al Ahleia Insurance\n"
            "✅ Kuwait Insurance (KIC)\n\n"
            "❌ تأمين حكومي: غير مقبول\n"
            "❌ CNET: غير مقبول\n\n"
            "💡 بعض التأمينات تغطي جزء —\n"
            "تأكد من شركتك قبل الموعد 🙏"
            if lang == "ar" else
            "🏥 *Accepted Insurance*\n\n"
            "✅ GIG Insurance\n✅ Bupa Arabia\n"
            "✅ Allianz Care\n✅ AXA Gulf\n"
            "✅ Warba Insurance\n✅ Al Ahleia\n"
            "✅ Kuwait Insurance (KIC)\n\n"
            "❌ Government insurance: Not accepted\n"
            "❌ CNET: Not accepted\n\n"
            "💡 Some plans cover partial only —\n"
            "verify with your provider first 🙏"
        )
        send_buttons(sender,
            "تبي تحجز؟ 😊" if lang == "ar" else "Want to book? 😊",
            [{"id": "M_BOOK", "title": "📅 احجز" if lang == "ar" else "📅 Book"},
             {"id": "M_BACK", "title": "🏠 القائمة" if lang == "ar" else "🏠 Menu"}]
        )
        return

    # FEATURE 8 — Clinic Information
    if btn_id == "M_LOCATION":
        send_text(sender,
            f"📍 *موقعنا وأوقات الدوام*\n\n"
            f"🏥 {CLINIC['name']}\n"
            f"📌 {CLINIC['address']}\n"
            f"🅿️ {CLINIC['parking']}\n"
            f"🏢 الطابق الثاني — يمين من المصعد\n"
            f"📌 جنب صيدلية الدواء، قبالة كودو\n\n"
            f"⏰ أوقات الدوام:\n"
            f"السبت–الأربعاء: 9ص–9م\n"
            f"الخميس: 9ص–6م\n"
            f"الجمعة: مغلق ❌\n\n"
            f"📞 {CLINIC['phone']}"
            if lang == "ar" else
            f"📍 *Location & Hours*\n\n"
            f"🏥 {CLINIC['name_en']}\n"
            f"📌 {CLINIC['address_en']}\n"
            f"🅿️ Free parking behind building\n"
            f"📌 Next to Al Dawa Pharmacy, opp. Hardees\n\n"
            f"⏰ Working Hours:\n"
            f"Sat–Wed: 9AM–9PM\n"
            f"Thu: 9AM–6PM\n"
            f"Fri: Closed ❌\n\n"
            f"📞 {CLINIC['phone']}"
        )
        send_buttons(sender,
            "تبي تحجز؟ 😊" if lang == "ar" else "Want to book? 😊",
            [{"id": "M_BOOK", "title": "📅 احجز الحين" if lang == "ar" else "📅 Book Now"},
             {"id": "M_BACK", "title": "🏠 القائمة"    if lang == "ar" else "🏠 Menu"}]
        )
        return

    # FEATURE 7 — Emergency
    if btn_id == "M_EMERGENCY":
        alert_doctor(sender, "Emergency button pressed by patient")
        log_lead(sender, "Emergency button", "EMERGENCY")
        send_text(sender,
            f"🚨 *حالة طارئة!*\n\n"
            f"رسالتك وصلت للدكتور الحين!\n\n"
            f"📞 اتصل فوراً: {CLINIC['phone']}\n\n"
            f"إذا الألم شديد جداً روح أقرب طوارئ 🏥\n\n"
            f"خبرني: الألم وين بالضبط؟ 😟"
            if lang == "ar" else
            f"🚨 *Emergency!*\n\n"
            f"Your message has reached the doctor!\n\n"
            f"📞 Call immediately: {CLINIC['phone']}\n\n"
            f"If pain is severe, go to nearest ER 🏥\n\n"
            f"Where exactly is the pain? 😟"
        )
        return

    # FEATURE 6 — Human Handover
    if btn_id == "M_HUMAN":
        log_lead(sender, "Human support requested", "Human Request")
        alert_manager(sender, "Human support requested", "Human Request")
        send_text(sender,
            f"👤 *طلب موظف*\n\n"
            f"زين! راح يتواصل معك أحد من فريقنا\n"
            f"خلال 15–30 دقيقة 🙏\n\n"
            f"أو اتصل مباشرة:\n"
            f"📞 {CLINIC['phone']}\n\n"
            f"ساعات العمل:\n"
            f"السبت–الأربعاء: 9ص–9م\n"
            f"الخميس: 9ص–6م"
            if lang == "ar" else
            f"👤 *Staff Request*\n\n"
            f"Got it! A team member will contact you\n"
            f"within 15–30 minutes 🙏\n\n"
            f"Or call directly:\n"
            f"📞 {CLINIC['phone']}\n\n"
            f"Hours: Sat–Wed 9AM–9PM | Thu 9AM–6PM"
        )
        return

    # AI Mode
    if btn_id == "M_AI":
        s["step"] = "AI_CHAT"
        send_text(sender,
            "🤖 تفضل! اسألني أي شي 😊\n\n"
            "مثال:\n• كم مدة عملية الزراعة؟\n"
            "• هل الحشو مؤلم؟\n• متى أشوف نتيجة التبييض؟"
            if lang == "ar" else
            "🤖 Go ahead! Ask me anything 😊\n\n"
            "Examples:\n• How long does an implant take?\n"
            "• Is filling painful?\n• When do I see whitening results?"
        )
        return

    # ── SERVICE DETAILS (S_ prefix) ──────────────────────────
    for svc_key in SERVICE_DETAIL:
        if btn_id == f"S_{svc_key}":
            detail = SERVICE_DETAIL[svc_key]
            send_text(sender, detail.get(lang, detail["ar"]))
            send_buttons(sender,
                "تبي تحجز لهذي الخدمة؟ 😊" if lang == "ar"
                else "Want to book this service? 😊",
                [{"id": "M_BOOK",     "title": "📅 احجز الحين"   if lang == "ar" else "📅 Book Now"},
                 {"id": "M_SERVICES", "title": "🔙 خدمات ثانية"  if lang == "ar" else "🔙 More Services"},
                 {"id": "M_BACK",     "title": "🏠 القائمة"       if lang == "ar" else "🏠 Menu"}]
            )
            return

    # ── BOOKING FLOW ─────────────────────────────────────────
    # Step 1: Service selected
    for svc_key in SERVICES:
        if btn_id == f"B_{svc_key}":
            s["booking"]["service"] = SERVICES[svc_key].get(lang, SERVICES[svc_key]["ar"])
            s["step"] = "BOOK_DAY"
            day_menu(sender, lang)
            return

    # Step 2: Day selected
    if btn_id in DAYS:
        s["booking"]["date"] = DAYS[btn_id].get(lang, DAYS[btn_id]["ar"])
        s["step"] = "BOOK_TIME"
        time_menu(sender, lang)
        return

    # Step 3: Time selected
    if btn_id in TIMES:
        s["booking"]["time"] = TIMES[btn_id].get(lang, TIMES[btn_id]["ar"])
        s["step"] = "BOOK_NAME"
        send_text(sender,
            f"✅ تقريباً خلصنا!\n\n"
            f"🦷 الخدمة: {s['booking'].get('service','')}\n"
            f"📅 اليوم:  {s['booking'].get('date','')}\n"
            f"⏰ الوقت:  {s['booking'].get('time','')}\n\n"
            f"آخر شي — شنو اسمك الكامل؟ 😊"
            if lang == "ar" else
            f"✅ Almost done!\n\n"
            f"🦷 Service: {s['booking'].get('service','')}\n"
            f"📅 Day:     {s['booking'].get('date','')}\n"
            f"⏰ Time:    {s['booking'].get('time','')}\n\n"
            f"Last step — what is your full name? 😊"
        )
        return

    # Default fallback
    main_menu(sender, lang, s.get("name",""))

# ============================================================
# WEBHOOK — VERIFY (GET)
# ============================================================
@app.route("/webhook", methods=["GET"])
def verify():
    if (request.args.get("hub.mode") == "subscribe"
            and request.args.get("hub.verify_token") == VERIFY_TOKEN):
        return request.args.get("hub.challenge",""), 200
    return "Forbidden", 403

# ============================================================
# WEBHOOK — MESSAGES (POST)
# ============================================================
@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(silent=True) or {}

    try:
        value    = data["entry"][0]["changes"][0]["value"]
        messages = value.get("messages")
        if not messages:
            return "ok", 200
        msg    = messages[0]
        msg_id = msg.get("id")
        sender = msg["from"]
    except (KeyError, IndexError):
        return "ok", 200

    if msg_id in processed_ids:
        return "ok", 200
    processed_ids.add(msg_id)
    if len(processed_ids) > 1000:
        processed_ids.clear()

    s    = session(sender)
    lang = s.get("language","ar")

    # ── New patient ───────────────────────────────────────────
    if sender not in known_patients:
        known_patients.add(sender)
        log_lead(sender, "New patient joined", "New Patient")
        print(f"[New] {sender}")

    # ── Interactive (button / list tap) ───────────────────────
    if msg.get("type") == "interactive":
        itype = msg["interactive"]["type"]
        if itype == "button_reply":
            btn_id = msg["interactive"]["button_reply"]["id"]
        elif itype == "list_reply":
            btn_id = msg["interactive"]["list_reply"]["id"]
        else:
            return "ok", 200
        handle_button(sender, btn_id, s, lang)
        return "ok", 200

    # ── Text only ─────────────────────────────────────────────
    if msg.get("type") != "text":
        send_text(sender,
            "ممكن تكتب نص بس؟ 🙏" if lang == "ar"
            else "Please send text only 🙏")
        return "ok", 200

    text = msg["text"]["body"].strip()
    if not text:
        return "ok", 200

    # Update language
    lang = detect_lang(text)
    s["language"] = lang

    # ── FEATURE 7: Emergency detection ───────────────────────
    if is_emergency(text):
        alert_doctor(sender, text)
        log_lead(sender, text, "EMERGENCY")
        send_text(sender,
            f"والله هذا مو شي نتهاون فيه! 😟\n"
            f"بكلمك {CLINIC['doctor']} حالاً!\n\n"
            f"📞 اتصل الحين: {CLINIC['phone']}\n\n"
            f"الألم وين بالضبط؟ وكم يوم معاك؟"
            if lang == "ar" else
            f"This sounds urgent! 😟\n"
            f"Connecting you with {CLINIC['doctor']} now!\n\n"
            f"📞 Call immediately: {CLINIC['phone']}\n\n"
            f"Where exactly is the pain? How long?"
        )
        return "ok", 200

    # Complaint detection
    if is_complaint(text):
        alert_manager(sender, text, "Complaint")
        log_lead(sender, text, "Complaint")

    # ── BOOK_NAME step: waiting for name ─────────────────────
    if s.get("step") == "BOOK_NAME":
        name = text.strip()
        s["name"] = name
        s["booking"]["name"]  = name
        s["booking"]["phone"] = sender
        log_appointment(s["booking"])
        log_lead(sender, f"Booked: {s['booking']}", "Appointment")
        s["step"] = "idle"

        # Determine tomorrow's date for reminder
        tomorrow = (now_kuwait() + timedelta(days=1)).strftime("%Y-%m-%d")
        s["booking"]["date_iso"] = tomorrow  # used by reminder job

        send_text(sender,
            f"✅ *تم الحجز بنجاح!*\n\n"
            f"👤 الاسم:    {name}\n"
            f"🦷 الخدمة:  {s['booking'].get('service','')}\n"
            f"📅 اليوم:   {s['booking'].get('date','')}\n"
            f"⏰ الوقت:   {s['booking'].get('time','')}\n\n"
            f"📞 أحد من فريقنا يكلمك خلال ساعتين للتأكيد 🙏\n"
            f"وراح تجيك تذكير قبل موعدك! ⏰"
            if lang == "ar" else
            f"✅ *Appointment Booked!*\n\n"
            f"👤 Name:    {name}\n"
            f"🦷 Service: {s['booking'].get('service','')}\n"
            f"📅 Day:     {s['booking'].get('date','')}\n"
            f"⏰ Time:    {s['booking'].get('time','')}\n\n"
            f"📞 Our team will call within 2 hours to confirm 🙏\n"
            f"You'll also receive a reminder before your appointment! ⏰"
        )
        send_buttons(sender,
            "شنو تبي تسوي الحين؟" if lang == "ar" else "What would you like to do next?",
            [{"id": "M_BOOK", "title": "📅 حجز ثاني"   if lang == "ar" else "📅 Book Another"},
             {"id": "M_BACK", "title": "🏠 القائمة"     if lang == "ar" else "🏠 Main Menu"}]
        )
        return "ok", 200

    # ── AI_CHAT step ──────────────────────────────────────────
    if s.get("step") == "AI_CHAT":
        reply = ai_reply(sender, text, lang)
        send_text(sender, reply)
        send_buttons(sender,
            "تبي ترجع للقائمة؟" if lang == "ar" else "Need anything else?",
            [{"id": "M_BACK", "title": "🏠 القائمة"  if lang == "ar" else "🏠 Main Menu"},
             {"id": "M_AI",   "title": "🤖 سؤال ثاني" if lang == "ar" else "🤖 Ask More"}]
        )
        return "ok", 200

    # ── Menu trigger or idle ──────────────────────────────────
    if wants_menu(text) or s.get("step") == "idle":
        if not is_open():
            log_lead(sender, text, "After Hours")
            s["step"] = "BOOK_NAME"
            send_text(sender,
                f"هلا! 👋\nالعيادة مسكرة الحين 🌙\n\n"
                f"⏰ أوقات الدوام:\n"
                f"السبت–الأربعاء: 9ص–9م\n"
                f"الخميس: 9ص–6م | الجمعة: مغلق\n\n"
                f"خلّ أسجل اسمك — نتصل فيك أول شي الصبح! 😊\n"
                f"شنو اسمك الكريم؟"
                if lang == "ar" else
                f"Hello! 👋\nThe clinic is currently closed 🌙\n\n"
                f"⏰ Hours:\nSat–Wed 9AM–9PM\n"
                f"Thu 9AM–6PM | Fri Closed\n\n"
                f"Leave your name and we'll call you first thing! 😊\n"
                f"What's your name?"
            )
            return "ok", 200
        main_menu(sender, lang, s.get("name",""))
        s["step"] = "menu"
        return "ok", 200

    # ── Fallback: AI reply ────────────────────────────────────
    reply = ai_reply(sender, text, lang)
    send_text(sender, reply)
    send_buttons(sender,
        "تبي ترجع للقائمة؟" if lang == "ar" else "Need anything else?",
        [{"id": "M_BACK", "title": "🏠 القائمة"  if lang == "ar" else "🏠 Main Menu"},
         {"id": "M_AI",   "title": "🤖 سؤال ثاني" if lang == "ar" else "🤖 Ask More"}]
    )
    return "ok", 200

# ============================================================
# HEALTH CHECK
# ============================================================
@app.route("/", methods=["GET"])
def home():
    return {
        "status"      : "✅ MI Assist Agent Running",
        "package"     : "Phase 1 — Basic (10 Features)",
        "bot"         : CLINIC["bot"],
        "clinic"      : CLINIC["name"],
        "kuwait_time" : fmt_time(),
        "clinic_open" : is_open(),
        "features"    : [
            "1. Interactive WhatsApp Menus",
            "2. Appointment Request Booking",
            "3. Services & Pricing Information",
            "4. Arabic + English Support",
            "5. AI-Powered Free-Text Replies",
            "6. Human Handover",
            "7. Emergency Alerts",
            "8. Clinic Information",
            "9. Appointment Reminders",
            "10. Google Sheets Lead Management"
        ]
    }

@app.route("/health", methods=["GET"])
def health():
    return {"status": "ok"}, 200

# ============================================================
# RUN
# ============================================================
if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    print("=" * 55)
    print("  MI ASSIST AGENT — PHASE 1 BASIC PACKAGE")
    print("=" * 55)
    print(f"  Bot     : {CLINIC['bot']}")
    print(f"  Clinic  : {CLINIC['name']}")
    print(f"  Model   : {GROQ_MODEL}")
    print(f"  Port    : {port}")
    print(f"  Time    : {fmt_time()}")
    print(f"  Open    : {is_open()}")
    print("=" * 55)
    app.run(debug=False, host="0.0.0.0", port=port)