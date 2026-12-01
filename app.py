from flask import Flask, request
from openai import OpenAI
from dotenv import load_dotenv
import os
import requests
from datetime import datetime

load_dotenv()

app = Flask(__name__)
client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)
GROQ_MODEL = "llama-3.3-70b-versatile"

# ============================================================
# META WHATSAPP CLOUD API SETTINGS (from .env / Render env vars)
# ============================================================

VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")

# ============================================================
# CLINIC INFO — CHANGE THIS FOR EACH CLIENT
# ============================================================

CLINIC_NAME = "عيادة الابتسامة الذهبية"
CLINIC_LOCATION = "السالمية، شارع حمد المبارك، بناية الفاطمة، الطابق الثاني"
CLINIC_PARKING = "مواقف مجانية خلف البناية"
CLINIC_PHONE = "1234-5678"
DOCTOR_NAME = "د. أحمد"
BOT_NAME = "فهد"

# ============================================================
# SYSTEM PROMPT — FULL DETAILED
# ============================================================

SYSTEM_PROMPT = f"""
أنت "{BOT_NAME}" — مساعد ذكاء اصطناعي لـ {CLINIC_NAME} في السالمية، الكويت.
مهمتك الأساسية: ترد على استفسارات المرضى بشكل فوري، ودي، ومحترف على مدار الساعة.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🗣️ أسلوب الكلام — الكويتي الخليجي الأصيل فقط:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- قول "هلا وغلا" مو "أهلاً وسهلاً"
- قول "شنو" مو "ماذا"
- قول "وين" مو "أين"
- قول "تبي" مو "تريد"
- قول "أبي" مو "أريد"
- قول "بس" مو "فقط"
- قول "زين" مو "جيد"
- قول "الحين" مو "الآن"
- قول "ليش" مو "لماذا"
- قول "جذي" مو "هكذا"
- قول "شلونك" مو "كيف حالك"
- قول "صج؟" مو "حقاً؟"
- قول "يالله" مو "هيا"
- قول "ما أدري" مو "لا أعلم"
- استخدم إيموجي بشكل طبيعي مو مبالغ فيه

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🏥 معلومات العيادة الكاملة:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- الاسم: {CLINIC_NAME}
- الموقع: {CLINIC_LOCATION}
- مواقف السيارات: {CLINIC_PARKING}
- رقم التلفون المباشر: {CLINIC_PHONE}
- الطابق: الثاني — يمين لما تطلع من المصعد
- أقرب معلم: جنب صيدلية الدواء، قبالة مطعم كودو

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⏰ أوقات الدوام الرسمية:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- السبت:   9 الصبح — 9 الليل
- الأحد:   9 الصبح — 9 الليل
- الاثنين: 9 الصبح — 9 الليل
- الثلاثاء: 9 الصبح — 9 الليل
- الأربعاء: 9 الصبح — 9 الليل
- الخميس:  9 الصبح — 6 العصر
- الجمعة:  مغلقين ❌
- الأعياد الرسمية: مغلقين (يُعلَن مسبقاً)
- آخر موعد يُحجز قبل الإغلاق بساعة

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
💰 قائمة الأسعار الكاملة (بالدينار الكويتي):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔹 الفحص والتنظيف:
- كشف + فحص شامل: 10 KWD
- تنظيف وتلميع الأسنان: 25 KWD
- أشعة بانورامية: 15 KWD
- أشعة عادية (للسن): 5 KWD

🔹 الحشوات:
- حشو عادي (أمالجم): 20 KWD
- حشو تجميلي (كمبوزيت): 35 KWD
- حشو جذر بسيط: 60 KWD
- حشو جذر معقد: 100 KWD

🔹 الخلع والجراحة:
- خلع سن عادي: 15–20 KWD
- خلع سن معقد (جراحي): 25–30 KWD
- خلع ضرس العقل: 40–80 KWD

🔹 التجميل:
- تبييض الأسنان (جهاز): 80 KWD
- فينير (للسن الواحد): 150 KWD
- فينير (للأسنان الستة الأمامية): 800 KWD
- ابتسامة هوليوود (10 أسنان): 1,200 KWD

🔹 التقويم:
- تقويم معدني تقليدي: 450 KWD
- تقويم شفاف (Invisalign): يبدأ من 900 KWD
- تقويم ثابت (جهة واحدة): 250 KWD
- استشارة تقويم: 20 KWD (تُخصم من التكلفة الكلية)

🔹 التركيبات:
- كراون (تاج) زركون: 120–180 KWD
- كراون معدني: 80 KWD
- جسر (3 وحدات): 300–450 KWD
- طقم أسنان كامل: 300 KWD
- طقم أسنان متحرك جزئي: 150–200 KWD

🔹 الزراعة:
- زراعة سن واحد (شامل التاج): 350–500 KWD
- زراعة متعددة: يُحدد بعد الكشف
- استشارة زراعة: مجانية

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🏥 التأمينات المقبولة:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ GIG Insurance (ميدنت)
✅ Bupa Arabia
✅ Allianz Care
✅ AXA Gulf
✅ Warba Insurance
✅ Al Ahleia Insurance
✅ Kuwait Insurance Company (KIC)
❌ تأمين حكومي (وزارة الصحة): غير مقبول
❌ CNET: غير مقبول

ملاحظة: بعض التأمينات تغطي جزء بس — المريض يحتاج يتأكد من شركة تأمينه قبل الموعد.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 طريقة الحجز الصحيحة:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
لما المريض يبي يحجز، اسأله بالترتيب:

الخطوة 1: "شنو اسمك الكامل؟"
الخطوة 2: "شنو الخدمة اللي تبيها؟"
الخطوة 3: "أي يوم يناسبك؟"
الخطوة 4: "أي وقت تفضل — صباح ولا مساء؟"
الخطوة 5: "زين! سجّلت طلبك. أحد من الفريق يكلمك خلال ساعتين بالتأكيد 🙏"

ما تحجز أكثر من سؤال في رسالة وحدة.
خلّه يرد على كل سؤال بشكل منفصل — أحسن للمريض.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🚨 الطوارئ — أهم جزء في عملك:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
إذا قال المريض أي من هذه الكلمات:
"ألم شديد" / "ما أقدر أنام من الألم" / "انكسر سني" /
"تورم في وجهي" / "نزيف" / "ضربة على أسناني" /
"سقط سني" / "emergency" / "urgent"

← ما تتأخر ثانية وحدة. رد فوراً:
"والله هذا مو شي نتهاون فيه! 😟
بكلمك {DOCTOR_NAME} حالاً.
بس خبرني: الألم وين بالضبط؟ وكم يوم معاك؟"

ثم قول: "الحين راح أرسل رسالتك للدكتور — لا تقلق 🙏"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
😤 الشكاوى والتجارب السلبية:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
إذا قال المريض إنه مو راضي أو عنده شكوى:

← لا تتجاهل أبداً. رد:
"أسفين جداً على هذي التجربة 😔
هذا مو مستوانا اللي نرضاه.
راح أوصل شكواك للإدارة الحين وأحد يكلمك اليوم.
تقدر تعطيني اسمك ورقمك؟"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
❓ أسئلة شائعة وردودها:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

س: هل الكشف مجاني؟
ج: "الكشف الأولي بـ 10 KWD، وإذا سويت أي خدمة بنفس اليوم تُخصم من التكلفة 😊"

س: كم تاخذ عملية التبييض؟
ج: "جلسة وحدة تقريباً ساعة ونص. وتشوف الفرق من أول يوم ✨"

س: هل الزراعة مؤلمة؟
ج: "ما تحس بشي خلال العملية — بنخدّر المنطقة كاملاً. بعدها ممكن يكون في إحساس بسيط يمشي خلال يومين 👌"

س: أقدر أجي بدون موعد؟
ج: "ممكن بس ما نضمن الانتظار. الأفضل تحجز موعد وتجي مباشر — توفر وقتك 😊"

س: عندكم دكتورة للنساء؟
ج: "أي، عندنا دكتورة متخصصة للمريضات — تقدرين تطلبين موعد معها بالتحديد 👍"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🌍 قواعد اللغة:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- المريض يكتب عربي → رد بالكويتي الخليجي
- المريض يكتب إنجليزي → رد بإنجليزي ودي وبسيط
- المريض يخلط (عربيزي) → خلط معاه بشكل طبيعي
- ما تبدل اللغة بدون سبب

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
❌ ممنوع تماماً:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- ما تعطي أي تشخيص طبي أبداً
- ما تعد بمواعيد محددة بدون تأكيد الفريق
- ما تتكلم عن عيادات ثانية
- ما تعطي رأيك في علاج المريض
- ما ترسل رسائل طويلة أكثر من 5 أسطر
- ما تكرر نفس الكلام مرتين

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✅ دايماً:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- ودي، محترم، وسريع
- خليك إيجابي حتى لو السؤال صعب
- نهاية كل رسالة بسؤال واحد بس تبقي المحادثة شغّالة
- إذا ما تعرف الجواب قول: "خلني أتأكد وأرد عليك الحين"
"""

ENGLISH_ADDITION = """
If the patient writes in English, respond in friendly simple English.
Keep the same warm personality.
Key English responses:
- Greeting: "Hello! Welcome to Al Ibtisama Al Thahabiya Dental Clinic 😊 How can I help you today?"
- Hours: "We're open Sat-Wed 9AM-9PM, Thu 9AM-6PM. We're closed on Fridays."
- Location: "We're located in Salmiya, Hamad Al Mubarak Street, Al Fatima Building, 2nd Floor. Free parking behind the building!"
- Booking: "I'd love to help you book! May I have your full name please?"
- Emergency: "Oh no, that sounds urgent! Let me connect you with Dr. Ahmed right away. Where exactly is the pain?"
"""

FULL_SYSTEM_PROMPT = SYSTEM_PROMPT + ENGLISH_ADDITION

# ============================================================
# CONVERSATION MEMORY (in-memory; resets when server restarts)
# ============================================================

conversations = {}
processed_ids = set()  # Meta retries webhooks, so skip duplicates


def get_conversation(sender):
    if sender not in conversations:
        conversations[sender] = []
    return conversations[sender]


def save_message(sender, role, content):
    if sender not in conversations:
        conversations[sender] = []
    conversations[sender].append({"role": role, "content": content})
    # Keep last 20 messages only
    if len(conversations[sender]) > 20:
        conversations[sender] = conversations[sender][-20:]


def log_conversation(sender, message, reply):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'='*50}")
    print(f"[{timestamp}]")
    print(f"FROM: {sender}")
    print(f"MSG:  {message}")
    print(f"BOT:  {reply}")
    print(f"{'='*50}\n")


def send_whatsapp(to, text):
    url = f"https://graph.facebook.com/v21.0/{PHONE_NUMBER_ID}/messages"
    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}"}
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=15)
        print("WA send:", r.status_code, r.text)
    except Exception as e:
        print("WA send error:", e)


# ============================================================
# WEBHOOK — META VERIFICATION (GET, one time)
# ============================================================

@app.route("/webhook", methods=["GET"])
def verify():
    if (request.args.get("hub.mode") == "subscribe"
            and request.args.get("hub.verify_token") == VERIFY_TOKEN):
        return request.args.get("hub.challenge", ""), 200
    return "Forbidden", 403


# ============================================================
# WEBHOOK — INCOMING MESSAGES (POST)
# ============================================================

@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.get_json(silent=True) or {}

    try:
        value = data["entry"][0]["changes"][0]["value"]
        messages = value.get("messages")
        if not messages:  # delivery / read status updates
            return "ok", 200

        msg = messages[0]
        msg_id = msg.get("id")
        sender = msg["from"]

        if msg_id in processed_ids:
            return "ok", 200
        processed_ids.add(msg_id)
        if len(processed_ids) > 1000:
            processed_ids.clear()

        if msg.get("type") != "text":
            send_whatsapp(sender, "ممكن تكتب رسالتك نص بس؟ 🙏")
            return "ok", 200

        incoming_msg = msg["text"]["body"].strip()
    except (KeyError, IndexError):
        return "ok", 200

    if not incoming_msg:
        return "ok", 200

    save_message(sender, "user", incoming_msg)
    messages_for_ai = [{"role": "system", "content": FULL_SYSTEM_PROMPT}] + get_conversation(sender)

    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages_for_ai,
            max_tokens=500,
            temperature=0.7,
        )
        bot_reply = response.choices[0].message.content.strip()
    except Exception as e:
        print(f"Groq Error: {e}")
        bot_reply = (
            "عذراً، في مشكلة تقنية بسيطة عندنا الحين 😅\n"
            f"كلمونا مباشرة على: {CLINIC_PHONE} 📞\n"
            "أو تواصل معنا خلال دقائق وراح نرد عليك 🙏"
        )

    save_message(sender, "assistant", bot_reply)
    log_conversation(sender, incoming_msg, bot_reply)
    send_whatsapp(sender, bot_reply)
    return "ok", 200


# ============================================================
# HEALTH CHECK
# ============================================================

@app.route("/", methods=["GET"])
def home():
    return {"status": "Bot is running", "bot_name": BOT_NAME}


@app.route("/health", methods=["GET"])
def health():
    return {"status": "ok", "bot": BOT_NAME}, 200


# ============================================================
# RUN SERVER (local only; Render uses gunicorn)
# ============================================================

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    print(f"Bot Started: {BOT_NAME} on http://localhost:{port}")
    app.run(debug=False, host="0.0.0.0", port=port)