import json
import os
import time
import requests

# These come from your GitHub Secrets (the locker).
# .split()[0] removes any extra junk text, like blank lines or "From https://..."
GH_TOKEN = os.environ["GH_PAT"].split()[0]
GROQ_KEY = os.environ["GROQ_API_KEY"].split()[0]
TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"].split()[0]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"].split()[0]
THIS_REPO = os.environ.get("GITHUB_REPOSITORY", "")

# The AI model name. If you get a 404 error from Groq,
# check console.groq.com/docs/models for a current model.
MODEL = "openai/gpt-oss-120b"

GH_HEADERS = {
    "Authorization": f"Bearer {GH_TOKEN}",
    "Accept": "application/vnd.github+json",
}

BUTTONS = {
    "inline_keyboard": [[
        {"text": "✅ Post it", "callback_data": "approve"},
        {"text": "❌ Skip", "callback_data": "deny"},
    ]]
}


def post_with_retry(url, tries=5, **kwargs):
    """Send a web request. If the network fails, wait and try again."""
    last_error = None
    for attempt in range(1, tries + 1):
        try:
            return requests.post(url, **kwargs)
        except requests.exceptions.ConnectionError as e:
            last_error = e
            print(f"Connection failed (try {attempt} of {tries}). Waiting...")
            time.sleep(attempt * 10)
    raise last_error


def load_posted():
    """Read the list of projects we already wrote about."""
    try:
        with open("posted.json") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def pick_repo(posted):
    """Choose one of your projects that we have not posted about yet."""
    r = requests.get(
        "https://api.github.com/user/repos",
        headers=GH_HEADERS,
        params={"per_page": 100, "sort": "pushed", "affiliation": "owner"},
        timeout=30,
    )
    r.raise_for_status()
    repos = [
        x for x in r.json()
        if not x["fork"] and not x["archived"] and x["full_name"] != THIS_REPO
    ]
    fresh = [x for x in repos if x["full_name"] not in posted]
    if not fresh:  # we covered everything, so start the list again
        posted.clear()
        fresh = repos
    if not fresh:
        return None
    # Prefer projects that have a website link (deployed projects)
    with_site = [x for x in fresh if x.get("homepage")]
    return (with_site or fresh)[0]


def get_readme(full_name):
    r = requests.get(
        f"https://api.github.com/repos/{full_name}/readme",
        headers={**GH_HEADERS, "Accept": "application/vnd.github.raw+json"},
        timeout=30,
    )
    return r.text[:3000] if r.ok else "No README found."


def get_commits(full_name):
    r = requests.get(
        f"https://api.github.com/repos/{full_name}/commits",
        headers=GH_HEADERS,
        params={"per_page": 5},
        timeout=30,
    )
    if not r.ok:
        return []
    return [c["commit"]["message"].split("\n")[0] for c in r.json()]


def write_post(repo, readme, commits):
    """Ask the AI (Groq) to write the LinkedIn post."""
    prompt = f"""Write a LinkedIn post about my project.

Project name: {repo['name']}
Short description: {repo.get('description')}
Website link: {repo.get('homepage')}
Main language: {repo.get('language')}
Recent changes: {commits}
README (may be cut short):
{readme}

Rules:
- Write in first person (I built...), in simple friendly English.
- Under 150 words.
- Start with one catchy first line.
- Say what the project does and one interesting thing about it.
- If there is a website link, put it near the end.
- Use at most 3 hashtags.
- Use ONLY facts given above. Do not invent features or numbers.
- Give only the post text, nothing else."""

    r = post_with_retry(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def send_telegram(text, buttons=False):
    """Send a message to your Telegram (with Post/Skip buttons if asked)."""
    payload = {"chat_id": TG_CHAT, "text": text}
    if buttons:
        payload["reply_markup"] = BUTTONS
    r = post_with_retry(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        json=payload,
        timeout=30,
    )
    r.raise_for_status()


def latest_offset():
    """Find the newest Telegram update, so old messages are ignored."""
    r = requests.get(
        f"https://api.telegram.org/bot{TG_TOKEN}/getUpdates",
        params={"offset": -1, "timeout": 0},
        timeout=30,
    )
    r.raise_for_status()
    result = r.json().get("result", [])
    return result[-1]["update_id"] + 1 if result else None


def save_state(status):
    """Remember that a draft is waiting for your answer."""
    try:
        with open("state.json") as f:
            state = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {"offset": 0}
    state["status"] = status
    new_offset = latest_offset()
    if new_offset is not None:
        state["offset"] = new_offset
    with open("state.json", "w") as f:
        json.dump(state, f, indent=2)


def main():
    posted = load_posted()
    repo = pick_repo(posted)
    if repo is None:
        send_telegram("I could not find any project to write about.")
        return

    readme = get_readme(repo["full_name"])
    commits = get_commits(repo["full_name"])
    post = write_post(repo, readme, commits)

    # Also print the draft in the run log, so it is never lost
    print("----- DRAFT -----")
    print(post)
    print("-----------------")

    # Save the draft, and mark it as "waiting for your answer"
    with open("pending_post.txt", "w", encoding="utf-8") as f:
        f.write(post)
    save_state("pending")

    send_telegram(
        f"Draft for: {repo['name']}\n\n{post}\n\n"
        "Tap a button below, or send me your edited version of the post as a message.",
        buttons=True,
    )

    posted.append(repo["full_name"])
    with open("posted.json", "w") as f:
        json.dump(posted, f, indent=2)


main()
