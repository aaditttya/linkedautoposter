import os
import requests

TOKEN = os.environ["LINKEDIN_ACCESS_TOKEN"].split()[0]

# LinkedIn needs a version number (year + month). If you ever get error 426,
# the version is too old: change it to a newer one (for example 202612).
API_VERSION = "202609"


def escape_text(text):
    """LinkedIn treats some characters as special codes, so we mark them as plain text."""
    special = set("\\|{}@[]()<>*_~")
    return "".join("\\" + ch if ch in special else ch for ch in text)


def main():
    try:
        with open("pending_post.txt", encoding="utf-8") as f:
            text = f.read().strip()
    except FileNotFoundError:
        raise SystemExit("No pending_post.txt found. Run the draft workflow first.")
    if not text:
        raise SystemExit("pending_post.txt is empty. Nothing to post.")

    # Step 1: ask LinkedIn who we are
    r = requests.get(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": f"Bearer {TOKEN}"},
        timeout=30,
    )
    if not r.ok:
        print("Could not read your LinkedIn profile:", r.status_code, r.text)
        r.raise_for_status()
    person_id = r.json()["sub"]

    # Step 2: create the post
    r = requests.post(
        "https://api.linkedin.com/rest/posts",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "LinkedIn-Version": API_VERSION,
            "X-Restli-Protocol-Version": "2.0.0",
        },
        json={
            "author": f"urn:li:person:{person_id}",
            "commentary": escape_text(text),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        },
        timeout=30,
    )
    if r.status_code != 201:
        print("LinkedIn refused the post:", r.status_code, r.text)
        r.raise_for_status()
    print("Posted to LinkedIn! Post id:", r.headers.get("x-restli-id"))


main()
