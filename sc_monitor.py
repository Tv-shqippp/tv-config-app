"""Check public announcements. Only explicit manual approval can change sc_domain.txt."""
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.request import urlopen

from bs4 import BeautifulSoup

CHANNEL = "streaming_community"
DOMAIN = re.compile(r"streaming-community\.[a-z]{2,24}")
CONFIG = Path("sc_domain.txt")


def latest(html):
    posts = {}
    for node in BeautifulSoup(html, "html.parser").select("[data-post]"):
        match = re.fullmatch(CHANNEL + r"/([0-9]+)", node["data-post"])
        body = node.select_one(".tgme_widget_message_text")
        if match and body:
            text = " ".join(body.stripped_strings)
            if re.search(r"dominio\s+aggiornato", text, re.I):
                posts[int(match[1])] = text
    if not posts:
        raise ValueError("Nessun annuncio riconosciuto su Telegram")
    number = max(posts)
    parts = re.split(r"\bnuovo\s*:\s*", posts[number], flags=re.I)
    if len(parts) != 2:
        raise ValueError("Annuncio ambiguo o incompleto")
    host = parts[1].lower().removeprefix("https://").removeprefix("http://").removesuffix("/")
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


def main():
    with urlopen(f"https://t.me/s/{CHANNEL}", timeout=25) as response:
        if response.url.split("?")[0].rstrip("/") != f"https://t.me/s/{CHANNEL}":
            raise ValueError("Redirect Telegram inatteso")
        number, host = latest(response.read().decode("utf-8"))
    old = CONFIG.read_text(encoding="utf-8-sig").strip()
    new = f"https://{host}/"
    title = f"StreamingCommunity #{number} - {host}"
    body = (f"[Annuncio Telegram](https://t.me/{CHANNEL}/{number})\n\n"
            f"Configurazione attuale: `{old}`\n\nProposta: `{new}`\n\n")
    changed = old.rstrip("/") != new.rstrip("/")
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
        CONFIG.write_text(new + "\n", encoding="utf-8")
        return
    issues = json.loads(gh("api", "repos/{owner}/{repo}/issues?state=all&per_page=100"
                           "&creator=github-actions%5Bbot%5D"))
    if not any(issue["title"] == title for issue in issues):
        print(gh("issue", "create", "--title", title, "--body", body))


if __name__ == "__main__":
    main()
