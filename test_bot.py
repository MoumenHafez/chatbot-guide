import os, json, hmac, hashlib, time, types
os.environ.update(ANTHROPIC_API_KEY="x", WA_TOKEN="t", WA_PHONE_ID="1", WA_VERIFY_TOKEN="v", WA_APP_SECRET="s", STAFF_NUMBER="999", GRAPH_VERSION="vTEST")
import bot
sent = []
bot.send = lambda to, text: sent.append((to, text))
bot.ai.messages.create = lambda **k: types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="من 9 لـ 5")])
c = bot.app.test_client()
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
