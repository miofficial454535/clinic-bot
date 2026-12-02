import os
import json
import re
import logging
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

import requests
import gspread
from flask import Flask, request, jsonify
from openai import OpenAI
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("demo-clinic")

app = Flask(__name__)

# ---------- Required configuration ----------
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "").strip()
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID", "").strip()
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN", "").strip()

missing = [k for k, v in {
    "GROQ_API_KEY": GROQ_API_KEY,
    "WHATSAPP_TOKEN": WHATSAPP_TOKEN,
    "PHONE_NUMBER_ID": PHONE_NUMBER_ID,
    "VERIFY_TOKEN": VERIFY_TOKEN,
}.items() if not v]
if missing:
    raise RuntimeError("Missing required environment variables: " + ", ".join(missing))

META_API_VERSION = os.getenv("META_API_VERSION", "v21.0")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
CLINIC_NAME = "Demo Clinic"
CLINIC_LOCATION = os.getenv("CLINIC_LOCATION", "Salmiya, Kuwait")
CLINIC_PHONE = os.getenv("CLINIC_PHONE", "0000-0000")
DOCTOR_NAME = os.getenv("DOCTOR_NAME", "the doctor")
DOCTOR_WHATSAPP = os.getenv("DOCTOR_WHATSAPP", "").strip()
MANAGER_WHATSAPP = os.getenv("MANAGER_WHATSAPP", "").strip()

GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "").strip()
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
LEADS_WORKSHEET = os.getenv("LEADS_WORKSHEET", "Leads")
APPOINTMENTS_WORKSHEET = os.getenv("APPOINTMENTS_WORKSHEET", "Appointments")

REMINDER_JOB_TOKEN = os.getenv("REMINDER_JOB_TOKEN", "").strip()
REMINDER_TEMPLATE_NAME = os.getenv("REMINDER_TEMPLATE_NAME", "").strip()
REMINDER_TEMPLATE_LANGUAGE = os.getenv("REMINDER_TEMPLATE_LANGUAGE", "en").strip()

client = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")

# Demo values copied from the earlier sample clinic. Verify/update before client use.
PRICE_LIST = {
    "consultation": "10 KWD",
    "cleaning": "25 KWD",
    "panoramic x-ray": "15 KWD",
    "normal x-ray": "5 KWD",
    "amalgam filling": "20 KWD",
    "composite filling": "35 KWD",
    "simple root canal": "60 KWD",
    "complex root canal": "100 KWD",
    "simple extraction": "15–20 KWD",
    "surgical extraction": "25–30 KWD",
    "wisdom tooth extraction": "40–80 KWD",
    "teeth whitening": "80 KWD",
    "veneer (one tooth)": "150 KWD",
    "Hollywood smile": "1200 KWD",
    "metal braces": "450 KWD",
    "Invisalign": "starts from 900 KWD",
    "zirconia crown": "120–180 KWD",
    "metal crown": "80 KWD",
    "dental implant": "350–500 KWD",
}

ACCEPTED_INSURANCE = [
    "GIG Insurance (MedNet)", "Bupa Arabia", "Allianz Care", "AXA Gulf",
    "Warba Insurance", "Al Ahleia", "Kuwait Insurance Company (KIC)"
]
NOT_ACCEPTED_INSURANCE = ["government health insurance", "CNET"]

# Kuwait time. Sat-Wed 09:00-21:00; Thu 09:00-18:00; Fri closed.
KUWAIT_TZ = ZoneInfo("Asia/Kuwait")
OPENING_HOURS = {
    5: (time(9, 0), time(21, 0)),  # Saturday
    6: (time(9, 0), time(21, 0)),  # Sunday
    0: (time(9, 0), time(21, 0)),  # Monday
    1: (time(9, 0), time(21, 0)),  # Tuesday
    2: (time(9, 0), time(21, 0)),  # Wednesday
    3: (time(9, 0), time(18, 0)),  # Thursday
}

# In-memory conversation state is reset if Render restarts. Google Sheets remains persistent.
conversation_history = {}
booking_state = {}
processed_message_ids = set()

SYSTEM_PROMPT = f"""
You are Fahd, the friendly WhatsApp assistant for {CLINIC_NAME} in {CLINIC_LOCATION}.
Speak naturally in Kuwaiti/Gulf Arabic when the customer writes Arabic; use English when
the customer writes English. Avoid stiff Modern Standard Arabic. Match the customer's language.
Be warm, concise, helpful, and professional. Do not diagnose or prescribe medicines.
For severe pain, swelling, uncontrolled bleeding, trauma, or breathing difficulty, advise
urgent clinical assessment and alert the clinic team. Never invent availability or confirm
an appointment: say it is a request until clinic staff confirm it.
Clinic phone: {CLINIC_PHONE}. Doctor: {DOCTOR_NAME}.
Demo price list (must be verified by clinic staff before public use):
{json.dumps(PRICE_LIST, ensure_ascii=False)}
Insurance list (coverage always needs insurer/provider verification):
Accepted examples: {", ".join(ACCEPTED_INSURANCE)}.
Not accepted examples: {", ".join(NOT_ACCEPTED_INSURANCE)}.
"""

def is_open_now():
    now = datetime.now(KUWAIT_TZ)
    hours = OPENING_HOURS.get(now.weekday())
    return bool(hours and hours[0] <= now.time() < hours[1])

def after_hours_text(language):
    if language == "ar":
        return "حالياً العيادة مسكّرة، بس نقدر نستقبل رسالتك ونرد عليك أول ما نفتح 😊\n\n"
    return "The clinic is currently closed, but we’ve received your message and will reply during opening hours. 😊\n\n"

def detect_language(text):
    return "ar" if re.search(r"[\u0600-\u06FF]", text or "") else "en"

def contains_any(text, terms):
    low = (text or "").lower()
    return any(term.lower() in low for term in terms)

EMERGENCY_TERMS = [
    "ألم شديد", "نزيف", "تورم شديد", "ما أقدر أتنفس", "صعوبة التنفس",
    "severe pain", "heavy bleeding", "severe swelling", "can't breathe",
    "difficulty breathing", "facial trauma"
]
COMPLAINT_TERMS = [
    "شكوى", "مو راضي", "تجربة سيئة", "زعلان", "complaint", "unhappy",
    "bad service", "not satisfied", "poor service", "refund"
]

def whatsapp_send(to, text=None, template=None):
    url = f"https://graph.facebook.com/{META_API_VERSION}/{PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}", "Content-Type": "application/json"}
    payload = {"messaging_product": "whatsapp", "to": to}
    if template:
        payload["type"] = "template"
        payload["template"] = template
    else:
        payload["type"] = "text"
        payload["text"] = {"preview_url": False, "body": (text or "")[:4000]}
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=25)
        if not response.ok:
            log.error("WhatsApp send failed: %s %s", response.status_code, response.text[:1000])
        return response.ok
    except requests.RequestException:
        log.exception("WhatsApp request failed")
        return False

def send_alert(number, heading, customer, message):
    if not number:
        log.warning("Alert number not configured; skipped alert: %s", heading)
        return
    body = f"{heading}\nCustomer: {customer}\nMessage: {message[:1200]}"
    whatsapp_send(number, body)

def get_sheets_client():
    if not GOOGLE_SHEET_ID or not GOOGLE_SERVICE_ACCOUNT_JSON:
        return None
    info = json.loads(GOOGLE_SERVICE_ACCOUNT_JSON)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    credentials = Credentials.from_service_account_info(info, scopes=scopes)
    return gspread.authorize(credentials)

def get_worksheet(tab_name, headers):
    gc = get_sheets_client()
    if not gc:
        return None
    spreadsheet = gc.open_by_key(GOOGLE_SHEET_ID)
    try:
        ws = spreadsheet.worksheet(tab_name)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=tab_name, rows=1000, cols=max(len(headers), 10))
    if not ws.row_values(1):
        ws.append_row(headers)
    return ws

def save_lead(customer, message, reply):
    try:
        ws = get_worksheet(LEADS_WORKSHEET, ["Timestamp (Kuwait)", "WhatsApp", "Message", "Bot Reply"])
        if ws:
            ws.append_row([datetime.now(KUWAIT_TZ).isoformat(), customer, message, reply])
    except Exception:
        log.exception("Could not save lead to Google Sheets")

def save_appointment(customer, name, service, appt_date, appt_time):
    try:
        ws = get_worksheet(APPOINTMENTS_WORKSHEET, [
            "Created At", "WhatsApp", "Patient Name", "Service", "Appointment Date",
            "Appointment Time", "Status", "Reminder Sent"
        ])
        if ws:
            ws.append_row([
                datetime.now(KUWAIT_TZ).isoformat(), customer, name, service,
                appt_date, appt_time, "REQUESTED", "NO"
            ])
            return True
        return False
    except Exception:
        log.exception("Could not save appointment")
        return False

def price_reply(text, language):
    keys = {
        "consult": "consultation", "استشارة": "consultation",
        "clean": "cleaning", "تنظيف": "cleaning",
        "whiten": "teeth whitening", "تبييض": "teeth whitening",
        "implant": "dental implant", "زراعة": "dental implant",
        "braces": "metal braces", "تقويم": "metal braces",
        "root canal": "simple root canal", "عصب": "simple root canal",
        "crown": "zirconia crown", "تاج": "zirconia crown",
        "veneer": "veneer (one tooth)", "فينير": "veneer (one tooth)",
        "x-ray": "panoramic x-ray", "أشعة": "panoramic x-ray",
    }
    low = text.lower()
    matched = next((value for key, value in keys.items() if key in low), None)
    if not matched:
        return None
    price = PRICE_LIST.get(matched)
    if not price:
        return None
    if language == "ar":
        return f"سعر {matched} في الديمو {price}. السعر النهائي يعتمد على فحص الطبيب والتفاصيل. تحب نحجز لك موعد؟"
    return f"The demo price for {matched} is {price}. Final cost depends on the dentist's assessment. Would you like to request an appointment?"

def insurance_reply(text, language):
    low = text.lower()
    known = next((x for x in ACCEPTED_INSURANCE + NOT_ACCEPTED_INSURANCE if x.lower() in low), None)
    if not known:
        return None
    if known in ACCEPTED_INSURANCE:
        if language == "ar":
            return f"مبدئياً {known} موجود ضمن قائمة التأمينات المذكورة عندنا، لكن التغطية والموافقة لازم نتأكد منها مع شركة التأمين قبل الموعد."
        return f"{known} is on our example accepted-insurance list, but coverage and approval must be verified with the insurer before your visit."
    if language == "ar":
        return f"حسب قائمة الديمو الحالية، {known} غير مدرج. الأفضل نتأكد من الاستقبال قبل الحجز."
    return f"According to the current demo list, {known} is not listed. Please confirm with reception before booking."

def booking_prompt(language, step):
    prompts_en = {
        0: "Sure 😊 Let's request an appointment. What is your full name?",
        1: "What treatment or service do you need?",
        2: "What date? Please use YYYY-MM-DD.",
        3: "What time would you prefer? Example: 10:30 AM.",
    }
    prompts_ar = {
        0: "أكيد 😊 خلّنا نطلب لك موعد. شنو اسمك الكامل؟",
        1: "شنو الخدمة أو العلاج اللي تحتاجه؟",
        2: "أي تاريخ تفضّل؟ اكتبه YYYY-MM-DD.",
        3: "أي وقت يناسبك؟ مثال: 10:30 AM.",
    }
    return (prompts_ar if language == "ar" else prompts_en)[step]

def handle_booking(customer, message, language):
    state = booking_state.setdefault(customer, {"step": 0, "answers": {}})
    step = state["step"]
    state["answers"][step] = message.strip()
    if step < 3:
        state["step"] += 1
        return booking_prompt(language, state["step"])
    answers = state["answers"]
    try:
        appt_date = datetime.strptime(answers[2], "%Y-%m-%d").date()
        if appt_date < datetime.now(KUWAIT_TZ).date():
            state["step"] = 2
            state["answers"].pop(2, None)
            return "Please enter a future date in YYYY-MM-DD format." if language == "en" else "اكتب تاريخ قادم بصيغة YYYY-MM-DD لو سمحت."
        datetime.strptime(answers[3].upper().replace(" ", ""), "%I:%M%p")
    except ValueError:
        state["step"] = 2
        state["answers"].pop(2, None)
        return "Date/time format wasn't clear. Please enter the date as YYYY-MM-DD." if language == "en" else "التاريخ أو الوقت مو واضح. اكتب التاريخ بصيغة YYYY-MM-DD."
    saved = save_appointment(customer, answers[0], answers[1], answers[2], answers[3])
    booking_state.pop(customer, None)
    if saved:
        return ("Your appointment request has been saved. The clinic team will confirm the slot shortly. 😊"
                if language == "en" else "تم حفظ طلب الموعد، وفريق العيادة راح يأكد لك الوقت قريباً 😊")
    return ("I couldn't save the request right now. Please contact reception directly."
            if language == "en" else "ما قدرت أحفظ الطلب حالياً. تواصل مع الاستقبال لو سمحت.")

def ai_reply(customer, message):
    history = conversation_history.setdefault(customer, [])
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history[-8:])
    messages.append({"role": "user", "content": message})
    result = client.chat.completions.create(
        model=GROQ_MODEL, messages=messages, temperature=0.4, max_tokens=500
    )
    answer = result.choices[0].message.content or "Sorry, please contact our clinic reception."
    history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": answer}])
    conversation_history[customer] = history[-16:]
    return answer

def process_message(customer, message):
    language = detect_language(message)
    if contains_any(message, EMERGENCY_TERMS):
        send_alert(DOCTOR_WHATSAPP, "🚨 EMERGENCY ALERT - DEMO CLINIC", customer, message)
        reply = ("If this is severe pain, heavy bleeding, major swelling, or breathing difficulty, please seek urgent medical care now. I have alerted the clinic team."
                 if language == "en" else "إذا الألم شديد أو فيه نزيف قوي أو تورّم كبير أو صعوبة بالتنفس، راجع الطوارئ فوراً. بلغّت فريق العيادة.")
    elif contains_any(message, COMPLAINT_TERMS):
        send_alert(MANAGER_WHATSAPP, "⚠️ CUSTOMER COMPLAINT - DEMO CLINIC", customer, message)
        reply = ("I'm sorry about your experience. I've notified the clinic manager so the team can follow up with you."
                 if language == "en" else "نعتذر عن اللي صار معاك. بلغّت مدير العيادة وفريقنا راح يتابع معاك.")
    elif customer in booking_state:
        reply = handle_booking(customer, message, language)
    elif contains_any(message, ["book", "appointment", "موعد", "احجز", "حجز"]):
        booking_state[customer] = {"step": 0, "answers": {}}
        reply = booking_prompt(language, 0)
    else:
        reply = price_reply(message, language) or insurance_reply(message, language)
        if not reply:
            reply = ai_reply(customer, message)
    if not is_open_now() and not contains_any(message, EMERGENCY_TERMS):
        reply = after_hours_text(language) + reply
    save_lead(customer, message, reply)
    return reply

def extract_incoming_messages(payload):
    messages = []
    try:
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for msg in value.get("messages", []):
                    msg_type = msg.get("type")
                    if msg_type == "text":
                        messages.append((msg.get("id", ""), msg.get("from", ""), msg.get("text", {}).get("body", "")))
                    elif msg_type == "button":
                        messages.append((msg.get("id", ""), msg.get("from", ""), msg.get("button", {}).get("text", "")))
                    elif msg_type == "interactive":
                        interactive = msg.get("interactive", {})
                        reply = interactive.get("button_reply", {}).get("title") or interactive.get("list_reply", {}).get("title", "")
                        messages.append((msg.get("id", ""), msg.get("from", ""), reply))
    except Exception:
        log.exception("Failed to parse webhook payload")
    return messages

@app.get("/")
def home():
    return jsonify({"service": CLINIC_NAME, "status": "running"})

@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": CLINIC_NAME})

@app.get("/webhook")
def verify_webhook():
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")
    if mode == "subscribe" and token == VERIFY_TOKEN:
        return challenge or "", 200
    return "Verification failed", 403

@app.post("/webhook")
def webhook():
    payload = request.get_json(silent=True) or {}
    for message_id, customer, message in extract_incoming_messages(payload):
        if not customer or not message:
            continue
        if message_id and message_id in processed_message_ids:
            continue
        if message_id:
            processed_message_ids.add(message_id)
            if len(processed_message_ids) > 5000:
                processed_message_ids.clear()
        log.info("Incoming WhatsApp message from %s", customer)
        try:
            reply = process_message(customer, message)
            whatsapp_send(customer, reply)
        except Exception:
            log.exception("Message processing failed")
            whatsapp_send(customer, "Sorry, something went wrong. Please contact clinic reception.")
    return "EVENT_RECEIVED", 200

@app.post("/run-reminders")
def run_reminders():
    if not REMINDER_JOB_TOKEN or request.headers.get("X-Job-Token") != REMINDER_JOB_TOKEN:
        return jsonify({"error": "unauthorized"}), 401
    try:
        ws = get_worksheet(APPOINTMENTS_WORKSHEET, [
            "Created At", "WhatsApp", "Patient Name", "Service", "Appointment Date",
            "Appointment Time", "Status", "Reminder Sent"
        ])
        if not ws:
            return jsonify({"error": "Google Sheets is not configured"}), 400
        rows = ws.get_all_records()
        now = datetime.now(KUWAIT_TZ)
        sent = 0
        for row_num, row in enumerate(rows, start=2):
            if str(row.get("Status", "")).upper() != "CONFIRMED":
                continue
            if str(row.get("Reminder Sent", "")).upper() == "YES":
                continue
            try:
                appt_date = datetime.strptime(str(row["Appointment Date"]), "%Y-%m-%d").date()
                appt_time = datetime.strptime(str(row["Appointment Time"]).upper().replace(" ", ""), "%I:%M%p").time()
                appt_dt = datetime.combine(appt_date, appt_time, tzinfo=KUWAIT_TZ)
            except Exception:
                log.warning("Skipping invalid appointment row %s", row_num)
                continue
            if now < appt_dt <= now + timedelta(hours=24):
                name = str(row.get("Patient Name", ""))
                phone = str(row.get("WhatsApp", ""))
                if REMINDER_TEMPLATE_NAME:
                    template = {
                        "name": REMINDER_TEMPLATE_NAME,
                        "language": {"code": REMINDER_TEMPLATE_LANGUAGE},
                        "components": [{
                            "type": "body",
                            "parameters": [
                                {"type": "text", "text": name},
                                {"type": "text", "text": str(row["Appointment Date"])},
                                {"type": "text", "text": str(row["Appointment Time"])}
                            ]
                        }]
                    }
                    ok = whatsapp_send(phone, template=template)
                else:
                    ok = whatsapp_send(phone, f"Reminder: your appointment at {CLINIC_NAME} is within 24 hours: {row['Appointment Date']} at {row['Appointment Time']}.")
                if ok:
                    ws.update_cell(row_num, 8, "YES")
                    sent += 1
        return jsonify({"sent": sent, "checked": len(rows)})
    except Exception:
        log.exception("Reminder run failed")
        return jsonify({"error": "reminder run failed; check Render logs"}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
