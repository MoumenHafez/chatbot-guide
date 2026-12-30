import os, json, hmac, hashlib, time, types
os.environ.update(ANTHROPIC_API_KEY="x", WHATSAPP_ENABLED="1", WA_TOKEN="t", WA_PHONE_ID="1", WA_VERIFY_TOKEN="v", WA_APP_SECRET="s", STAFF_NUMBER="999", GRAPH_VERSION="vTEST")
import bot
bot.ai = types.SimpleNamespace(messages=types.SimpleNamespace())
sent = []
bot.send = lambda to, text: sent.append((to, text))
bot.ai.messages.create = lambda **k: types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="من 9 لـ 5")])
c = bot.app.test_client()
setup = c.get("/setup")
assert setup.status_code == 200 and "حفظ الإعدادات".encode() in setup.data
assert b"platform.openai.com/api-keys" in setup.data and b"platform.claude.com/settings/keys" in setup.data
assert b"data-step=\"1\"" in setup.data and b"data-step=\"2\"" in setup.data and b"data-step=\"3\"" in setup.data
assert b"chat-form" in setup.data and b"history:chatHistory" in setup.data
settings = c.get("/api/setup/settings").get_json()
assert settings["ANTHROPIC_API_KEY"] in ("", "__saved__")
assert settings["OPENAI_API_KEY"] in ("", "__saved__")
assert settings["WA_TOKEN"] in ("", "__saved__")
assert settings["info"]
assert c.get("/api/setup/settings", environ_base={"REMOTE_ADDR": "192.0.2.5"}).status_code == 403
bot.AI_PROVIDER = "openai"
bot.openai_ai = types.SimpleNamespace(responses=types.SimpleNamespace(create=lambda **k: types.SimpleNamespace(output_text="OpenAI test reply")))
assert bot.get_answer("اختبار") == "OpenAI test reply"
bot.AI_PROVIDER = "anthropic"
assert c.get("/webhook?hub.verify_token=v&hub.challenge=42").data == b"42"
def post(i, text, sig=True):
    body = json.dumps({"entry":[{"changes":[{"value":{"messages":[{"id":i,"from":"20","type":"text","text":{"body":text}}]}}]}]}).encode()
    h = "sha256=" + hmac.new(b"s", body, hashlib.sha256).hexdigest() if sig else "bad"
    r = c.post("/webhook", data=body, content_type="application/json", headers={"X-Hub-Signature-256": h}); time.sleep(0.2); return r.status_code
assert post("a", "المواعيد؟") == 200 and sent == [("20", "من 9 لـ 5")]
post("a", "المواعيد؟"); assert len(sent) == 1
assert post("b", "x", sig=False) == 403
post("c", "عندي شكوى"); assert sent[-1][0] == "999" and len(sent) == 3
post("d", "المواعيد؟"); assert len(sent) == 3
print("ALL TESTS PASSED")
