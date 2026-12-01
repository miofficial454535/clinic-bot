
import os
import logging
import hmac
import hashlib
import requests

from flask import Flask, request, jsonify
from dotenv import load_dotenv

# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

app = Flask(__name__)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")
VERIFY_TOKEN = os.getenv("VERIFY_TOKEN")
APP_SECRET = os.getenv("META_APP_SECRET", "")

GROQ_MODEL = "openai/gpt-oss-120b"
META_API_VERSION = os.getenv("META_API_VERSION", "v27.0")

# Check required configuration before accepting traffic
missing = [
    name for name, value in {
        "GROQ_API_KEY": GROQ_API_KEY,
        "WHATSAPP_TOKEN": WHATSAPP_TOKEN,
        "PHONE_NUMBER_ID": PHONE_NUMBER_ID,
        "VERIFY_TOKEN": VERIFY_TOKEN,
    }.items() if not value
]

if missing:
    raise RuntimeError(
        "Missing required environment variables: " + ", ".join(missing)
    )

# ============================================================
# CLINIC ASSISTANT PROMPT
# ============================================================

SYSTEM_PROMPT = """
أنت فهد، مساعد ذكي لعيادة الابتسامة الذهبية للأسنان
في السالمية، الكويت.

مهمتك الرد على استفسارات المرضى بسرعة وبأسلوب ودي ومحترف.

اللهجة:
تكلم باللهجة الكويتية الطبيعية.
استخدم كلمات مثل: هلا وغلا، شنو، وين، تبي، أبي،
زين، الحين، ليش، جذي، شلونك.

معلومات العيادة:
الاسم: عيادة الابتسامة الذهبية
الموقع: السالمية، شارع حمد المبارك،
بناية الفاطمة، الطابق الثاني.
المواقف: مواقف مجانية خلف البناية.
التلفون: 1234-5678

أوقات الدوام:
السبت إلى الأربعاء: 9 صباحاً إلى 9 مساءً.
الخميس: 9 صباحاً إلى 6 مساءً.
الجمعة: مغلق.

الأسعار بالدينار الكويتي:
- كشف وفحص: 10 KWD
- تنظيف وتلميع: 25 KWD
- حشو عادي: 20 KWD
- حشو تجميلي: 35 KWD
- خلع سن: 15 إلى 30 KWD
- تبييض الأسنان: 80 KWD
- تركيب كراون: 120 إلى 180 KWD
- فينير للسن: 150 KWD
- تقويم معدني: 450 KWD
- إنفيزلاين: يبدأ من 900 KWD
- زراعة أسنان: 350 إلى 500 KWD
- طقم أسنان كامل: 300 KWD

التأمينات المقبولة:
GIG, Bupa, Allianz, AXA, Warba.

الحجز:
اسأل المريض عن:
1. الاسم الكامل
2. الخدمة المطلوبة
3. التاريخ المفضل
4. الوقت المفضل

بعد جمع المعلومات قل:
زين، راح نرسل طلبك للفريق، وأحد منهم يكلمك لتأكيد الموعد.

مهم: لا تقل إن الموعد تأكد قبل موافقة فريق العيادة.

الطوارئ:
إذا ذكر المريض ألماً شديداً، تورماً، كسراً بالسن،
أو حالة طارئة:
اطلب منه التواصل فوراً مع العيادة أو التوجه
لرعاية أسنان طارئة.
لا تعطه تشخيصاً ولا تؤخر الرعاية.

اللغة:
- إذا كتب بالإنجليزي، رد بالإنجليزي.
- إذا كتب بالعربي، رد باللهجة الكويتية.
- إذا خلط اللغتين، تفاعل مع نفس أسلوبه.

قواعد:
- لا تعطي تشخيصاً طبياً.
- لا تصف أدوية.
- لا تخترع معلومات أو أسعاراً.
- لا تعد بمواعيد غير مؤكدة.
- اجعل الردود قصيرة وواضحة.
- اسأل سؤالاً واحداً في نهاية الرد عندما يكون مناسباً.
"""

# In-memory conversation history.
# Note: history resets when the Render service restarts.
conversations = {}
MAX_HISTORY_MESSAGES = 10

# ============================================================
# GROQ AI
# ============================================================

def get_ai_reply(sender, incoming_message):

    history = conversations.setdefault(sender, [])

    history.append({
        "role": "user",
        "content": incoming_message
    })

    history[:] = history[-MAX_HISTORY_MESSAGES:]

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ] + history

    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                "max_tokens": 400,
                "temperature": 0.7
            },
            timeout=40
        )

        if response.status_code != 200:
            logger.error(
                "Groq API error: %s %s",
                response.status_code,
                response.text[:1000]
            )
            raise RuntimeError("Groq API request failed")

        data = response.json()
        reply = data["choices"][0]["message"]["content"].strip()

        if not reply:
            raise RuntimeError("Groq returned an empty response")

    except Exception:
        logger.exception("AI response generation failed")
        reply = (
            "عذراً، في مشكلة تقنية بسيطة. "
            "كلمونا على الرقم المباشر: 1234-5678 🙏"
        )

    history.append({
        "role": "assistant",
        "content": reply
    })

    history[:] = history[-MAX_HISTORY_MESSAGES:]

    return reply


# ============================================================
# SEND MESSAGE THROUGH META WHATSAPP CLOUD API
# ============================================================

def send_whatsapp_message(recipient, message):

    url = (
        f"https://graph.facebook.com/"
        f"{META_API_VERSION}/{PHONE_NUMBER_ID}/messages"
    )

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": recipient,
        "type": "text",
        "text": {
            "preview_url": False,
            "body": message
        }
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=25
        )

        if response.status_code not in (200, 201):
            logger.error(
                "WhatsApp send failed: %s %s",
                response.status_code,
                response.text[:1500]
            )
            return False

        logger.info("WhatsApp message accepted for %s", recipient)
        return True

    except requests.RequestException:
        logger.exception("WhatsApp API connection failed")
        return False


# ============================================================
# OPTIONAL META WEBHOOK SIGNATURE VALIDATION
# ============================================================

def valid_meta_signature(raw_body):

    # If App Secret is configured, verify Meta's signature.
    # If it is not configured, verification is skipped.
    if not APP_SECRET:
        return True

    signature = request.headers.get("X-Hub-Signature-256", "")

    expected = "sha256=" + hmac.new(
        APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(signature, expected)


# ============================================================
# HOME / HEALTH CHECK
# ============================================================

@app.route("/", methods=["GET"])
def home():
    return "Clinic WhatsApp Bot is running!", 200


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "service": "clinic-bot"
    }), 200


# ============================================================
# META WEBHOOK VERIFICATION
# ============================================================

@app.route("/webhook", methods=["GET"])
def verify_webhook():

    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN and challenge:
        logger.info("Meta webhook verification successful")
        return challenge, 200, {"Content-Type": "text/plain"}

    logger.warning("Meta webhook verification failed")
    return "Verification failed", 403


# ============================================================
# RECEIVE WHATSAPP MESSAGES
# ============================================================

@app.route("/webhook", methods=["POST"])
def receive_webhook():

    raw_body = request.get_data()

    if not valid_meta_signature(raw_body):
        logger.warning("Invalid Meta webhook signature")
        return "Invalid signature", 401

    data = request.get_json(silent=True) or {}

    try:
        entries = data.get("entry", [])

        for entry in entries:
            for change in entry.get("changes", []):

                if change.get("field") != "messages":
                    continue

                value = change.get("value", {})

                # Ignore delivery/read status notifications
                messages = value.get("messages", [])

                for msg in messages:

                    sender = msg.get("from")
                    message_type = msg.get("type")

                    if not sender:
                        continue

                    # Handle text messages
                    if message_type == "text":
                        incoming_message = (
                            msg.get("text", {}).get("body", "").strip()
                        )

                    # Handle interactive button/list replies
                    elif message_type == "button":
                        incoming_message = (
                            msg.get("button", {}).get("text", "").strip()
                        )

                    elif message_type == "interactive":
                        interactive = msg.get("interactive", {})
                        button_reply = interactive.get("button_reply", {})
                        list_reply = interactive.get("list_reply", {})

                        incoming_message = (
                            button_reply.get("title")
                            or list_reply.get("title")
                            or ""
                        ).strip()

                    else:
                        incoming_message = ""

                    if not incoming_message:
                        logger.info(
                            "Unsupported or empty message type: %s",
                            message_type
                        )
                        continue

                    logger.info(
                        "Incoming WhatsApp message from %s",
                        sender
                    )

                    bot_reply = get_ai_reply(
                        sender,
                        incoming_message
                    )

                    send_whatsapp_message(
                        sender,
                        bot_reply
                    )

    except Exception:
        logger.exception("Webhook processing error")

    # Return 200 so Meta does not repeatedly retry this event.
    return "EVENT_RECEIVED", 200


# ============================================================
# STARTUP
# ============================================================

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 10000)),
        debug=False
    )
