"""Optional email connector using IMAP over TLS and SMTP over TLS."""
import email
import email.policy
import imaplib
import logging
import os
import smtplib
import threading
import time
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr

_thread_history = {}


def _settings(require_imap=False):
    required = ["EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD"]
    if require_imap:
        required.append("EMAIL_IMAP_HOST")
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError("Missing email settings: " + ", ".join(missing))
    return {
        "imap_host": os.environ.get("EMAIL_IMAP_HOST", ""),
        "imap_port": int(os.environ.get("EMAIL_IMAP_PORT", "993")),
        "smtp_host": os.environ["EMAIL_SMTP_HOST"],
        "smtp_port": int(os.environ.get("EMAIL_SMTP_PORT", "465")),
        "smtp_security": os.environ.get("EMAIL_SMTP_SECURITY", "ssl").lower(),
        "user": os.environ["EMAIL_USER"],
        "password": os.environ["EMAIL_PASSWORD"],
        "from": os.environ.get("EMAIL_FROM", os.environ["EMAIL_USER"]),
        "staff": os.environ.get("EMAIL_STAFF_EMAIL", ""),
        "poll_seconds": max(10, int(os.environ.get("EMAIL_POLL_SECONDS", "30"))),
    }


def test_email_settings(values):
    """Authenticate against configured IMAP and SMTP servers without sending mail."""
    required = ("EMAIL_IMAP_HOST", "EMAIL_SMTP_HOST", "EMAIL_USER", "EMAIL_PASSWORD")
    missing = [name for name in required if not values.get(name)]
    if missing:
        raise RuntimeError("أكمل الإعدادات: " + ", ".join(missing))
    with imaplib.IMAP4_SSL(values["EMAIL_IMAP_HOST"], int(values.get("EMAIL_IMAP_PORT") or 993)) as mailbox:
        mailbox.login(values["EMAIL_USER"], values["EMAIL_PASSWORD"])
        mailbox.logout()
    security = (values.get("EMAIL_SMTP_SECURITY") or "ssl").lower()
    host, port = values["EMAIL_SMTP_HOST"], int(values.get("EMAIL_SMTP_PORT") or 465)
    if security == "ssl":
        smtp = smtplib.SMTP_SSL(host, port, timeout=20)
    elif security == "starttls":
        smtp = smtplib.SMTP(host, port, timeout=20)
    else:
        raise RuntimeError("EMAIL_SMTP_SECURITY لازم يكون ssl أو starttls")
    with smtp:
        if security == "starttls":
            smtp.starttls()
        smtp.login(values["EMAIL_USER"], values["EMAIL_PASSWORD"])


def _send(message):
    cfg = _settings()
    if cfg["smtp_security"] == "starttls":
        smtp = smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=30)
    elif cfg["smtp_security"] == "ssl":
        smtp = smtplib.SMTP_SSL(cfg["smtp_host"], cfg["smtp_port"], timeout=30)
    else:
        raise RuntimeError("EMAIL_SMTP_SECURITY must be ssl or starttls")
    with smtp:
        if cfg["smtp_security"] == "starttls":
            smtp.starttls()
        smtp.login(cfg["user"], cfg["password"])
        smtp.send_message(message)


def notify_staff(to, subject, body):
    """Send a plain-text staff handoff notification."""
    if not to:
        return False
    cfg = _settings()
    message = EmailMessage()
    message["From"] = cfg["from"]
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    _send(message)
    return True


def _text_body(message):
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
            try:
                return part.get_content().strip()
            except (LookupError, UnicodeDecodeError):
                payload = part.get_payload(decode=True) or b""
                return payload.decode(part.get_content_charset() or "utf-8", errors="replace").strip()
    return ""


def _decoded_header(value):
    return str(make_header(decode_header(value or "")))


def _reply(original, recipient, subject, body):
    cfg = _settings()
    message = EmailMessage()
    message["From"] = cfg["from"]
    message["To"] = recipient
    message["Subject"] = subject if subject.lower().startswith("re:") else "Re: " + subject
    message["In-Reply-To"] = original.get("Message-ID", "")
    refs = original.get("References", "")
    message["References"] = (refs + " " + original.get("Message-ID", "")).strip()
    message.set_content(body)
    _send(message)


def _process(raw_message, get_answer):
    original = email.message_from_bytes(raw_message, policy=email.policy.default)
    sender = parseaddr(str(original.get("Reply-To") or original.get("From") or ""))[1]
    subject = _decoded_header(original.get("Subject")) or "رسالة خدمة العملاء"
    body = _text_body(original)
    cfg = _settings()
    if not sender or sender.lower() == cfg["from"].lower() or not body:
        return
    if original.get("Auto-Submitted", "no").lower() != "no":
        return
    references = str(original.get("References", "")).split()
    thread_id = references[0] if references else str(original.get("In-Reply-To", ""))
    if not thread_id:
        thread_id = str(original.get("Message-ID", sender))
    history = list(_thread_history.get(thread_id, []))
    answer = get_answer(body[:4000], history)
    handed_off = answer is None
    if handed_off:
        answer = "هحوّلك لموظف يساعدك."
        if cfg["staff"]:
            notify_staff(cfg["staff"], "طلب متابعة عبر البريد", f"من: {sender}\nالعنوان: {subject}\n\n{body[:4000]}")
    _reply(original, sender, subject, answer)
    if not handed_off:
        history.extend(({"role": "user", "content": body[:4000]},
                        {"role": "assistant", "content": answer}))
        if len(_thread_history) > 1000:
            _thread_history.pop(next(iter(_thread_history)))
        _thread_history[thread_id] = history[-20:]
    logging.info("email reply sent to %s", sender)


def _poll_once(get_answer):
    cfg = _settings(require_imap=True)
    with imaplib.IMAP4_SSL(cfg["imap_host"], cfg["imap_port"]) as mailbox:
        mailbox.login(cfg["user"], cfg["password"])
        mailbox.select("INBOX")
        status, data = mailbox.search(None, "UNSEEN")
        if status != "OK":
            raise RuntimeError("Could not search the email inbox")
        for uid in data[0].split():
            status, fetched = mailbox.fetch(uid, "(RFC822)")
            if status != "OK":
                continue
            raw = next((item[1] for item in fetched if isinstance(item, tuple)), None)
            if raw is None:
                continue
            try:
                _process(raw, get_answer)
                mailbox.store(uid, "+FLAGS", "\\Seen")
            except Exception:
                logging.exception("email processing failed")


def start_email_worker(get_answer):
    """Start the inbox poller once for a single-process development server."""
    cfg = _settings(require_imap=True)

    def run():
        while True:
            try:
                _poll_once(get_answer)
            except Exception:
                logging.exception("email inbox polling failed")
            time.sleep(cfg["poll_seconds"])

    threading.Thread(target=run, name="email-inbox", daemon=True).start()
