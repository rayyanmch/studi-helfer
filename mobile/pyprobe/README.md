# Python-Helfer auf dem iPad (Prüfstand)

Prüft, ob der Python-Helfer aus `services/ilias-sync` (studi_sync + PFERD) eingebettet in einer iOS-App läuft. Dafür nimmt er CPythons offizielles iOS-Testbed mit dem Python-Paket von BeeWare (Python-Apple-support).

```bash
bash mobile/pyprobe/run.sh                      # iPad Air 11-inch (M4)
bash mobile/pyprobe/run.sh "iPhone 17"          # anderes Gerät
```

**Was geprüft wird** (`ordo_probe/__main__.py`):
- Python startet, OpenSSL ist da.
- Alle Pakete laden: PFERD, aiohttp, BeautifulSoup, pypdf, requests, rich, keyring und alle `studi_sync`-Module.
- Die Regeln für Stundenplan und Fristen liefern auf dem iPad dieselben Ergebnisse wie auf dem Mac. `gen.py` erzeugt dazu aus `eval/cases/synthetic` 124 Test-PDFs und rechnet sie auf dem Mac vor.
- Die ILIAS-Anmeldeseite lädt, einmal über requests (wie `ilias.py`) und einmal über aiohttp (wie PFERD).
- Der Uni-IMAP-Server antwortet.

**Kein Login:** Es wird kein Passwort benutzt.

**Ergebnis 2026-11-30** (iPadOS 27.2, Simulator, Python 3.14.10): 33/33 bestanden, die Regeln liefern 124/124 Ergebnisse gleich wie auf dem Mac (359 ms). aiohttp, multidict und charset-normalizer gibt es auf PyPI fertig für iOS, alle anderen Pakete sind reines Python. Die Test-App ist 129 MB groß (Debug, volle Standardbibliothek: python 53 MB, Pakete 30 MB, Frameworks 32 MB). Das lässt sich noch verkleinern.

**Noch nicht geprüft:** echtes Gerät, Login und Abruf mit PFERD bis zur Datei, Passwort aus dem iOS-Schlüsselbund, Laufzeit im Hintergrund.
