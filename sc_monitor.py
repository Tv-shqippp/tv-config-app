"""Check public announcements and synchronize both TV settings automatically."""
import ipaddress
import socket
import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from bs4 import BeautifulSoup

CHANNEL = "streaming_community"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
CONFIG = Path("sc_domain.txt")
REMOTE = Path("remote.json")


def https_host(url):
    match = re.fullmatch(r"https://([^/]+)/?", url, re.I | re.ASCII)
    if not match:
        raise ValueError("È richiesto un dominio HTTPS senza percorso")
    name = match[1].lower()
    host = name.encode("idna").decode("ascii")
    labels = host.split(".")
    if (len(host) > 253 or len(labels) < 2 or not all(LABEL.fullmatch(s) for s in labels)
            or not re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]+", labels[-1])
            or labels[-1] in {"localhost", "local", "internal", "lan", "home", "arpa", "onion"}):
        raise ValueError("Dominio non valido o locale")
    for original, ascii_label in zip(name.split("."), labels, strict=True):
        decoded = ascii_label.encode("ascii").decode("idna")
        if not original.isascii() and decoded != original:
            raise ValueError("Conversione ambigua del dominio")
    return host


def check_public_dns(host):
    # Check every address returned to the runner, without requesting the site.
    answers = socket.getaddrinfo(host + ".", 443, type=socket.SOCK_STREAM)
    if not answers:
        raise ValueError("Nessun indirizzo DNS")
    for answer in answers:
        ip = ipaddress.ip_address(answer[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Il dominio punta a un indirizzo non pubblico")


def latest(html):
    posts = {}
    for node in BeautifulSoup(html, "html.parser").select("[data-post]"):
        if "service_message" in node.get("class", []) or node.select_one(".tgme_widget_service_strong_text"):
            continue
        match = re.fullmatch(CHANNEL + r"/([0-9]+)", node["data-post"])
        body = node.select_one(".tgme_widget_message_text")
        if match and body:
            posts[int(match[1])] = body
    if not posts:
        raise ValueError("Nessun post Telegram")
    number = max(posts)
    body = posts[number]
    for removed in body.select("s, del, strike"):
        removed.decompose()
    caption = body.get_text(" ", strip=True)

    # Read actual destinations, independently of headings, emoji and captions.
    urls = []
    for link in body.select("a[href]"):
        url = link["href"]
        label = link.get_text(" ", strip=True)
        link.decompose()
        if re.match(r"https?://(?:t\.me|telegram\.me)(?:/|$)", url, re.I):
            continue
        if "." in label and " " not in label:
            visible = label if "://" in label else "https://" + label
            if https_host(visible) != https_host(url):
                raise ValueError("Collegamento diverso dal testo")
        urls.append(url)
    urls.extend(re.findall(r"(?<!\S)https?://\S+", body.get_text(" ", strip=True), re.I))
    if len(urls) != 1:
        raise ValueError("Serve un solo collegamento esterno nel post")
    host = https_host(urls[0])
    if not ({"streaming-community", "streamingcommunity"} & set(host.split("."))
            or re.search(r"streaming[- ]?community|dominio\s+aggiornato", caption, re.I)):
        raise ValueError("Link estraneo a StreamingCommunity")
    if host in {"t.me", "telegram.me"}:
        raise ValueError("Link Telegram non utilizzabile")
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
    if https_host(new) != host:
        raise ValueError("Dominio non normalizzato")
    changed = primary != new or old != new
    if changed:
        check_public_dns(host)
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
