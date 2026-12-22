import json
import os
import subprocess
import sys

import requests

TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].split()[0]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"].split()[0]
API = f"https://api.telegram.org/bot{TG_TOKEN}"

APPROVE_WORDS = {"yes", "y", "approve", "post", "ok"}
DENY_WORDS = {"no", "n", "skip", "deny", "cancel"}
EDIT_WORDS = {"edit", "write"}

BUTTONS = {
    "inline_keyboard": [
        [{"text": "✅ Post it", "callback_data": "approve"}],
        [
            {"text": "✏️ Edit", "callback_data": "edit"},
            {"text": "❌ Skip", "callback_data": "deny"},
        ],
    ]
}

CALLBACK_ACTIONS = {"approve": "approve", "deny": "deny", "edit": "edit_request"}


def tg(method, **payload):
    r = requests.post(f"{API}/{method}", json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def send(text, buttons=False):
    payload = {"chat_id": TG_CHAT, "text": text}
    if buttons:
        payload["reply_markup"] = BUTTONS
    tg("sendMessage", **payload)


def load_state():
    try:
        with open("state.json") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"status": "idle", "offset": 0}


def save_state(state):
    with open("state.json", "w") as f:
        json.dump(state, f, indent=2)


def read_pending():
    try:
        with open("pending_post.txt", encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def write_pending(text):
    with open("pending_post.txt", "w", encoding="utf-8") as f:
        f.write(text)


def read_action(upd):
    """Turn one Telegram update into: approve, deny, edit_request, edit, or nothing."""
    cq = upd.get("callback_query")
    if cq:  # a button tap
        chat_id = str(cq.get("message", {}).get("chat", {}).get("id", ""))
        if chat_id != TG_CHAT:
            return None, None
        try:
            tg("answerCallbackQuery", callback_query_id=cq["id"])
        except Exception:
            pass  # old taps can expire, that is fine
        return CALLBACK_ACTIONS.get(cq.get("data")), None

    msg = upd.get("message")
    if msg:  # a typed message
        if str(msg["chat"]["id"]) != TG_CHAT:
            return None, None
        text = (msg.get("text") or "").strip()
        if not text or text.startswith("/"):
            return None, None
        low = text.lower()
        if low in APPROVE_WORDS:
            return "approve", None
        if low in DENY_WORDS:
            return "deny", None
        if low in EDIT_WORDS:
            return "edit_request", None
        return "edit", text  # any other text becomes your new version of the post
    return None, None


def main():
    state = load_state()
    updates = tg("getUpdates", offset=state["offset"], timeout=0)["result"]

    for upd in updates:
        state["offset"] = upd["update_id"] + 1
        if state.get("status") != "pending":
            save_state(state)
            continue  # nothing is waiting for an answer, so ignore it

        action, new_text = read_action(upd)

        if action == "deny":
            state["status"] = "idle"
            save_state(state)
            send("Skipped. Nothing was posted. See you next time!")

        elif action == "edit_request":
            save_state(state)
            send(
                "✏️ Send me the new version of your post as a message, "
                "and I will use it instead of the draft.\n\n"
                "Tip: you can copy the draft above, change it, and send it back. "
                "You can also write a completely new post yourself."
            )

        elif action == "edit":
            if len(new_text) > 3000:
                save_state(state)
                send("That is too long (LinkedIn allows 3000 characters). Send a shorter version.")
                continue
            write_pending(new_text)
            save_state(state)
            send(f"Updated draft:\n\n{new_text}\n\nTap a button below.", buttons=True)

        elif action == "approve":
            if not read_pending():
                state["status"] = "idle"
                save_state(state)
                send("I could not find a saved draft to post.")
                continue
            result = subprocess.run(
                [sys.executable, "publish_linkedin.py"],
                capture_output=True, text=True,
            )
            if result.returncode == 0:
                state["status"] = "idle"
                save_state(state)  # save first, so it can never post twice
                send("✅ Posted to LinkedIn!")
            else:
                save_state(state)
                tail = (result.stdout + result.stderr)[-500:]
                send(f"❌ LinkedIn did not accept the post.\n\n{tail}\n\nTap to try again.", buttons=True)

        else:
            save_state(state)

    save_state(state)


main()
