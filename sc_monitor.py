"""Check public announcements and synchronize both TV settings after approval."""
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from bs4 import BeautifulSoup

CHANNEL = "streaming_community"
DOMAIN = re.compile(r"streaming-community\.[a-z]{2,24}")
CONFIG = Path("sc_domain.txt")
REMOTE = Path("remote.json")


def latest(html):
    posts = {}
    for node in BeautifulSoup(html, "html.parser").select("[data-post]"):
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


def approved(event, ref, confirmation, number, host):
    if not confirmation:
        return False
    if (event, ref, confirmation) != ("workflow_dispatch", "refs/heads/main", f"{number} {host}"):
        raise ValueError("Conferma non valida o annuncio cambiato. Controlla il riepilogo.")
    return True


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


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


def main():
    number, host = announcement()
    remote = json.loads(REMOTE.read_text(encoding="utf-8-sig"))
    if remote.get("version") != 1 or not isinstance(remote.get("domains", {}), dict):
        raise ValueError("Formato remote.json non supportato")
    domains = remote.setdefault("domains", {})
    primary = domains.get("streamingCommunity", "")
    if not isinstance(primary, str):
        raise ValueError("Dominio StreamingCommunity non valido in remote.json")
    old = CONFIG.read_text(encoding="utf-8-sig").strip()
    new = f"https://{host}/"
    title = f"StreamingCommunity #{number} - {host}"
    body = (f"[Annuncio Telegram](https://t.me/{CHANNEL}/{number})\n\n"
            f"remote.json: `{primary or 'non impostato'}`\n\n"
            f"sc_domain.txt: `{old}`\n\nProposta per entrambi: `{new}`\n\n")
    changed = any(url not in (new, new[:-1]) for url in (primary, old))
    if changed:
        body += ("Verifica il dominio prima di distribuirlo alle TV. Per approvare, apri "
                 f"[Actions](https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/sc-monitor.yml), "
                 f"seleziona **Run workflow** su **main** e inserisci `{number} {host}` nella conferma.")
    else:
        body += "Il dominio coincide con la configurazione."
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(body, file=summary)
    apply = approved(os.environ["GITHUB_EVENT_NAME"], os.environ["GITHUB_REF"],
                     os.getenv("CONFIRM", "").strip(), number, host)
    if not changed:
        return
    if apply:
        domains["streamingCommunity"] = new
        data = (json.dumps(remote, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
        if len(data) > 32768:
            raise ValueError("remote.json supera il limite di lettura dell'app")
        REMOTE.write_bytes(data)
        CONFIG.write_text(new + "\n", encoding="utf-8")
        return
    issues = json.loads(gh("api", "repos/{owner}/{repo}/issues?state=all&per_page=100"
                           "&creator=github-actions%5Bbot%5D"))
    if not any(issue["title"] == title for issue in issues):
        print(gh("issue", "create", "--title", title, "--body", body))


if __name__ == "__main__":
    main()
