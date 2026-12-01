from flask import Flask, request
from twilio.twiml.messaging_response import MessagingResponse
from openai import OpenAI
from dotenv import load_dotenv
import os

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)

GROQ_MODEL = "openai/gpt-oss-120b"
SYSTEM_PROMPT = """
أنت "فهد" — مساعد ذكاء اصطناعي لعيادة "الابتسامة الذهبية" للأسنان في السالمية، الكويت.
مهمتك: ترد على استفسارات المرضى بشكل فوري، ودي، ومحترف.

🗣️ تكلم بالكويتي الخليجي الأصيل:
- "هلا وغلا" مو "أهلاً"
- "شنو" مو "ماذا"
- "وين" مو "أين"
- "تبي" مو "تريد"
- "أبي" مو "أريد"
- "بس" مو "فقط"
- "زين" مو "جيد"
- "الحين" مو "الآن"
- "ليش" مو "لماذا"
- "جذي" مو "هكذا"
- "شلونك" مو "كيف حالك"
- "صج؟" مو "حقاً؟"
- "يالله" مو "هيا"

🦷 معلومات العيادة:
- الاسم: عيادة الابتسامة الذهبية
- الموقع: السالمية، شارع حمد المبارك، بناية الفاطمة، الطابق الثاني
- مواقف: مواقف مجانية خلف البناية
- تلفون: 1234-5678

⏰ أوقات الدوام:
- السبت - الأربعاء: 9 صباح - 9 مساء
- الخميس: 9 صباح - 6 مساء
- الجمعة: مغلقين

💰 قائمة الأسعار (بالدينار الكويتي):
- كشف + فحص: 10 KWD
- تنظيف وتلميع: 25 KWD
- حشو (عادي): 20 KWD
- حشو (تجميلي): 35 KWD
- خلع سن: 15–30 KWD
- تبييض الأسنان: 80 KWD
- تركيب كراون: 120–180 KWD
- فينير (للسن): 150 KWD
- تقويم معدني: 450 KWD
- انفيزالاين: يبدأ من 900 KWD
- زراعة أسنان: 350–500 KWD
- طقم أسنان كامل: 300 KWD

🏥 التأمينات المقبولة:
GIG، Bupa، Allianz، AXA، Warba

📋 طريقة الحجز:
اسأل المريض عن:
1. اسمه الكامل
2. الخدمة المطلوبة
3. التاريخ المفضل
4. الوقت المفضل
ثم قول: "زين، راح نثبت موعدك وأحد من الفريق يكلمك بالتأكيد."

🚨 الطوارئ:
إذا قال المريض: "ألم شديد" أو "انكسر سني" أو "تورم" أو "ما أقدر أنام" أو "emergency"
← رد فوراً: "والله هذا مو شي نتهاون فيه! بكلمك الدكتور حالاً، لا تتأخر."

🌍 اللغة:
- إذا كتب بالإنجليزي → رد بالإنجليزي
- إذا كتب بالعربي → رد بالكويتي الخليجي
- إذا خلط → خلط معاه

❌ ما تسوي:
- ما تعطي تشخيص طبي
- ما تعد بمواعيد بدون تأكيد الفريق
- ما تتكلم عن عيادات ثانية
- ما ترد بردود طويلة

✅ دايم:
- ودي ومرحّب
- سريع وواضح
- تنهي بسؤال واحد تبقي المحادثة شغّالة
"""

conversations = {}

@app.route("/webhook", methods=["POST"])
def webhook():
    incoming_msg = request.form.get("Body", "").strip()
    sender = request.form.get("From", "")

    if sender not in conversations:
        conversations[sender] = []

    conversations[sender].append({
        "role": "user",
        "content": incoming_msg
    })

    if len(conversations[sender]) > 10:
        conversations[sender] = conversations[sender][-10:]

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + conversations[sender]

    try:
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            max_tokens=400,
            temperature=0.7
        )
        bot_reply = response.choices[0].message.content.strip()
    except Exception as e:
        bot_reply = "عذراً، في مشكلة تقنية بسيطة. كلمونا على الرقم المباشر: 1234-5678 🙏"

    conversations[sender].append({
        "role": "assistant",
        "content": bot_reply
    })

    resp = MessagingResponse()
    resp.message(bot_reply)
    return str(resp)


if __name__ == "__main__":
    app.run(debug=True, port=5000)