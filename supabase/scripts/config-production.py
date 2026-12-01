#!/usr/bin/env python3
"""
Konfiguration ins echte Projekt übertragen, ohne die lokalen Testwerte.

supabase/config.jsonc ist auf das lokale Supabase ausgelegt (E-Mails im Sekundentakt für Tests,
Pooler-Grenzen des lokalen Stacks, Vector-Speicher an). Dieses Skript baut daraus eine Fassung für
das echte Projekt (Überschreibungen in PRODUCTION unten) in einem Temp-Ordner und ruft dort
`supabase config diff` bzw. `supabase config push` auf.

  python3 supabase/scripts/config-production.py          # nur Unterschiede zeigen
  python3 supabase/scripts/config-production.py --push   # übertragen (fragt nicht nach)
  --no-templates   Mail-Vorlagen weglassen (Supabase erlaubt sie im Free-Tarif erst mit eigenem SMTP)
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Werte, die im echten Projekt anders sein müssen als lokal. Alles andere kommt aus config.jsonc.
PRODUCTION = {
    "auth": {
        "email": {
            "max_frequency": "1m0s",  # höchstens eine Code-Mail pro Minute und Adresse (lokal 1 s für Tests)
            "enable_confirmations": True,  # Adresse gilt erst nach dem Code als bestätigt (Standard bei Supabase)
        },
        "sms": {"enable_confirmations": True},
        "mfa": {"totp": {"enroll_enabled": True, "verify_enabled": True}},  # Supabase-Standard, nicht genutzt
    },
    "db": {"pooler": {"default_pool_size": 15, "max_client_conn": 200}},  # Grenzen des Tarifs, nicht lokal
    "storage": {"vector": {"enabled": False}},  # nicht genutzt
}


def strip_jsonc(text: str) -> str:
    """Kommentare und Kommas vor } oder ] entfernen, Texte in Anführungszeichen unberührt lassen."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\":
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            i = text.index("*/", i) + 2
            continue
        else:
            out.append(c)
        i += 1
    s = "".join(out)
    # Kommas vor schließenden Klammern (JSONC erlaubt sie)
    res, in_str, j = [], False, 0
    while j < len(s):
        c = s[j]
        if in_str:
            res.append(c)
            if c == "\\":
                res.append(s[j + 1])
                j += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            res.append(c)
        elif c == ",":
            k = j + 1
            while k < len(s) and s[k] in " \t\r\n":
                k += 1
            if k < len(s) and s[k] in "}]":
                j += 1
                continue
            res.append(c)
        else:
            res.append(c)
        j += 1
    return "".join(res)


def merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            merge(base[k], v)
        else:
            base[k] = v
    return base


def main() -> int:
    push = "--push" in sys.argv
    cfg = json.loads(strip_jsonc((REPO / "supabase/config.jsonc").read_text(encoding="utf-8")))
    merge(cfg, PRODUCTION)
    if "--no-templates" in sys.argv:
        cfg["auth"]["email"].pop("template", None)
    with tempfile.TemporaryDirectory(prefix="ordo-config-") as tmp:
        work = Path(tmp)
        (work / "supabase").mkdir()
        (work / "supabase/config.jsonc").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        shutil.copytree(REPO / "supabase/templates", work / "supabase/templates")
        if (REPO / "supabase/.temp").exists():  # Verknüpfung mit dem Projekt (supabase link)
            shutil.copytree(REPO / "supabase/.temp", work / "supabase/.temp")
        cmd = ["supabase", "config", "push", "--yes"] if push else ["supabase", "config", "diff"]
        return subprocess.call(cmd + ["--workdir", str(work)])


if __name__ == "__main__":
    sys.exit(main())
