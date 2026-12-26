"""Check public announcements and synchronize both TV settings automatically."""
import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from bs4 import BeautifulSoup

CHANNEL = "streaming_community"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)?streaming-community\.[a-z]{2,24}")
CONFIG = Path("sc_domain.txt")
REMOTE = Path("remote.json")


def latest(html):
    posts = {}
    for node in BeautifulSoup(html, "html.parser").select("[data-post]"):
        if "service_message" in node.get("class", []):
            continue
        match = re.fullmatch(CHANNEL + r"/([0-9]+)", node["data-post"])
        body = node.select_one(".tgme_widget_message_text")
        if match and body:
            text = " ".join(body.stripped_strings)
            if re.search(r"dominio\s+aggiornato", text, re.I):
                posts[int(match[1])] = body
    if not posts:
        raise ValueError("Nessun annuncio riconosciuto su Telegram")
    number = max(posts)
    body = posts[number]
    separator = re.compile(r"\bnuovo\s*:\s*", re.I)
    parts = separator.split(" ".join(body.stripped_strings))
    if len(parts) != 2:
        raise ValueError("Annuncio ambiguo o incompleto")
    label = parts[1].lower().removeprefix("https://").removeprefix("http://").removesuffix("/")
    # Telegram may display just the brand. Only use a single link after "Nuovo:".
    host = label
    links = body.select("a[href]")
    for link in links:
        link.replace_with("[link]")
    plain = separator.split(" ".join(body.stripped_strings))
    if len(plain) != 2:
        raise ValueError("Annuncio ambiguo")
    if plain[1] != parts[1]:
        if plain[1] != "[link]":
            raise ValueError("Collegamento ambiguo")
        target = links[-1]["href"].lower()
        if not target.startswith("https://"):
            raise ValueError("Collegamento non HTTPS")
        host = target.removeprefix("https://").removesuffix("/")
        if label not in ("streaming-community", host):
            raise ValueError("Collegamento diverso dal testo")
    if not DOMAIN.fullmatch(host):
        raise ValueError("Formato del dominio inatteso")
    return number, host


def announcement():
    url = f"https://t.me/s/{CHANNEL}"
    for attempt in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                if response.url.split("?")[0].rstrip("/") != url:
                    raise ValueError("Redirect Telegram inatteso")
                return latest(response.read().decode("utf-8"))
        except (URLError, TimeoutError, ConnectionError) as error:
            if attempt == 2 or (isinstance(error, HTTPError) and error.code < 500):
                raise
            time.sleep(3 * (attempt + 1))


def sync(number, host):
    checkpoint = Path(".github/sc-last-post.txt")
    previous = int(checkpoint.read_text().strip()) if checkpoint.exists() else 0
    if number < previous:
        raise ValueError("Annuncio precedente all'ultimo pubblicato")
    remote = json.loads(REMOTE.read_text(encoding="utf-8-sig"))
    if remote.get("version") != 1 or not isinstance(remote.get("domains", {}), dict):
        raise ValueError("Formato remote.json non supportato")
    domains = remote.setdefault("domains", {})
    primary = domains.get("streamingCommunity", "")
    if not isinstance(primary, str):
        raise ValueError("Dominio StreamingCommunity non valido in remote.json")
    old = CONFIG.read_text(encoding="utf-8-sig").strip()
    new = f"https://{host}/"
    changed = primary != new or old != new
    if changed:
        domains["streamingCommunity"] = new
        data = (json.dumps(remote, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
        if len(data) > 32768:
            raise ValueError("remote.json supera il limite di lettura dell'app")
        if primary != new:
            REMOTE.write_bytes(data)
        if old != new:
            CONFIG.write_text(new + "\n", encoding="utf-8")
    if number > previous:
        checkpoint.write_text(f"{number}\n", encoding="ascii")
    return changed


def main():
    number, host = announcement()
    changed = sync(number, host)
    status = "Aggiornamento preparato" if changed else "File già allineati"
    message = f"{status} per remote.json e sc_domain.txt: `{host}` ([annuncio #{number}](https://t.me/{CHANNEL}/{number}))"
    print(message)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(message, file=summary)


if __name__ == "__main__":
    main()
