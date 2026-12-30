import os, hmac, hashlib, logging, threading
from pathlib import Path
import requests, anthropic
from flask import Flask, request, send_from_directory
from config_store import load_local_env, read_settings, save_settings, SECRET_NAMES, read_company_file, write_company_file

ROOT = Path(__file__).resolve().parent
load_local_env()
app = Flask(__name__, static_folder=str(ROOT / "static"))
logging.basicConfig(filename="chats.log", level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(message)s")
ai = None
openai_ai = None
MODEL = os.environ.get("MODEL", "claude-haiku-5-5")
AI_PROVIDER = os.environ.get("AI_PROVIDER", "anthropic").lower()
WA_NAMES = ("WA_TOKEN", "WA_PHONE_ID", "WA_VERIFY_TOKEN", "WA_APP_SECRET", "STAFF_NUMBER", "GRAPH_VERSION")
WHATSAPP_ENABLED = os.environ.get("WHATSAPP_ENABLED", "1") == "1" and all(os.environ.get(name) for name in WA_NAMES)
TOKEN = os.environ.get("WA_TOKEN", "")
PHONE_ID = os.environ.get("WA_PHONE_ID", "")
VERIFY = os.environ.get("WA_VERIFY_TOKEN", "")
APP_SECRET = os.environ.get("WA_APP_SECRET", "").encode()
STAFF = os.environ.get("STAFF_NUMBER", "")
GRAPH = f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION', '')}/{PHONE_ID}/messages"
WEB_ALLOWED_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.environ.get("WEB_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
}

INFO = read_company_file("info.txt")
SYSTEM = read_company_file("instructions.txt") + "\n\nالمعلومات المعتمدة:\n" + INFO
HANDOFF_WORDS = ["شكوى", "إنسان", "موظف", "خصم", "فلوس", "استرجاع"]
seen, paused = set(), set()
web_history = {}
web_history_lock = threading.Lock()


def send(to, text):
    if not WHATSAPP_ENABLED:
        logging.warning("WhatsApp is disabled; message was not sent")
        return
    r = requests.post(GRAPH, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=20,
                      json={"messaging_product": "whatsapp", "to": to,
                            "type": "text", "text": {"body": text}})
    if not r.ok:
        logging.error("send failed %s %s", r.status_code, r.text)


def handoff(user, text):
    paused.add(user)
    send(user, "هحوّلك لزميلي يساعدك.")
    send(STAFF, f"محتاج متابعة من {user}: {text}")


def get_answer(text, history=None):
    """Return an answer, or None when a person should take over."""
    if any(word in text for word in HANDOFF_WORDS):
        return None
    try:
        global ai, openai_ai
        messages = list(history or []) + [{"role": "user", "content": text}]
        if AI_PROVIDER == "openai":
            from openai import OpenAI
            if openai_ai is None:
                openai_ai = OpenAI()
            response = openai_ai.responses.create(
                model=os.environ.get("OPENAI_MODEL", "gpt-6-luna"),
                instructions=SYSTEM, input=messages, max_output_tokens=500,
            )
            answer = response.output_text.strip()
        else:
            if ai is None:
                ai = anthropic.Anthropic()
            msg = ai.messages.create(model=MODEL, max_tokens=500, system=SYSTEM,
                                     messages=messages)
            answer = "".join(b.text for b in msg.content if b.type == "text").strip()
    except Exception:
        logging.exception("model error")
        return None
    if not answer or "HANDOFF" in answer:
        return None
    return answer


def _local_setup_request():
    return request.remote_addr in {"127.0.0.1", "::1"}


@app.get("/setup")
def setup_page():
    if not _local_setup_request():
        return "Setup is available on this computer only", 403
    return send_from_directory(app.static_folder, "setup.html")


@app.get("/api/setup/settings")
def setup_settings():
    if not _local_setup_request():
        return {"error": "local access only"}, 403
    values = read_settings()
    for name in SECRET_NAMES:
        values[name] = "" if not values.get(name) else "__saved__"
    values["info"] = read_company_file("info.txt")
    values["instructions"] = read_company_file("instructions.txt")
    return values


@app.post("/api/setup/settings")
def update_setup_settings():
    if not _local_setup_request():
        return {"error": "local access only"}, 403
    submitted = request.get_json(silent=True)
    if not isinstance(submitted, dict):
        return {"error": "expected a JSON object"}, 400
    info = submitted.get("info")
    instructions = submitted.get("instructions")
    if isinstance(info, str):
        write_company_file("info.txt", info.strip() + "\n")
    if isinstance(instructions, str):
        write_company_file("instructions.txt", instructions.strip() + "\n")
    save_settings(submitted)
    return {"ok": True, "restart_required": True}


@app.post("/api/setup/test/<provider>")
def test_setup_provider(provider):
    if not _local_setup_request():
        return {"error": "local access only"}, 403
    values = read_settings()
    if provider == "claude":
        key = values.get("ANTHROPIC_API_KEY", "")
        if not key:
            return {"ok": False, "message": "أضف مفتاح Claude واحفظه أولًا."}, 400
        try:
            client = anthropic.Anthropic(api_key=key)
            result = client.messages.create(
                model=values.get("MODEL") or "claude-haiku-5-5", max_tokens=24,
                messages=[{"role": "user", "content": "Reply with OK"}],
            )
            return {"ok": True, "message": "اتصال Claude ناجح."}
        except Exception as exc:
            logging.exception("Claude setup test failed")
            return {"ok": False, "message": f"فشل اتصال Claude: {str(exc)[:240]}"}, 400
    if provider == "openai":
        key = values.get("OPENAI_API_KEY", "")
        if not key:
            return {"ok": False, "message": "أضف مفتاح OpenAI واحفظه أولًا."}, 400
        try:
            from openai import OpenAI
            client = OpenAI(api_key=key)
            client.responses.create(
                model=values.get("OPENAI_MODEL") or "gpt-6-luna",
                input="Reply with OK", max_output_tokens=16,
            )
            return {"ok": True, "message": "اتصال OpenAI ناجح."}
        except Exception as exc:
            logging.exception("OpenAI setup test failed")
            return {"ok": False, "message": f"فشل اتصال OpenAI: {str(exc)[:240]}"}, 400
    if provider == "reply":
        selected = (values.get("AI_PROVIDER") or "anthropic").lower()
        key_name = "OPENAI_API_KEY" if selected == "openai" else "ANTHROPIC_API_KEY"
        key = values.get(key_name, "")
        text = (request.get_json(silent=True) or {}).get("message", "")
        history = (request.get_json(silent=True) or {}).get("history", [])
        if not key:
            return {"ok": False, "message": "أضف مفتاح المزوّد المحدد واحفظه أولًا."}, 400
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            return {"ok": False, "message": "اكتب رسالة اختبار قصيرة."}, 400
        if not isinstance(history, list) or len(history) > 20 or any(
            not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}
            or not isinstance(item.get("content"), str) or len(item["content"]) > 4000
            for item in history
        ):
            return {"ok": False, "message": "سجل المحادثة التجريبية غير صالح."}, 400
        try:
            system = read_company_file("instructions.txt") + "\n\nالمعلومات المعتمدة:\n" + read_company_file("info.txt")
            messages = history + [{"role": "user", "content": text.strip()}]
            if selected == "openai":
                from openai import OpenAI
                client = OpenAI(api_key=key)
                result = client.responses.create(
                    model=values.get("OPENAI_MODEL") or "gpt-6-luna", instructions=system,
                    input=messages, max_output_tokens=300,
                )
                reply = result.output_text.strip()
            else:
                client = anthropic.Anthropic(api_key=key)
                result = client.messages.create(
                    model=values.get("MODEL") or "claude-haiku-5-5", max_tokens=300,
                    system=system, messages=messages,
                )
                reply = "".join(block.text for block in result.content if block.type == "text").strip()
            return {"ok": True, "message": reply or "الرد فاضي.", "reply": reply, "handoff": "HANDOFF" in reply}
        except Exception as exc:
            logging.exception("Bot reply test failed")
            return {"ok": False, "message": f"فشل اختبار الرد: {str(exc)[:240]}"}, 400
    if provider == "whatsapp":
        token, phone_id = values.get("WA_TOKEN", ""), values.get("WA_PHONE_ID", "")
        version = values.get("GRAPH_VERSION", "")
        if not all((token, phone_id, version)):
            return {"ok": False, "message": "أكمل Access Token وPhone Number ID وGraph API version."}, 400
        try:
            response = requests.get(
                f"https://graph.facebook.com/{version}/{phone_id}",
                headers={"Authorization": f"Bearer {token}"},
                params={"fields": "id,display_phone_number,verified_name"}, timeout=20,
            )
            response.raise_for_status()
            data = response.json()
            number = data.get("display_phone_number", "")
            return {"ok": True, "message": f"اتصال Meta ناجح. {number}".strip()}
        except Exception as exc:
            logging.exception("WhatsApp setup test failed")
            details = getattr(getattr(exc, "response", None), "text", "")
            return {"ok": False, "message": f"فشل اتصال Meta: {(details or str(exc))[:240]}"}, 400
    if provider == "email":
        try:
            from email_channel import test_email_settings
            test_email_settings(values)
            return {"ok": True, "message": "اتصال IMAP وSMTP ناجح."}
        except Exception as exc:
            logging.exception("Email setup test failed")
            return {"ok": False, "message": f"فشل اختبار البريد: {str(exc)[:240]}"}, 400
    return {"error": "unknown provider"}, 404


def handle(user, text):
    logging.info("IN %s %s", user, text)
    if user in paused:                          # الموظف ماسك المحادثة
        return
    answer = get_answer(text)
    if answer is None:
        return handoff(user, text)
    send(user, answer)
    logging.info("OUT %s %s", user, answer)


@app.after_request
def allow_website_origin(response):
    origin = request.headers.get("Origin", "").rstrip("/")
    if origin in WEB_ALLOWED_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Vary"] = "Origin"
    return response


@app.route("/api/chat", methods=["POST", "OPTIONS"])
def website_chat():
    if request.method == "OPTIONS":
        return "", 204
    origin = request.headers.get("Origin", "").rstrip("/")
    if WEB_ALLOWED_ORIGINS and origin not in WEB_ALLOWED_ORIGINS:
        return {"error": "origin not allowed"}, 403
    data = request.get_json(silent=True) or {}
    text = data.get("message", "")
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        return {"error": "message must be between 1 and 4000 characters"}, 400
    session_id = data.get("session_id", "")
    if not isinstance(session_id, str) or len(session_id) > 100:
        return {"error": "invalid session_id"}, 400
    text = text.strip()
    with web_history_lock:
        history = list(web_history.get(session_id, [])) if session_id else []
    answer = get_answer(text, history)
    if answer is None:
        answer = "هحوّلك لموظف يساعدك."
        staff_email = os.environ.get("EMAIL_STAFF_EMAIL")
        if staff_email:
            try:
                from email_channel import notify_staff
                notify_staff(staff_email, "طلب متابعة من دردشة الموقع", text.strip())
            except Exception:
                logging.exception("website handoff notification failed")
    elif session_id:
        history.extend(({"role": "user", "content": text},
                        {"role": "assistant", "content": answer}))
        with web_history_lock:
            if len(web_history) > 1000:
                web_history.pop(next(iter(web_history)))
            web_history[session_id] = history[-20:]
    return {"reply": answer}


@app.get("/webhook")
def verify():
    if not WHATSAPP_ENABLED:
        return "WhatsApp is not configured", 503
    if request.args.get("hub.verify_token") == VERIFY:
        return request.args.get("hub.challenge", "")
    return "no", 403


@app.post("/webhook")
def webhook():
    if not WHATSAPP_ENABLED:
        return "WhatsApp is not configured", 503
    sig = "sha256=" + hmac.new(APP_SECRET, request.data, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.encode(), request.headers.get("X-Hub-Signature-256", "").encode()):
        return "bad signature", 403
    for entry in request.json.get("entry", []):
        for change in entry.get("changes", []):
            for m in change.get("value", {}).get("messages", []):
                if m.get("type") != "text" or m["id"] in seen:
                    continue
                seen.add(m["id"])
                threading.Thread(target=handle, args=(m["from"], m["text"]["body"])).start()
    return "ok"


if __name__ == "__main__":
    if os.environ.get("BOT_OFF") != "1":        # زرار الإيقاف
        if os.environ.get("EMAIL_ENABLED") == "1":
            from email_channel import start_email_worker
            start_email_worker(get_answer)
        app.run(host="127.0.0.1", port=8000)
