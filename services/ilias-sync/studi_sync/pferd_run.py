"""PFERD mit den nötigen Korrekturen für ILIAS Köln starten.

Die Korrekturen stammen aus Rayyans ~/ilias-sync/patch-pferd.py (getestet mit PFERD 3.10.1).
Statt die installierten Dateien umzuschreiben, werden sie zur Laufzeit eingesetzt. So funktioniert
es auch im fertig gepackten Programm, und ein PFERD-Update überschreibt nichts.

1. ILIAS unter einem Unterpfad (…/ilias): urljoin(base_url, "/login.php") verwirft "/ilias".
2. links = ignore: Link-Ziele gar nicht erst auflösen, das schlägt in Köln fehl
   ("resolve_link_target failed") und bricht den ganzen Kurs ab.
3. Nie interaktiv nach Kennung/Passwort fragen.
4. Alte Version sichern, bevor PFERD eine geänderte Datei überschreibt (on_conflict = no-delete).
5. Lernmodule (Selbststudium-Seiten) nicht Seite für Seite laden (PFERD ruft sonst jede Seite einzeln ab und
   speichert HTML, das die App verwirft; bei BWL über zwei Minuten pro Sync), sondern nur melden:
   "STUDI-LM<Tab>Pfad<Tab>URL". sync.py holt sie danach als Druckansicht (learnmods.py).

Zwei Wege, PFERD zu starten:
- run(): als eigener Prozess (`studi-sync pferd-run`, Mac). Ausgabe über stdout, Abbrechen per SIGTERM.
- InProcessRun: im selben Prozess in einem eigenen Thread mit eigener asyncio-Schleife (iOS kennt keine
  Unterprozesse; auf dem Mac zum Testen mit ORDO_INPROCESS=1). Dieselben Zeilen kommen über einen Rückruf,
  Abbrechen per Task-Cancel.
"""

import asyncio
import shutil
import sys
import threading
from datetime import datetime
from pathlib import PurePath
from typing import Any, Callable, Optional
from urllib.parse import urljoin as _urljoin

from .common import BASE_URL, VERSIONS

_ROOT_RELATIVE = {"/login.php", "/ilias.php?baseClass=ilDashboardGUI&cmd=show"}


def _print_line(text: str) -> None:
    print(text, flush=True)


# Zeilen „STUDI-…“ an sync.py: als Unterprozess über stdout, im selben Prozess über die Warteschlange (InProcessRun).
_emit_line: Callable[[str], None] = _print_line
_patched = False
_patch_lock = threading.Lock()


def _fixed_urljoin(base: Any, url: Any, *args: Any, **kwargs: Any) -> Any:
    if isinstance(base, str) and base.rstrip("/") == BASE_URL:
        base = BASE_URL + "/"
        if url in _ROOT_RELATIVE:
            url = url[1:]
    return _urljoin(base, url, *args, **kwargs)


def install_patches() -> None:
    """Korrekturen einsetzen. Im selben Prozess laufen mehrere Abrufe nacheinander: nur einmal einsetzen,
    sonst würden sich die Hüllen stapeln (z. B. alte Fassung doppelt sichern)."""
    global _patched
    with _patch_lock:
        if not _patched:
            _install_patches()
            _patched = True


def _install_patches() -> None:
    import PFERD.crawl.ilias.ilias_web_crawler as crawler_mod
    import PFERD.crawl.ilias.kit_ilias_html as html_mod
    from PFERD.logging import log

    crawler_mod.urljoin = _fixed_urljoin  # type: ignore[attr-defined]
    html_mod.urljoin = _fixed_urljoin  # type: ignore[attr-defined]

    cls = crawler_mod.IliasWebCrawler
    original = cls._handle_link

    async def _handle_link(self: Any, element: Any, element_path: Any) -> Any:
        if not self._links.extension():
            log.explain("Answer: No (links = ignore)")
            return None
        return await original(self, element, element_path)

    cls._handle_link = _handle_link  # type: ignore[method-assign]

    # 3. Nie nach Kennung/Passwort fragen: Ohne Terminal würde PFERD sonst ewig warten.
    #    Fehlt das Passwort im Schlüsselbund oder ist es falsch, bricht der Kurs mit AuthError ab,
    #    und sync.py meldet "Anmeldung abgelaufen".
    import PFERD.auth.keyring as keyring_mod
    from PFERD.auth.authenticator import AuthError

    async def _no_prompt(*_args: Any, **_kwargs: Any) -> str:
        raise AuthError("Login failed: password missing from the Keychain or wrong")

    keyring_mod.agetpass = _no_prompt  # type: ignore[attr-defined]
    keyring_mod.ainput = _no_prompt  # type: ignore[attr-defined]

    # 4. Vor dem Überschreiben die bisherige Datei nach <App-Daten>/versions/<Kursordner>/… kopieren
    #    (Grundlage für „geändert“ + KI-Unterschied, und eigene Notizen im PDF gehen nicht verloren).
    #    Klappt das Sichern nicht, bleibt die lokale Datei wie sie ist.
    import PFERD.output_dir as output_mod

    out_cls = output_mod.OutputDirectory
    original_lfrf = out_cls._conflict_lfrf

    async def _conflict_lfrf(self: Any, on_conflict: Any, path: PurePath) -> bool:
        replace = await original_lfrf(self, on_conflict, path)
        if not replace:
            return False
        try:
            local = self.resolve(path)
            if local.is_file():
                rel = PurePath(path)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                dest = VERSIONS / self._root.name / rel.parent / f"{rel.stem}@{stamp}{rel.suffix}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(local, dest)
                _emit_line(f"STUDI-VERSION\t{rel.as_posix()}\t{dest}")
            return True
        except Exception as e:  # noqa: BLE001
            _emit_line(f"STUDI-VERSION-FAILED\t{path}\t{type(e).__name__}")
            return False

    out_cls._conflict_lfrf = _conflict_lfrf  # type: ignore[method-assign]

    async def _skip_learning_module(self: Any, element: Any, element_path: Any) -> None:
        from PFERD.utils import fmt_path

        log.status("[bold bright_black]", "Ignored", fmt_path(element_path), "[bright_black](learning module pages)")
        target = self._transformer.transform(element_path)
        if target is not None and "\t" not in str(target) and "\n" not in str(target):
            _emit_line(f"STUDI-LM\t{PurePath(target).as_posix()}\t{element.url}")
        return None

    cls._handle_learning_module = _skip_learning_module  # type: ignore[method-assign]


def run(config_path: str) -> None:
    install_patches()
    from PFERD.__main__ import main

    sys.argv = ["pferd", "--config", config_path]
    main()


# ------------------------------------------------------------------ im selben Prozess (iOS)


class _LineSink:
    """Datei-Ersatz für rich: sammelt Text und gibt ihn zeilenweise weiter, wie stdout des Unterprozesses."""

    encoding = "utf-8"

    def __init__(self, out: Callable[[str], None]):
        self._out = out
        self._buf = ""
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:  # Reihenfolge bleibt, auch wenn „STUDI-…“-Zeilen aus einem anderen Aufruf kommen
            self._buf += text
            *lines, self._buf = self._buf.split("\n")
            for line in lines:
                self._out(line)
        return len(text)

    def line(self, text: str) -> None:
        self.write(text + "\n")

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False

    def close(self) -> None:
        with self._lock:
            rest, self._buf = self._buf, ""
            if rest:
                self._out(rest)


def _use_sink(log: Any, sink: _LineSink) -> None:
    """PFERDs Log (ein Objekt für den ganzen Prozess) frisch aufsetzen und in die Senke schreiben lassen.
    Frisch, weil asyncio.Lock & Co. an die Schleife des vorigen Laufs gebunden wären. Kein Terminal: rich zeigt
    keine Fortschrittsbalken und leitet sys.stdout nicht um (wichtig, das gälte sonst für alle Threads)."""
    from rich.console import Console
    from rich.live import Live

    log.__init__()
    log.console = Console(file=sink, width=1000, height=25, highlight=False, force_terminal=False,
                          force_interactive=False, color_system=None, soft_wrap=True)
    log._live = Live(console=log.console, transient=True, auto_refresh=False)
    log._update_live()


class InProcessRun:
    """PFERD im selben Prozess: eigener Thread mit eigener asyncio-Schleife.

    out(zeile) bekommt dieselben Zeilen, die run() als Unterprozess auf stdout schreibt, am Ende out(None).
    cancel() darf aus jedem Thread kommen und beendet PFERD kooperativ (Task-Cancel statt SIGTERM). Danach druckt
    PFERD noch den Bericht der bisher fertigen Dateien; exit_code ist dann -15 wie beim Beenden per SIGTERM.
    Es darf immer nur ein Lauf je Prozess aktiv sein (PFERDs Log gibt es nur einmal); dafür sorgt die Sperre in sync.py.
    """

    def __init__(self, config_path: str, out: Callable[[Optional[str]], None]):
        self._config = config_path
        self._out = out
        self._lock = threading.Lock()
        self._cancel = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._task: Optional[asyncio.Task[Any]] = None
        self.exit_code: Optional[int] = None
        self._thread = threading.Thread(target=self._main, name="ordo-pferd", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        self._thread.join(timeout)

    def cancel(self) -> None:
        with self._lock:
            self._cancel = True
            loop, task = self._loop, self._task
        if loop is not None and task is not None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # Schleife ist schon zu, PFERD ist fertig

    async def _guarded(self, coro: Any) -> Any:
        with self._lock:
            if self._cancel:  # schon vor dem Start abgebrochen
                coro.close()
                raise asyncio.CancelledError
            self._loop = asyncio.get_running_loop()
            self._task = asyncio.current_task()
        try:
            return await coro
        finally:
            with self._lock:
                self._loop = self._task = None

    def _main(self) -> None:
        global _emit_line
        sink = _LineSink(self._out)
        previous = _emit_line
        _emit_line = sink.line
        try:
            self.exit_code = self._run(sink)
        except BaseException as e:  # noqa: BLE001 – Fehler als Zeile, die sync.py als Problem erkennt
            sink.line(f"Error An unexpected exception occurred: {type(e).__name__}: {e}")
            self.exit_code = 1
        finally:
            _emit_line = previous
            sink.close()
            self._out(None)

    def _run(self, sink: _LineSink) -> int:
        """Wie PFERD.__main__.main(), aber ohne sys.argv/sys.exit und mit abbrechbarer Schleife."""
        install_patches()
        from PFERD.__main__ import configure_logging_from_args, configure_logging_from_config, load_config
        from PFERD.auth import AuthLoadError
        from PFERD.cli import PARSER
        from PFERD.config import ConfigOptionError
        from PFERD.logging import log
        from PFERD.pferd import Pferd, PferdLoadError
        from PFERD.transformer import RuleParseError

        _use_sink(log, sink)
        try:
            try:
                args = PARSER.parse_args(["--config", self._config])
                configure_logging_from_args(args)
                config = load_config(args)  # beendet bei Fehlern mit sys.exit(1)
                configure_logging_from_config(args, config)
            except SystemExit as e:
                return e.code if isinstance(e.code, int) else 1
            try:
                pferd = Pferd(config, args.crawler, args.skip)
            except PferdLoadError as e:
                log.unlock()
                log.error(str(e))
                return 1
            try:
                asyncio.run(self._guarded(pferd.run(args.debug_transforms)))
            except (ConfigOptionError, AuthLoadError) as e:
                log.unlock()
                log.error(str(e))
                return 1
            except RuleParseError as e:
                log.unlock()
                e.pretty_print()
                return 1
            except asyncio.CancelledError:
                log.unlock()
                pferd.print_report()  # fertige Dateien zählen (wie live gemeldet), nichts wird gelöscht
                return -15
            except Exception:  # noqa: BLE001
                log.unlock()
                log.unexpected_exception()
                pferd.print_report()
                return 1
            pferd.print_report()
            return 1 if pferd.failed else 0
        finally:
            log.__init__()  # Log wieder auf stdout, die Senke ist gleich zu
