import os
import requests

_raw_token = os.environ.get("LINKEDIN_ACCESS_TOKEN", "").split()
if not _raw_token:
    raise SystemExit("LINKEDIN_ACCESS_TOKEN secret is missing or empty in this repo.")
TOKEN = _raw_token[0]

# LinkedIn needs a version number (year + month). If you ever get error 426,
# the version is too old: change it to a newer one (for example 202612).
API_VERSION = "202609"

IMAGE_FILE = "pending_image.png"


def escape_text(text):
    """LinkedIn treats some characters as special codes, so we mark them as plain text."""
    special = set("\\|{}@[]()<>*_~")
    return "".join("\\" + ch if ch in special else ch for ch in text)


def li_headers():
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "LinkedIn-Version": API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }


def upload_image(person_urn):
    """Upload the picture to LinkedIn and return its id."""
    r = requests.post(
        "https://api.linkedin.com/rest/images?action=initializeUpload",
        headers=li_headers(),
        json={"initializeUploadRequest": {"owner": person_urn}},
        timeout=30,
    )
    r.raise_for_status()
    value = r.json()["value"]

    with open(IMAGE_FILE, "rb") as f:
        up = requests.put(
            value["uploadUrl"],
            headers={"Authorization": f"Bearer {TOKEN}"},
            data=f.read(),
            timeout=60,
        )
    up.raise_for_status()
    return value["image"]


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
    person_urn = f"urn:li:person:{r.json()['sub']}"

    # Step 2: upload the picture (if there is one)
    image_urn = None
    if os.path.exists(IMAGE_FILE):
        try:
            image_urn = upload_image(person_urn)
            print("Picture uploaded.")
        except Exception as e:
            print("Posting without the image. The image upload failed:", e)

    # Step 3: create the post
    body = {
        "author": person_urn,
        "commentary": escape_text(text),
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    if image_urn:
        body["content"] = {
            "media": {"id": image_urn, "altText": "Project overview card"}
        }

    r = requests.post(
        "https://api.linkedin.com/rest/posts",
        headers=li_headers(),
        json=body,
        timeout=30,
    )
    if r.status_code != 201:
        print("LinkedIn refused the post:", r.status_code, r.text)
        r.raise_for_status()
    print("Posted to LinkedIn! Post id:", r.headers.get("x-restli-id"))


main()
