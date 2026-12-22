import json
import os
import requests

# These come from your GitHub Secrets (the locker)
GH_TOKEN = os.environ["GH_PAT"]
GROQ_KEY = os.environ["GROQ_API_KEY"]
TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TG_CHAT = os.environ["TELEGRAM_CHAT_ID"]
THIS_REPO = os.environ.get("GITHUB_REPOSITORY", "")

# The AI model name. If you get an error about the model, see the note below.
MODEL = "llama-3.3-70b-versatile"

GH_HEADERS = {
    "Authorization": f"Bearer {GH_TOKEN}",
    "Accept": "application/vnd.github+json",
}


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

    r = requests.post(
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


def send_telegram(text):
    r = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        json={"chat_id": TG_CHAT, "text": text},
        timeout=30,
    )
    r.raise_for_status()


def main():
    posted = load_posted()
    repo = pick_repo(posted)
    if repo is None:
        send_telegram("I could not find any project to write about.")
        return

    readme = get_readme(repo["full_name"])
    commits = get_commits(repo["full_name"])
    post = write_post(repo, readme, commits)

    send_telegram(f"Draft for: {repo['name']}\n\n{post}")

    posted.append(repo["full_name"])
    with open("posted.json", "w") as f:
        json.dump(posted, f, indent=2)


main()
