"""Run the email poller as a dedicated process next to a WSGI web server."""
import os
import threading

from config_store import load_local_env

load_local_env()

if os.environ.get("EMAIL_ENABLED") != "1":
    raise SystemExit("Set EMAIL_ENABLED=1 before starting the email worker.")

from bot import get_answer
from email_channel import start_email_worker

start_email_worker(get_answer)
threading.Event().wait()
