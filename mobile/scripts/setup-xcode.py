"""Richtet das Xcode-Projekt aus der Capacitor-Vorlage für Ordo ein (mehrfach ausführbar).

- eigene Quellen (eingebettetes Python, Plugin OrdoCore) ins Ziel „App“
- Python.xcframework verlinken und einbetten
- Build-Schritt „Install Python“: App-Code (studi_sync, Ordner ordo_app; „app“ kollidiert ohne Groß-/Kleinschreibung mit dem Programm „App“), passende Pakete und Standardbibliothek ins App-Paket
- Einstellungen: Bridging-Header, Skript-Sandbox aus (der Schritt schreibt ins App-Paket)

Aufruf (Werkzeug-venv mit `pbxproj`, siehe mobile/README.md):
  mobile/.cache/tools/bin/python mobile/scripts/setup-xcode.py
"""

from pathlib import Path

from pbxproj import XcodeProject
from pbxproj.pbxextensions import FileOptions
from pbxproj.pbxextensions.ProjectFiles import ProjectFiles


def _filter_targets_without_path(self, path, target_name):
    """Wie in pbxproj 4.2.1, überspringt aber Swift-Paket-Einträge ohne fileRef (Capacitor-Vorlage)."""
    potential_targets = self.objects.get_targets(target_name)
    for target in potential_targets.copy():
        for build_phase_id in target.buildPhases:
            for build_file_id in self.get_object(build_phase_id).files:
                build_file = self.get_object(build_file_id)
                if build_file is None or "fileRef" not in build_file:
                    continue
                file_ref = self.get_object(build_file.fileRef)
                if file_ref is not None and "path" in file_ref and target in potential_targets \
                        and ProjectFiles._path_leaf(path) == ProjectFiles._path_leaf(file_ref.path):
                    potential_targets.remove(target)
    return [target.name for target in potential_targets]


ProjectFiles._filter_targets_without_path = _filter_targets_without_path

APP_DIR = Path(__file__).resolve().parent.parent / "ios" / "App"
PROJECT = APP_DIR / "App.xcodeproj" / "project.pbxproj"
TARGET = "App"
SCRIPT_NAME = "Install Python"

SOURCES = ["OrdoPython.m", "OrdoCorePlugin.swift", "OrdoViewController.swift", "OrdoBackground.swift"]
HEADERS = ["OrdoPython.h", "App-Bridging-Header.h"]
RESOURCES = ["PrivacyInfo.xcprivacy"]

# Läuft bei jedem Build. PROJECT_DIR = mobile/ios/App, Helfer liegt in services/ilias-sync.
INSTALL_SCRIPT = r"""set -e
HELPER="$PROJECT_DIR/../../../services/ilias-sync/studi_sync"
PACKAGES="$PROJECT_DIR/python/app_packages.$PLATFORM_NAME"
if [ ! -d "$PROJECT_DIR/Python.xcframework" ] || [ ! -d "$PACKAGES" ]; then
  echo "error: Python fehlt. Zuerst: bash mobile/scripts/python-deps.sh"
  exit 1
fi
mkdir -p "$CODESIGNING_FOLDER_PATH/ordo_app" "$CODESIGNING_FOLDER_PATH/app_packages"
rsync -a --delete --exclude __pycache__ --exclude '*.pyc' "$HELPER" "$CODESIGNING_FOLDER_PATH/ordo_app/"
rsync -a --delete --exclude __pycache__ "$PACKAGES/" "$CODESIGNING_FOLDER_PATH/app_packages/"
source "$PROJECT_DIR/Python.xcframework/build/utils.sh"
# Wie install_python aus utils.sh, aber vor dem Umwandeln in Frameworks Unnötiges entfernen
# (CPython-Tests, IDLE, pip-Installer, Tk, Test-Module): spart rund 45 MB
install_stdlib Python.xcframework
PYLIB="$CODESIGNING_FOLDER_PATH/python/lib"
PYVER=$(ls -1 "$PYLIB" | grep -E "^python3\.[0-9]+$")
for junk in test idlelib ensurepip pydoc_data tkinter turtledemo turtle.py __phello__; do rm -rf "$PYLIB/$PYVER/$junk"; done
find "$PYLIB/$PYVER/lib-dynload" "$CODESIGNING_FOLDER_PATH/app_packages" -name "*.so" \
  \( -name "_test*" -o -name "_ctypes_test*" -o -name "_xxtestfuzz*" -o -name "xxlimited*" -o -name "xxsubtype*" \) -delete
process_dylibs Python.xcframework "python/lib/$PYVER/lib-dynload"
process_dylibs Python.xcframework ordo_app
process_dylibs Python.xcframework app_packages
"""


def main() -> None:
    project = XcodeProject.load(str(PROJECT))
    group = project.get_groups_by_name("App")[0]

    for name in SOURCES:
        if (APP_DIR / "App" / name).exists():
            project.add_file(name, parent=group, tree="<group>", target_name=TARGET, force=False)
    for name in RESOURCES:  # landet über „Copy Bundle Resources“ im App-Paket
        project.add_file(name, parent=group, tree="<group>", target_name=TARGET, force=False)
    for name in HEADERS:  # nur im Projekt sichtbar, kein Build-Schritt
        project.add_file(name, parent=group, tree="<group>", force=False,
                         file_options=FileOptions(create_build_files=False))

    project.add_file(
        "Python.xcframework",
        tree="SOURCE_ROOT",
        target_name=TARGET,
        force=False,
        file_options=FileOptions(embed_framework=True, code_sign_on_copy=True),
    )

    project.set_flags("SWIFT_OBJC_BRIDGING_HEADER", "App/App-Bridging-Header.h", target_name=TARGET)
    project.set_flags("ENABLE_USER_SCRIPT_SANDBOXING", "NO", target_name=TARGET)
    # Version 1 nur fürs iPad (Oberfläche ist für große Bildschirme gebaut; iPhone-Begleiter kommt später)
    project.set_flags("TARGETED_DEVICE_FAMILY", "2", target_name=TARGET)

    target = project.get_target_by_name(TARGET)
    phases = [project.objects[p] for p in target.buildPhases]
    script = next((p for p in phases if getattr(p, "name", None) == SCRIPT_NAME), None)
    if script is None:
        project.add_run_script(INSTALL_SCRIPT, target_name=TARGET, insert_before_compile=False)
        target = project.get_target_by_name(TARGET)
        script = next(project.objects[p] for p in target.buildPhases
                      if project.objects[p].isa == "PBXShellScriptBuildPhase" and getattr(project.objects[p], "name", None) in (None, SCRIPT_NAME))
        script.name = SCRIPT_NAME
    else:
        script.shellScript = INSTALL_SCRIPT
    script.alwaysOutOfDate = 1

    # Reihenfolge wie im Testbed: … Resources → Install Python → Embed Frameworks
    order = list(target.buildPhases)
    script_id = script.get_id()
    order.remove(script_id)
    embed = next((i for i, p in enumerate(order) if project.objects[p].isa == "PBXCopyFilesBuildPhase"), len(order))
    order.insert(embed, script_id)
    target.buildPhases.clear()
    for p in order:
        target.buildPhases.append(p)

    project.save()
    print("Xcode-Projekt eingerichtet:", [getattr(project.objects[p], "name", project.objects[p].isa) for p in target.buildPhases])


if __name__ == "__main__":
    main()
