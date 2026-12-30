(() => {
  const script = document.currentScript;
  if (!script) return;
  const api = script.dataset.api || new URL("/api/chat", script.src).href;
  const title = script.dataset.title || "مساعد خدمة العملاء";
  const storageKey = `chatbot-guide-session:${api}`;
  let sessionId = "";
  try { sessionId = sessionStorage.getItem(storageKey) || ""; } catch (_) {}
  if (!sessionId) {
    sessionId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    try { sessionStorage.setItem(storageKey, sessionId); } catch (_) {}
  }
  const root = document.createElement("div");
  const shadow = root.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = `
    :host { all: initial; font-family: Arial, sans-serif; direction: rtl; }
    .launcher { position: fixed; z-index: 2147483000; inset-inline-end: 22px; bottom: 22px; border: 0; border-radius: 999px; padding: 14px 18px; background: #176b55; color: white; font-size: 15px; cursor: pointer; box-shadow: 0 5px 20px #0003; }
    .panel { position: fixed; z-index: 2147483000; inset-inline-end: 22px; bottom: 82px; width: min(360px, calc(100vw - 32px)); height: min(480px, calc(100vh - 120px)); display: none; flex-direction: column; background: white; color: #17221e; border: 1px solid #dce5e1; border-radius: 14px; box-shadow: 0 8px 32px #0003; overflow: hidden; }
    .panel.open { display: flex; } header { padding: 14px; color: white; background: #176b55; font-weight: bold; }
    .messages { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
    .message { max-width: 85%; padding: 9px 11px; border-radius: 12px; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 14px; line-height: 1.45; }
    .user { align-self: flex-start; background: #e6f2ed; } .bot { align-self: flex-end; background: #f0f2f1; }
    form { display: flex; gap: 8px; padding: 10px; border-top: 1px solid #e5e9e7; }
    input { min-width: 0; flex: 1; border: 1px solid #cbd5d1; border-radius: 9px; padding: 10px; font-size: 14px; }
    form button { border: 0; border-radius: 9px; padding: 0 13px; background: #176b55; color: white; cursor: pointer; }
    form button:disabled { opacity: .6; cursor: wait; }
  `;
  const panel = document.createElement("section");
  panel.className = "panel";
  panel.innerHTML = `<header></header><div class="messages" aria-live="polite"></div><form><input maxlength="4000" aria-label="اكتب رسالتك" placeholder="اكتب رسالتك هنا"><button type="submit">إرسال</button></form>`;
  panel.querySelector("header").textContent = title;
  const launcher = document.createElement("button");
  launcher.className = "launcher";
  launcher.type = "button";
  launcher.textContent = "اسألنا";
  launcher.setAttribute("aria-expanded", "false");
  shadow.append(style, panel, launcher);
  document.body.append(root);

  const messages = panel.querySelector(".messages");
  const form = panel.querySelector("form");
  const input = panel.querySelector("input");
  const submit = panel.querySelector("button[type=submit]");
  function addMessage(text, who) {
    const item = document.createElement("div");
    item.className = `message ${who}`;
    item.textContent = text;
    messages.append(item);
    messages.scrollTop = messages.scrollHeight;
  }
  launcher.addEventListener("click", () => {
    const open = panel.classList.toggle("open");
    launcher.setAttribute("aria-expanded", String(open));
    if (open) input.focus();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message || submit.disabled) return;
    addMessage(message, "user");
    input.value = "";
    submit.disabled = true;
    try {
      const response = await fetch(api, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, session_id: sessionId })
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "تعذر إرسال الرسالة");
      addMessage(result.reply || "مش قادر أرد دلوقتي.", "bot");
    } catch (error) {
      addMessage(error.message || "حصلت مشكلة في الاتصال. جرّب تاني.", "bot");
    } finally {
      submit.disabled = false;
      input.focus();
    }
  });
})();
