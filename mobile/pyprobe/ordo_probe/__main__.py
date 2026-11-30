"""Prüft im iOS-Simulator, ob der Ordo-Helfer (studi_sync + PFERD) eingebettet läuft.

Start im Testbed: `run -- -m ordo_probe`. Schreibt Zeilen „PROBE …“ und am Ende „PROBE RESULT ok|fail“.
Kein Login: Es wird nur die öffentliche ILIAS-Anmeldeseite geladen und der IMAP-Server begrüßt.
"""
import importlib
import json
import os
import platform
import shutil
import ssl
import sys
import tempfile
import time
import traceback
from datetime import date
from pathlib import Path

WORK = Path(tempfile.gettempdir()) / "ordo-probe"
os.environ["STUDI_DATA_DIR"] = str(WORK / "data")  # vor dem ersten Import von studi_sync
(WORK / "data").mkdir(parents=True, exist_ok=True)

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"PROBE {'ok  ' if ok else 'FAIL'} {name}{' · ' + detail if detail else ''}", flush=True)


# 1. Umgebung
check("python", True, f"{sys.version.split()[0]} on {sys.platform} {getattr(platform, 'ios_ver', lambda: '')()}")
check("openssl", True, ssl.OPENSSL_VERSION)

# 2. Pakete laden
MODULES = [
    "aiohttp", "multidict", "yarl", "propcache", "frozenlist", "charset_normalizer", "bs4", "rich", "keyring",
    "certifi", "requests", "urllib3", "pypdf", "PFERD", "PFERD.crawl.ilias.kit_ilias_html", "PFERD.crawl.ilias",
    "studi_sync.common", "studi_sync.textfix", "studi_sync.sheets", "studi_sync.orga", "studi_sync.ilias",
    "studi_sync.deadlines", "studi_sync.calendars", "studi_sync.unimail", "studi_sync.learnmods", "studi_sync.sync",
]
for mod in MODULES:
    try:
        importlib.import_module(mod)
        check(f"import {mod}", True)
    except BaseException as e:  # noqa: BLE001
        check(f"import {mod}", False, f"{type(e).__name__}: {e}")

try:
    from multidict import _multidict  # noqa: F401
    native = "native"
except ImportError:
    native = "pure python"
check("multidict speedups", True, native)

# 3. Regeln: gleiche PDFs, gleiche Ergebnisse wie auf dem Mac
try:
    from studi_sync import orga, sheets

    here = Path(__file__).parent / "data"
    exp = json.loads((here / "expected.json").read_text(encoding="utf-8"))
    mtime = exp["mtime"]
    tmp = WORK / "pdfs"
    tmp.mkdir(parents=True, exist_ok=True)
    same, diff, t0 = 0, [], time.perf_counter()
    for c in exp["cases"]:
        p = tmp / c["file"]
        shutil.copyfile(here / c["file"], p)
        os.utime(p, (mtime, mtime))
        if c["kind"] == "orga":
            got = orga.analyze_file(p)
        else:
            got = sheets.extract(sheets._pdf_text(p), date.fromtimestamp(mtime))
        got = json.loads(json.dumps(got, default=str))
        if got == c["result"]:
            same += 1
        else:
            diff.append(c["file"])
    ms = (time.perf_counter() - t0) * 1000
    check("rules match Mac", not diff, f"{same}/{len(exp['cases'])} files identical, {ms:.0f} ms" + (f", different: {diff[:3]}" if diff else ""))
except BaseException as e:  # noqa: BLE001
    check("rules match Mac", False, f"{type(e).__name__}: {e}")
    traceback.print_exc()

# 4. Netz: öffentliche ILIAS-Anmeldeseite (requests wie ilias.py), dieselbe Seite mit aiohttp (wie PFERD), IMAP-Gruß
try:
    import requests
    from bs4 import BeautifulSoup
    from studi_sync.common import BASE_URL, CLIENT_ID, USER_AGENT

    t0 = time.perf_counter()
    r = requests.get(f"{BASE_URL}/login.php", params={"client_id": CLIENT_ID, "cmd": "force_login"},
                     headers={"User-Agent": USER_AGENT}, timeout=20)
    soup = BeautifulSoup(r.content, "html.parser")
    has_pw = soup.find("input", {"type": "password"}) is not None
    check("ILIAS login page (requests)", r.ok and has_pw,
          f"HTTP {r.status_code}, password field {'found' if has_pw else 'missing'}, {(time.perf_counter() - t0) * 1000:.0f} ms")
except BaseException as e:  # noqa: BLE001
    check("ILIAS login page (requests)", False, f"{type(e).__name__}: {e}")

try:
    import asyncio

    import aiohttp
    import certifi

    async def fetch() -> int:
        ctx = ssl.create_default_context(cafile=certifi.where())
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=ctx)) as s:
            async with s.get(f"{BASE_URL}/login.php?client_id={CLIENT_ID}&cmd=force_login") as resp:
                await resp.read()
                return resp.status

    status = asyncio.run(fetch())
    check("ILIAS login page (aiohttp)", status == 200, f"HTTP {status}")
except BaseException as e:  # noqa: BLE001
    check("ILIAS login page (aiohttp)", False, f"{type(e).__name__}: {e}")

try:
    import imaplib

    from studi_sync import unimail

    imap = imaplib.IMAP4_SSL(unimail.IMAP_HOST, 993, ssl_context=unimail._tls(), timeout=20)
    caps = imap.capabilities
    imap.logout()
    check("uni IMAP greeting (no login)", "IMAP4REV1" in caps, f"{len(caps)} capabilities")
except BaseException as e:  # noqa: BLE001
    check("uni IMAP greeting (no login)", False, f"{type(e).__name__}: {e}")

failed = [n for n, ok, _ in results if not ok]
print(f"PROBE RESULT {'ok' if not failed else 'fail'} · {len(results) - len(failed)}/{len(results)} checks passed", flush=True)
sys.exit(1 if failed else 0)
