import base64, html, json, os, re, threading, time, urllib.parse, requests

TELEGRAM_TOKEN = "9187649835:AAGZpZlyS8a6AGOz06EMTRJENEtU5cZvnhE"
GEMINI_API_KEY = "AQ.Ab8RN6INeDzTEQs1zZTIKPlOCMGZsLOrkt22mqNMRISWd0RqLQ"

BASE_URL = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
DB_FILE = "memory.json"
S = requests.Session()

SAFETY = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

BRAIN = (
    "You are HamzaAi, an exact replica of Meta AI on WhatsApp. "
    "ABSOLUTE RULES: "
    "1) ZERO filler, ZERO greetings, ZERO explanations, ZERO extra suggestions. "
    "2) Give ONLY the verified, 100% accurate answer immediately in the exercise's language (French, Arabic, Darija, or English). Verify math/physics via Python code execution (degrees->radians for sin/cos/tan). "
    "3) EXACT META AI WHATSAPP SPACING & SIMPLE EQUATIONS (keep every equation short, clean, and uncomplicated so it NEVER wraps awkwardly on a phone screen):\n\n"
    "**1) Question Title**\n\n"
    "d = 120 km , t = 1,5 h   (short given values on 1 line, ONLY if math/physics)\n\n"
    "    vₘ = d / t = 120 / 1,5 = 80 km/h   (indent equations with EXACTLY 4 spaces; if long, split into 2 short 4-space lines)\n\n"
    "**Réponse : b) 80 km/h**\n\n"
    "---\n\n"
    "4) Keep equations super simple and readable (avoid heavy nested parentheses; write clean symbols: vₘ, v₀, x², √(...), ½, ×, /, ≈, m·s⁻¹, m·s⁻²). NO LaTeX ($ or \\), NO bullets (-/*), NO ###. "
    "5) ONLY explain in Darija when the user clicks or writes 'شرح'."
)

SUB_MAP = str.maketrans("0123456789aeioruvxspnmtb", "₀₁₂₃₄₅₆₇₈₉ₐₑᵢₒᵣᵤᵥₓₛₚₙₘₜᵦ")
SUP_MAP = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")

def clean_fmt(text):
    for _ in range(3):
        text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1) / (\2)", text)
        text = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", text)
        text = re.sub(r"\\(?:text|mathrm|mathbf|boxed|vec)\{([^{}]+)\}", r"\1", text)
    for k, v in {"\\times":"×","\\div":"÷","\\cdot":"·","\\pm":"±","\\leq":"≤","\\geq":"≥","\\neq":"≠","\\approx":"≈","\\Rightarrow":"⇒","\\rightarrow":"→","\\alpha":"α","\\beta":"β","\\theta":"θ","\\Delta":"Δ","\\pi":"π","\\left":"","\\right":"","$$":"","$":"","\\[":"","\\]":"","\\(":"","\\)":""}.items():
        text = text.replace(k, v)
    text = re.sub(r"\^\{([0-9+\-n]+)\}", lambda m: m.group(1).translate(SUP_MAP), text)
    text = re.sub(r"\^([0-9\-n]+)", lambda m: m.group(1).translate(SUP_MAP), text)
    text = re.sub(r"_\{([0-9a-zA-Z]+)\}", lambda m: m.group(1).lower().translate(SUB_MAP), text)
    text = re.sub(r"([A-Za-z])_([0-9a-zA-Z]{1,3})", lambda m: m.group(1) + m.group(2).lower().translate(SUB_MAP), text)
    text = re.sub(r"\b([vVtRxXyYaAfFpPgG])0\b", lambda m: m.group(1) + "₀", text)
    lines = [("\n────────────────────\n" if l.strip() == "---" else re.sub(r"^\s*[\*\-•]\s+", "", re.sub(r"^\s*#{1,6}\s*(.+)$", r"**\1**", l.rstrip()))) for l in text.splitlines() if l.strip() not in ("***","___")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    esc = html.escape(text)
    esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
    esc = re.sub(r"^(\d+(?:\.\d+)?[\)\.\-]\s*.+)$", r"<b>\1</b>", esc, flags=re.M)
    esc = re.sub(r"^((?:Réponse|Résultat|الجواب|النتيجة)\s*:.*)$", r"<b>\1</b>", esc, flags=re.M)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)

db = json.load(open(DB_FILE, encoding="utf-8")) if os.path.exists(DB_FILE) else {"owner": None, "approved": [], "pending": [], "users": {}}
db.setdefault("approved", [])
db.setdefault("pending", [])
db.setdefault("nemo_key", "")
db.setdefault("nemo_mode", "nemo")
def save_db():
    try: json.dump(db, open(DB_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception: pass

def get_u(cid):
    u = db["users"].setdefault(str(cid), {"h": [], "mid": None, "txt": "", "notes": []})
    u.setdefault("notes", [])
    u.setdefault("stealth", False)
    if u.get("h") and "parts" in u["h"][0]: u["h"] = []
    return u

class Typing:
    def __init__(self, cid, act="typing"):
        self.cid, self.act, self.ev = cid, act, threading.Event()
    def _run(self):
        while not self.ev.is_set():
            try: S.post(f"{BASE_URL}/sendChatAction", json={"chat_id": self.cid, "action": self.act}, timeout=2)
            except Exception: pass
            self.ev.wait(4.0)
    def __enter__(self):
        if self.act == "typing":
            try:
                r = S.post(f"{BASE_URL}/sendMessage", json={"chat_id": self.cid, "text": "⏳ جاري التفكير، انتظر قليلاً..."}, timeout=4).json()
                if r.get("ok"):
                    get_u(self.cid)["think_mid"] = r["result"]["message_id"]
            except Exception:
                pass
        threading.Thread(target=self._run, daemon=True).start()
    def __exit__(self, *a):
        self.ev.set()
        tmid = get_u(self.cid).pop("think_mid", None)
        if tmid:
            try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": self.cid, "message_id": tmid}, timeout=3)
            except Exception: pass

def auto_burn(cid, mids, delay=60):
    def _del():
        time.sleep(delay)
        for m in mids:
            if m:
                try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": m}, timeout=4)
                except Exception: pass
    threading.Thread(target=_del, daemon=True).start()

ACTION_KB = {"inline_keyboard": [
    [
        {"text": "⚡ مختصر", "callback_data": "short"},
        {"text": "💡 شرح", "callback_data": "explain"},
        {"text": "🧹 حيد", "callback_data": "del"}
    ],
    [
        {"text": "💾 حفظ", "callback_data": "save"},
        {"text": "🧠 كويز", "callback_data": "quiz"}
    ]
]}

def send(cid, text, buttons=True):
    u = get_u(cid)
    tmid = u.pop("think_mid", None)
    if tmid:
        try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": tmid}, timeout=3)
        except Exception: pass
    u["txt"] = text
    fmt = clean_fmt(text)
    for i in range(0, len(fmt), 4050):
        chunk = fmt[i:i+4050]
        is_last = (i + 4050 >= len(fmt))
        pay = {"chat_id": cid, "text": chunk, "parse_mode": "HTML"}
        if buttons and is_last: pay["reply_markup"] = ACTION_KB
        r = S.post(f"{BASE_URL}/sendMessage", json=pay, timeout=8).json()
        if not r.get("ok"):
            plain_pay = {"chat_id": cid, "text": re.sub(r"<[^>]+>", "", html.unescape(chunk))}
            if buttons and is_last: plain_pay["reply_markup"] = ACTION_KB
            r = S.post(f"{BASE_URL}/sendMessage", json=plain_pay, timeout=8).json()
        if r.get("ok"):
            u["mid"] = r["result"]["message_id"]
            if u.get("stealth"):
                auto_burn(cid, [u["mid"]], 60)
    save_db()

def dl_file(fid, def_mime="application/octet-stream"):
    fp = S.get(f"{BASE_URL}/getFile?file_id={fid}", timeout=8).json()["result"]["file_path"]
    raw = S.get(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{fp}", timeout=20).content
    ext = os.path.splitext(fp.lower())[1]
    mm = {".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg",".webp":"image/webp",".ogg":"audio/ogg",".oga":"audio/ogg",".mp3":"audio/mp3",".m4a":"audio/mp4",".wav":"audio/wav",".pdf":"application/pdf",".txt":"text/plain"}
    mime = mm.get(ext, def_mime)
    if mime.startswith("image/"):
        try:
            import io
            from PIL import Image, ImageOps, ImageEnhance
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            im = ImageOps.autocontrast(im, cutoff=1)
            im = ImageEnhance.Sharpness(im).enhance(1.8)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=92)
            raw, mime = buf.getvalue(), "image/jpeg"
        except Exception:
            pass
    return base64.b64encode(raw).decode(), mime

def call_nemotron(u, parts, label, keep_ctx=False):
    key = (db.get("nemo_key") or "").strip()
    if not key:
        return None
    user_txt = "\n".join(p["text"] for p in parts if "text" in p).strip()
    if not user_txt:
        return None
    msgs = [{"role": "system", "content": BRAIN}]
    if keep_ctx:
        for x in u["h"][-2:]:
            msgs.append({"role": ("assistant" if x["r"] == "m" else "user"), "content": x["t"]})
    msgs.append({"role": "user", "content": user_txt})

    if key.startswith("nvapi-"):
        url = "https://integrate.api.nvidia.com/v1/chat/completions"
        models = ["nvidia/nemotron-3-ultra-550b-a55b"]
    else:
        url = "https://openrouter.ai/api/v1/chat/completions"
        models = ["nvidia/nemotron-3-ultra-550b-a55b:free", "nvidia/nemotron-3-ultra-550b-a55b"]

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    for mdl in models:
        try:
            res = S.post(url, headers=headers, json={"model": mdl, "messages": msgs, "temperature": 0.1, "max_tokens": 2800}, timeout=25).json()
            if "choices" in res and res["choices"]:
                raw = res["choices"][0]["message"].get("content") or ""
                txt = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
                if txt:
                    u["h"] = [{"r": "u", "t": label[:800]}, {"r": "m", "t": txt[:1500]}]
                    return txt
        except Exception:
            pass
    return None

def ask_ai(cid, parts, label, math_mode=False, search=True, keep_ctx=False):
    u = get_u(cid)
    has_media = any("inline_data" in p or "file_data" in p for p in parts)
    if db.get("nemo_key") and not has_media and db.get("nemo_mode") == "nemo":
        nemo_reply = call_nemotron(u, parts, label, keep_ctx=keep_ctx)
        if nemo_reply:
            return nemo_reply
    contents = [{"role": ("model" if x["r"] == "m" else "user"), "parts": [{"text": x["t"]}]} for x in (u["h"][-2:] if keep_ctx else [])]
    contents.append({"role": "user", "parts": parts})
    models = [
        ("gemini-3.5-flash", 256 if math_mode else 0, [{"code_execution": {}}] if math_mode else ([{"google_search": {}}] if search else None), 14),
        ("gemini-2.5-flash", 256 if math_mode else 0, [{"code_execution": {}}] if math_mode else None, 12),
        ("gemini-3.5-flash-lite", 0, None, 10),
        ("gemini-2.5-flash-lite", 0, None, 10),
    ]
    last_err = ""
    for mdl, budget, tools, tout in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={GEMINI_API_KEY}"
        has_img = any("inline_data" in p and p["inline_data"].get("mime_type", "").startswith("image/") for p in parts)
        cfg = {"temperature": 0.05, "maxOutputTokens": 2800}
        if budget > 0:
            cfg["thinkingConfig"] = {"thinkingBudget": budget}
        if has_img and "flash" in mdl and "lite" not in mdl:
            cfg["mediaResolution"] = "MEDIA_RESOLUTION_HIGH"
        pay = {"systemInstruction": {"parts": [{"text": BRAIN}]}, "contents": contents, "generationConfig": cfg, "safetySettings": SAFETY}
        if tools:
            pay["tools"] = tools
        try:
            res = S.post(url, json=pay, timeout=tout).json()
            if "candidates" in res and res["candidates"][0].get("content"):
                txt = "".join(p.get("text", "") for p in res["candidates"][0]["content"].get("parts", []) if not p.get("thought") and "text" in p).strip()
                if txt:
                    u["h"] = [{"r": "u", "t": label[:800]}, {"r": "m", "t": txt[:1500]}]
                    return txt
            if "error" in res:
                last_err = res["error"].get("message", "")[:90]
        except Exception as e:
            last_err = str(e)[:90]
    if db.get("nemo_key") and not has_media:
        nemo_reply = call_nemotron(u, parts, label, keep_ctx=keep_ctx)
        if nemo_reply: return nemo_reply
    return f"السيرفر عامر دابا، عاود صيفط. ({last_err})"

def make_img(cid, prompt):
    en = ask_ai(cid, [{"text": f"Translate to a short English image prompt (ONLY output the prompt): {prompt}"}], prompt, search=False)
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(en)}?width=1024&height=1024&seed={int(time.time())%99999}&nologo=true"
    img = S.get(url, timeout=25).content
    S.post(f"{BASE_URL}/sendPhoto", data={"chat_id": cid, "caption": f"🎨 {prompt}"}, files={"photo": ("img.jpg", img, "image/jpeg")}, timeout=20)

VIS_PROMPT = (
    "CRITICAL: Solve ALL questions on this sheet in its exact language in ONE message using Meta AI's exact WhatsApp spacing and simple equations (ZERO explanations, ZERO repetition of questions/options):\n"
    "**Number) Short Title**\n\n"
    "Brief given values (if math/physics)\n\n"
    "    Simple, uncomplicated equation (4 spaces indent, short lines)\n\n"
    "**Réponse : Final Result**\n\n"
    "---\n"
    "Use clean Unicode math (vₘ, v₀, x², √(...), ×, /, ≈, m·s⁻¹, m·s⁻²), NO bullets, NO ###, NO LaTeX."
)

from http.server import HTTPServer, BaseHTTPRequestHandler
class Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"HamzaAi 24/7 ONLINE")
    def log_message(self, *a): pass
threading.Thread(target=lambda: HTTPServer(("0.0.0.0", int(__import__("os").environ.get("PORT", 7860))), Ping).serve_forever(), daemon=True).start()

print("HAMZAAI ULTRA PRO ONLINE (Buttons + Proofreader + Formulas + All-in-One)...")
try:
    S.post(f"{BASE_URL}/setMyCommands", json={"commands": [
        {"command": "start", "description": "🚀 القائمة الرئيسية للبوت"},
        {"command": "stealth", "description": "🕵️ تفعيل/إيقاف وضع التخفي (60 ثانية)"},
        {"command": "archive", "description": "📁 تحميل ملف المراجعة (الأرشيف)"},
        {"command": "notes", "description": "📌 عرض المفكرة وتواريخ الفروض"},
        {"command": "reset", "description": "🧹 مسح الذاكرة وبداية موضوع جديد"}
    ]}, timeout=5)
except Exception:
    pass
offset = 0
while True:
    try:
        for upd in S.get(f"{BASE_URL}/getUpdates?offset={offset}&timeout=25", timeout=30).json().get("result", []):
            offset = upd["update_id"] + 1

            cb = upd.get("callback_query")
            if cb:
                cb_id = cb["id"]
                cid = cb["message"]["chat"]["id"]
                mid = cb["message"]["message_id"]
                from_id = cb["from"]["id"]
                action = cb.get("data", "")
                if action.startswith(("allow_", "deny_")) and from_id == db.get("owner"):
                    target_uid = int(action.split("_", 1)[1])
                    if target_uid in db["pending"]:
                        db["pending"].remove(target_uid)
                    if action.startswith("allow_"):
                        if target_uid not in db["approved"]:
                            db["approved"].append(target_uid)
                        save_db()
                        S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ تم قبول المستخدم!"}, timeout=4)
                        S.post(f"{BASE_URL}/editMessageText", json={"chat_id": cid, "message_id": mid, "text": f"✅ تم قبول المستخدم (ID: {target_uid}) بنجاح."}, timeout=4)
                        send(target_uid, "✅ **تم قبول طلبك!** تقدر تستعمل البوت دابا، صيفط سؤالك أو ورقة التمارين.", buttons=False)
                    else:
                        if target_uid in db["approved"]:
                            db["approved"].remove(target_uid)
                        save_db()
                        S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "❌ تم الرفض"}, timeout=4)
                        S.post(f"{BASE_URL}/editMessageText", json={"chat_id": cid, "message_id": mid, "text": f"❌ تم رفض المستخدم (ID: {target_uid})."}, timeout=4)
                        send(target_uid, "❌ تم رفض طلبك لاستعمال البوت.", buttons=False)
                    continue
                u = get_u(cid)
                if action == "save":
                    if u["txt"]:
                        open(f"archive_{cid}.txt", "a", encoding="utf-8").write(f"[{time.strftime('%Y-%m-%d %H:%M')}]\n{u['txt']}\n\n{'='*25}\n\n")
                        S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ تحفظ فـ الأرشيف!"}, timeout=4)
                    else:
                        S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "ما كاين والو يتحفظ"}, timeout=4)
                elif action == "del":
                    S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id}, timeout=3)
                    try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": mid}, timeout=4)
                    except Exception: pass
                elif action == "explain":
                    S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "جاري الشرح بالدارجة..."}, timeout=3)
                    with Typing(cid):
                        send(cid, ask_ai(cid, [{"text": "شرح ليا هاد الجواب والخطوات ديالو بالدارجة المغربية بطريقة ساهلة ومبسطة."}], "شرح", search=False, keep_ctx=True))
                elif action == "short":
                    S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "جاري الاختصار لنظرة واحدة..."}, timeout=3)
                    with Typing(cid):
                        send(cid, ask_ai(cid, [{"text": "Condense the previous solution into an ultra-compact 5-line cheat view (just question number + formula/final answer) that fits on a single phone screen with ZERO scrolling."}], "مختصر", search=False, keep_ctx=True))
                elif action == "quiz":
                    S.post(f"{BASE_URL}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "جاري تحضير الكويز..."}, timeout=3)
                    with Typing(cid):
                        send(cid, ask_ai(cid, [{"text": "Create a rapid 4-question QCM quiz based on the previous topic/exercise (3ème année collège Morocco level), with answers at the bottom."}], "كويز", search=False, keep_ctx=True))
                continue

            msg = upd.get("message", {})
            cid, uid = msg.get("chat", {}).get("id"), msg.get("from", {}).get("id")
            if not cid or not uid: continue
            if not db.get("owner"):
                db["owner"] = uid
                if uid not in db["approved"]:
                    db["approved"].append(uid)
                save_db()
            if uid != db["owner"] and uid not in db["approved"]:
                if uid not in db["pending"]:
                    db["pending"].append(uid)
                    save_db()
                    fn = msg.get("from", {}).get("first_name", "مستخدم")
                    un = msg.get("from", {}).get("username", "")
                    tag = f" (@{un})" if un else ""
                    kb = {"inline_keyboard": [[{"text": "✅ قبول", "callback_data": f"allow_{uid}"}, {"text": "❌ رفض", "callback_data": f"deny_{uid}"}]]}
                    S.post(f"{BASE_URL}/sendMessage", json={
                        "chat_id": db["owner"],
                        "text": f"🔔 <b>طلب دخول جديد للبوت:</b>\n👤 الاسم: {html.escape(fn)}{tag}\n🆔 ID: <code>{uid}</code>",
                        "parse_mode": "HTML",
                        "reply_markup": kb
                    }, timeout=6)
                send(cid, "🔒 هاد البوت **خاص (Privé)**.\nتم إرسال طلبك للمدير، تسنى حتى يقبلك.", buttons=False)
                continue
            u = get_u(cid)
            text = (msg.get("text") or msg.get("caption") or "").strip()
            low = text.lower()

            if uid == db.get("owner") and re.fullmatch(r"(?:nvapi-|sk-or-)[A-Za-z0-9_\-]{20,}", text):
                try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": msg.get("message_id")}, timeout=3)
                except Exception: pass
                db["nemo_key"] = text
                db["nemo_mode"] = "nemo"
                save_db()
                send(cid, "✅ **تم ربط NVIDIA Nemotron 3 Ultra بنجاح!**\n(العقل الأساسي دابا: Nemotron 3 Ultra + الصور/الأوديو: Gemini)\nكتب <b>مود</b> وقتما بغيتي تبدل بيناتهم.", buttons=False)
                continue

            if uid == db.get("owner") and low in ("مود", "/mode", "mode", "نيموترون"):
                if not db.get("nemo_key"):
                    send(cid, "⚠️ باقي ما ربطتيش المفتاح! صيفط مفتاح <code>nvapi-...</code> أو <code>sk-or-...</code> الأول.", buttons=False)
                else:
                    db["nemo_mode"] = "gemini" if db.get("nemo_mode") == "nemo" else "nemo"
                    save_db()
                    active = "🧠 **Nemotron 3 Ultra (550B)**" if db["nemo_mode"] == "nemo" else "⚡ **Gemini 3.5 Flash**"
                    send(cid, f"🔄 تم التبديل إلى: {active}", buttons=False)
                continue

            if low in ("/start", "start", "بدا", "سلام"):
                u["h"] = []
                send(cid, (
                    "🚀 **HamzaAi ULTRA** (خو Meta AI الشامل بالأزرار السريعة)\n\n"
                    "📸 **صورة:** حل مرتب فـ ثواني لجميع المواد\n"
                    "🎯 **صورة + رقم (2.1):** حل سؤال واحد فقط\n"
                    "⚡ **صورة + qcm:** النتائج النهائية فقط\n"
                    "✍️ **صحح + نص أو صورة:** تصحيح الإنشاء والتمارين\n"
                    "📐 **علاقات / قواعد + درس:** ورقة القواعد للحفظ\n"
                    "📝 **لخص / ترجم:** تلخيص درس أو ترجمة فورية\n"
                    "🧠 **كويز + مادة:** اختبار QCM قبل الفرض\n"
                    "🎨 **رسم / تخيل + وصف:** توليد أي صورة\n"
                    "🎤 **أوديو / يوتيوب:** فهم الأوديو وتلخيص الفيديوهات\n"
                    "💾 **حفظ / ملف / طباعة / مفكرة / حيد**"
                ), buttons=False)
                continue
            if low.startswith(("ملاحظة ", "note ")):
                note_txt = text.split(" ", 1)[1].strip()
                if note_txt:
                    u["notes"].append(f"• {note_txt} ({time.strftime('%d/%m')})")
                    save_db()
                    send(cid, "📌 تسجلات فـ المفكرة! (كتب <b>مفكرة</b> باش تشوفهم)", buttons=False)
                continue
            if low in ("/notes", "مفكرة", "ملاحظاتي", "notes"):
                send(cid, "📌 **المفكرة ديالك:**\n\n" + ("\n".join(u["notes"]) if u["notes"] else "باقي ما سجلتي والو. كتب مثلاً: <code>ملاحظة فرض الفيزياء الخميس</code>"), buttons=False)
                continue
            if low in ("مسح المفكرة", "clear notes"):
                u["notes"] = []; save_db(); send(cid, "🗑️ تم مسح المفكرة.", buttons=False); continue
            if low in ("حفظ", "save"):
                try: S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": msg.get("message_id")}, timeout=3)
                except Exception: pass
                if u["txt"]:
                    open(f"archive_{cid}.txt", "a", encoding="utf-8").write(f"[{time.strftime('%Y-%m-%d %H:%M')}]\n{u['txt']}\n\n{'='*25}\n\n")
                    send(cid, "✅ تحفظ فـ الأرشيف! (كتب <b>ملف</b> باش تيليشارجيه)", buttons=False)
                continue
            if low in ("/archive", "ملف", "ارشيف", "archive"):
                fn = f"archive_{cid}.txt"
                if os.path.exists(fn): S.post(f"{BASE_URL}/sendDocument", data={"chat_id": cid, "caption": "📁 ملف المراجعة"}, files={"document": ("Revision_HamzaAi.txt", open(fn, "rb"))}, timeout=15)
                else: send(cid, "الأرشيف باقي خاوي.", buttons=False)
                continue
            if low in ("طباعة", "print", "pdf"):
                if u["txt"]:
                    hdoc = f"<html><meta charset='utf-8'><body style='font-family:sans-serif;max-width:720px;margin:25px auto;line-height:1.7'>{clean_fmt(u['txt']).replace(chr(10),'<br>')}</body></html>"
                    S.post(f"{BASE_URL}/sendDocument", data={"chat_id": cid, "caption": "📄 جاهز للطباعة"}, files={"document": ("Solution.html", hdoc.encode(), "text/html")}, timeout=15)
                continue
            if low in ("حيد", "del", "clear"):
                if u["mid"]:
                    try:
                        S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": u["mid"]}, timeout=3)
                        S.post(f"{BASE_URL}/deleteMessage", json={"chat_id": cid, "message_id": msg.get("message_id")}, timeout=3)
                    except Exception: pass
                continue
            if low in ("/reset", "مسح", "موضوع جديد"):
                u["h"] = []; send(cid, "تم مسح الذاكرة!", buttons=False); continue
            if low in ("/stealth", "تخفي", "stealth", "تدمير"):
                u["stealth"] = not u.get("stealth", False)
                save_db()
                msg_st = "🕵️ **وضع التخفي مفعّل:** أي سؤال أو جواب غيتمسح بوحدو مورا 60 ثانية!" if u["stealth"] else "👁️ **تم إيقاف وضع التخفي:** الشات رجع عادي."
                send(cid, msg_st, buttons=False)
                continue

            if u.get("stealth") and msg.get("message_id"):
                auto_burn(cid, [msg.get("message_id")], 60)

            if uid == db.get("owner") and low in ("المقبولين", "users", "الاعضاء"):
                others = [str(x) for x in db.get("approved", []) if x != db["owner"]]
                lst = "\n".join(f"• <code>{x}</code>" for x in others) if others else "ما كاين حتى واحد مقبول من غيرك دابا."
                send(cid, f"👥 <b>الناس المقبولين فـ البوت:</b>\n\n{lst}\n\n(لحذف شي واحد كتب: <code>حذف 123456</code>)", buttons=False)
                continue
            if uid == db.get("owner") and low.startswith(("حذف ", "طرد ", "ban ")):
                try:
                    rem_id = int(text.split(" ", 1)[1].strip())
                    if rem_id in db["approved"] and rem_id != db["owner"]:
                        db["approved"].remove(rem_id)
                        save_db()
                        send(cid, f"🚫 تم حذف <code>{rem_id}</code> من البوت.", buttons=False)
                except Exception:
                    pass
                continue

            photos, voice, audio, doc = msg.get("photo"), msg.get("voice"), msg.get("audio"), msg.get("document")
            yt_match = re.search(r"(https?://(?:www\.|m\.)?(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)[\w\-]+)", text)
            img_gen = re.match(r"^(?:رسم|ارسم|تخيل|imagine|draw)\s+(.+)$", text, re.I)

            if img_gen and not photos:
                with Typing(cid, "upload_photo"):
                    try: make_img(cid, img_gen.group(1))
                    except Exception: send(cid, "تعذر رسم الصورة دابا، عاود جرب.", buttons=False)
                continue

            if not (photos or voice or audio or doc or text): continue
            with Typing(cid):
                try:
                    if photos:
                        b64, mime = dl_file(photos[-1]["file_id"], "image/jpeg")
                        if low in ("qcm", "نتيجة"):
                            q = "Give ONLY final answers/QCM letters in 1 line (e.g. 1) B | 2) 14.5 m/s)."
                        elif low in ("لخص", "تلخيص", "resume", "résumé"):
                            q = "Summarize this lesson page cleanly into concise, easy-to-memorize key points in the same language (bold titles, no bullets)."
                        elif low in ("صحح", "تصحيح", "corrige", "correct"):
                            q = "Check the student's handwritten work/essay in this image, point out mistakes briefly, and give the clean corrected version."
                        elif low.startswith(("ترجم", "tr", "translate")):
                            q = "Translate all text in this image accurately and cleanly into Arabic (if French/English) or French (if Arabic)."
                        elif text:
                            q = f"{VIS_PROMPT}\nSolve ONLY: '{text}'"
                        else:
                            q = VIS_PROMPT
                        send(cid, ask_ai(cid, [{"inline_data": {"mime_type": mime, "data": b64}}, {"text": q}], f"[Img] {text}", math_mode=True))
                    elif voice or audio:
                        fobj = voice or audio
                        b64, mime = dl_file(fobj["file_id"], "audio/ogg" if voice else "audio/mp3")
                        q = text or "Transcribe the core question/command from this audio (Darija, French, or Arabic) and give ONLY the direct, verified answer immediately in the same language. ZERO filler, ZERO explanations, ZERO extra options."
                        send(cid, ask_ai(cid, [{"inline_data": {"mime_type": mime, "data": b64}}, {"text": q}], "[Audio]", math_mode=True))
                    elif doc:
                        dm = doc.get("mime_type", "")
                        b64, mime = dl_file(doc["file_id"], dm)
                        q = VIS_PROMPT if dm.startswith("image/") else (text or "Summarize/solve cleanly in Meta AI style.")
                        send(cid, ask_ai(cid, [{"inline_data": {"mime_type": mime, "data": b64}}, {"text": q}], "[File]", math_mode=True))
                    elif text:
                        if yt_match:
                            yt_url = yt_match.group(1)
                            q = f"Summarize this YouTube video cleanly in Arabic/Darija or the user's language: {text}"
                            send(cid, ask_ai(cid, [{"file_data": {"file_uri": yt_url}}, {"text": q}], q, search=False))
                        elif low.startswith(("كويز", "quiz")):
                            topic = text[4:].strip() or "the previous lesson/topic"
                            q = f"Create a rapid 4-question multiple-choice quiz (QCM) about: {topic} (3ème année collège Morocco level), and put the correct answers at the very bottom."
                            send(cid, ask_ai(cid, [{"text": q}], text, search=False))
                        elif low.startswith(("صحح ", "corrige ", "correct ")):
                            to_fix = text.split(" ", 1)[1]
                            q = f"Correct any grammar, spelling, or logic mistakes in this text and provide the clean, natural corrected version: {to_fix}"
                            send(cid, ask_ai(cid, [{"text": q}], text, search=False))
                        elif low.startswith(("علاقات ", "قواعد ", "formules ", "regles ")):
                            topic = text.split(" ", 1)[1]
                            q = f"Give a compact, easy-to-memorize cheat sheet of all key formulas/rules for: {topic} (3ème année collège Morocco level) using clean Unicode math, bold headers, no bullets, no LaTeX."
                            send(cid, ask_ai(cid, [{"text": q}], text, search=False))
                        elif low.startswith(("ترجم ", "tr ", "translate ")):
                            to_tr = text.split(" ", 1)[1]
                            q = f"Translate this cleanly into Arabic (if French/English) or French (if Arabic), output ONLY the translation: {to_tr}"
                            send(cid, ask_ai(cid, [{"text": q}], text, search=False))
                        else:
                            is_math = any(c in text for c in "=+-*/×÷√^0123456789")
                            is_fu = any(low.startswith(w) for w in ("شرح", "علاش", "كيفاش", "زيد", "كمل", "فصل", "بسط", "وضح", "pourquoi", "comment", "explique"))
                            send(cid, ask_ai(cid, [{"text": text}], text, math_mode=is_math, keep_ctx=is_fu))
                except Exception as e:
                    send(cid, f"Error: {e}", buttons=False)
    except Exception:
        time.sleep(2)
