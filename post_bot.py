import json
import os
import random
import time
import requests
from PIL import Image, ImageDraw, ImageFont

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

IMAGE_FILE = "pending_image.png"

GH_HEADERS = {
    "Authorization": f"Bearer {GH_TOKEN}",
    "Accept": "application/vnd.github+json",
}

BUTTONS = {
    "inline_keyboard": [
        [{"text": "✅ Post it", "callback_data": "approve"}],
        [
            {"text": "✏️ Edit", "callback_data": "edit"},
            {"text": "❌ Skip", "callback_data": "deny"},
        ],
    ]
}

# A different writing style each day, so posts never feel the same
ANGLES = [
    "a short personal story about why I started building this project",
    "a problem I faced and how this project solves it",
    "one important thing I learned while building it",
    "a behind-the-scenes look at how it works, in 3 simple steps",
    "what makes this project different, and what I want to improve next",
]

# Colour themes for the picture: (top colour, bottom colour)
THEMES = [
    ((15, 23, 42), (30, 64, 175)),
    ((17, 24, 39), (109, 40, 217)),
    ((6, 78, 59), (15, 23, 42)),
    ((124, 45, 18), (30, 27, 75)),
    ((12, 74, 110), (15, 23, 42)),
]


def load_json(path, default):
    """Read a JSON file. If it is missing or broken, use the default."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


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
    return load_json("posted.json", [])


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


def ask_groq(prompt, temperature=0.8):
    """Send a prompt to Groq and return the answer text."""
    r = post_with_retry(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def write_post(repo, readme, commits):
    """Ask the AI (Groq) to write the LinkedIn post."""
    angle = random.choice(ANGLES)

    # A quote from YOUR list (quotes.json), copied word for word
    quotes = load_json("quotes.json", [])
    if quotes:
        q = random.choice(quotes)
        quote_part = (
            f'Quote to include: "{q["text"]}" - {q["author"]}\n'
            "Put this quote in quotation marks with the author's name. "
            "Copy it EXACTLY, do not change a single word, and connect it "
            "to the project in one sentence."
        )
    else:
        quote_part = "Do not include any quote."

    # REAL feedback that you saved in feedback.json
    feedback = load_json("feedback.json", {})
    real_feedback = feedback.get(repo["name"], [])
    if real_feedback:
        feedback_part = (
            "Real feedback from people (include one of these EXACTLY as written, "
            "in quotation marks, with the name or role given):\n- "
            + "\n- ".join(real_feedback)
        )
    else:
        feedback_part = (
            "There is NO feedback available. Do NOT invent any feedback, reviews "
            "or testimonials. Instead, end the post by asking readers one short "
            "question and inviting them to share their feedback or ideas."
        )

    prompt = f"""Write an engaging LinkedIn post about my project.

Project name: {repo['name']}
Short description: {repo.get('description')}
Website link: {repo.get('homepage')}
Main language: {repo.get('language')}
Topics: {repo.get('topics')}
GitHub stars: {repo.get('stargazers_count')}, forks: {repo.get('forks_count')}
Recent changes: {commits}
README (may be cut short):
{readme}

Writing angle for today: {angle}

{quote_part}

{feedback_part}

Rules:
- Write in first person, in simple, friendly, confident English.
- Between 120 and 200 words.
- First line: a short, curious hook that makes people want to read more. Start it with one emoji.
- Use short paragraphs with blank lines between them.
- Use 3 to 5 emojis in total, placed naturally. Do not overuse them.
- Say what the project does and one specific, interesting detail.
- Mention stars or forks only if the number is 5 or more.
- If there is a website link, put it near the end.
- Finish with 2 or 3 relevant hashtags.
- Plain text only. No markdown, no asterisks, no bold, no headings.
- Use ONLY facts given above. Never invent features, numbers, results, users or feedback.
- Give only the post text, nothing else."""

    return ask_groq(prompt, temperature=0.8)


# ---------------------------------------------------------------
# The picture (made by the robot, with words written by Groq)
# ---------------------------------------------------------------

def clean(text, limit):
    """Keep only simple letters (the picture font cannot draw emojis)."""
    text = "".join(ch for ch in str(text or "") if ord(ch) < 0x2000)
    return " ".join(text.split())[:limit]


def pretty_name(name):
    return name.replace("-", " ").replace("_", " ").strip()


def make_image_text(repo, post):
    """Ask Groq for the short words that go on the picture."""
    prompt = f"""Create short text for a picture card about a software project.

Project name: {repo['name']}
Description: {repo.get('description')}
Main language: {repo.get('language')}
Topics: {repo.get('topics')}
LinkedIn post about it:
{post}

Reply with ONLY a JSON object, no other text, in exactly this shape:
{{"headline": "...", "tagline": "...", "points": ["...", "...", "..."]}}

Rules:
- headline: at most 5 words. The project name or a catchy title for it.
- tagline: at most 14 words. What the project does.
- points: exactly 3 items, each at most 6 words, each a real feature from the information above.
- Plain English letters only. No emojis. Use ONLY facts given above."""
    try:
        text = ask_groq(prompt, temperature=0.4)
        return json.loads(text[text.index("{"): text.rindex("}") + 1])
    except Exception as e:
        print("Could not get picture text from Groq, using simple text:", e)
        return {}


def load_font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for folder in ("/usr/share/fonts/truetype/dejavu/", ""):
        try:
            return ImageFont.truetype(folder + name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def wrap(draw, text, font, max_width):
    """Break text into lines that fit the width."""
    lines, line = [], ""
    for word in text.split():
        test = (line + " " + word).strip()
        if draw.textlength(test, font=font) <= max_width:
            line = test
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def make_card(repo, info, path):
    """Draw the project card and save it as a PNG file."""
    W, H = 1200, 627  # the size LinkedIn likes
    top, bottom = random.choice(THEMES)
    img = Image.new("RGB", (W, H), top)
    draw = ImageDraw.Draw(img)

    # Smooth colour fade from top to bottom
    for y in range(H):
        t = y / H
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line([(0, y), (W, y)], fill=color)
    draw.rectangle([0, 0, 18, H], fill=(56, 189, 248))  # side stripe

    x, max_w, y = 80, W - 160, 70

    headline = clean(info.get("headline"), 40) or clean(pretty_name(repo["name"]), 40)
    size = 84 if len(headline) <= 16 else 64
    f_title = load_font(size, bold=True)
    for line in wrap(draw, headline, f_title, max_w)[:2]:
        draw.text((x, y), line, font=f_title, fill="white")
        y += size + 10
    y += 10

    tagline = clean(info.get("tagline"), 120) or clean(repo.get("description"), 120)
    f_tag = load_font(36)
    for line in wrap(draw, tagline, f_tag, max_w)[:2]:
        draw.text((x, y), line, font=f_tag, fill=(203, 213, 225))
        y += 48
    y += 25

    points = [clean(p, 60) for p in (info.get("points") or [])]
    points = [p for p in points if p][:3]
    if not points:
        points = [clean(t, 40) for t in (repo.get("topics") or [])][:3]
    f_pt = load_font(34)
    for p in points:
        lines = wrap(draw, p, f_pt, max_w - 50)
        if not lines:
            continue
        draw.ellipse([x, y + 12, x + 16, y + 28], fill=(56, 189, 248))
        draw.text((x + 40, y), lines[0], font=f_pt, fill="white")
        y += 56

    # Footer bar
    draw.rectangle([0, H - 90, W, H], fill=(8, 12, 24))
    f_foot = load_font(28)
    language = clean(repo.get("language"), 30)
    left = f"Built with {language}" if language else "Open source on GitHub"
    draw.text((x, H - 62), left, font=f_foot, fill=(148, 163, 184))
    site = clean((repo.get("homepage") or "").replace("https://", "").replace("http://", "").rstrip("/"), 40)
    if site:
        w = draw.textlength(site, font=f_foot)
        draw.text((W - 60 - w, H - 62), site, font=f_foot, fill=(56, 189, 248))

    img.save(path, "PNG")


def try_make_image(repo, post):
    """Make the picture. If anything goes wrong, carry on without it."""
    if os.path.exists(IMAGE_FILE):
        os.remove(IMAGE_FILE)  # never reuse an old picture
    try:
        info = make_image_text(repo, post)
        make_card(repo, info, IMAGE_FILE)
        return True
    except Exception as e:
        print("Could not make the picture:", e)
        return False


# ---------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------

def send_telegram(text, buttons=False):
    """Send a message to your Telegram (with buttons if asked)."""
    payload = {"chat_id": TG_CHAT, "text": text}
    if buttons:
        payload["reply_markup"] = BUTTONS
    r = post_with_retry(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        json=payload,
        timeout=30,
    )
    r.raise_for_status()


def send_photo(path):
    """Send the picture to your Telegram."""
    with open(path, "rb") as f:
        r = post_with_retry(
            f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto",
            data={"chat_id": TG_CHAT},
            files={"photo": f},
            timeout=60,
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
    state = load_json("state.json", {"offset": 0})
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

    # Make the picture for the post
    has_image = try_make_image(repo, post)

    # Save the draft, and mark it as "waiting for your answer"
    with open("pending_post.txt", "w", encoding="utf-8") as f:
        f.write(post)
    save_state("pending")

    if has_image:
        try:
            send_photo(IMAGE_FILE)
        except Exception as e:
            print("Could not send the picture to Telegram:", e)

    send_telegram(
        f"Draft for: {repo['name']}\n\n{post}\n\n"
        "Tap a button below. To edit, tap Edit or just send me your new version of the post as a message.",
        buttons=True,
    )

    posted.append(repo["full_name"])
    with open("posted.json", "w") as f:
        json.dump(posted, f, indent=2)


main()
