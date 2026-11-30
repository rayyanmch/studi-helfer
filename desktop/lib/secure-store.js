// Sicherer Speicher für die Anmeldung beim Ordo-Konto (window.studi.secure, Typ SecureStoreApi in web/src/lib/desktop.ts).
// Eine Datei account.bin im Datenordner, verschlüsselt mit Electron safeStorage (Schlüssel im macOS-Schlüsselbund),
// darin eine Liste Schlüssel → Text. Nie im Klartext, nie in Logs. Gegenstück auf dem iPad: secureGet/secureSet/
// secureRemove in OrdoCorePlugin.swift (iOS-Schlüsselbund).

const { safeStorage } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const backend = require("./backend");

const FILE = path.join(backend.DATA_DIR, "account.bin");
const MAX_VALUE = 1024 * 1024;

const okKey = (k) => typeof k === "string" && k.length > 0 && k.length <= 200 && !["__proto__", "constructor", "prototype"].includes(k);

function readAll() {
  try {
    if (!fs.existsSync(FILE) || !safeStorage.isEncryptionAvailable()) return {};
    const map = JSON.parse(safeStorage.decryptString(fs.readFileSync(FILE)));
    return map && typeof map === "object" && !Array.isArray(map) ? map : {};
  } catch {
    return {}; // unlesbar (z. B. anderer Schlüssel): wie abgemeldet
  }
}

function writeAll(map) {
  if (!Object.keys(map).length) {
    fs.rmSync(FILE, { force: true });
    return;
  }
  if (!safeStorage.isEncryptionAvailable()) throw new Error("The Keychain is not available, so the login cannot be stored safely.");
  fs.mkdirSync(path.dirname(FILE), { recursive: true });
  const tmp = `${FILE}.tmp`;
  fs.writeFileSync(tmp, safeStorage.encryptString(JSON.stringify(map)), { mode: 0o600 });
  fs.renameSync(tmp, FILE);
}

function get(key) {
  if (!okKey(key)) return null;
  const map = readAll();
  return Object.hasOwn(map, key) && typeof map[key] === "string" ? map[key] : null;
}

function set(key, value) {
  if (!okKey(key) || typeof value !== "string" || value.length > MAX_VALUE) throw new Error("Invalid value.");
  const map = readAll();
  map[key] = value;
  writeAll(map);
}

function remove(key) {
  if (!okKey(key)) return;
  const map = readAll();
  if (!Object.hasOwn(map, key)) return;
  delete map[key];
  writeAll(map);
}

function register(handle) {
  handle("studi:secure:get", (key) => get(key));
  handle("studi:secure:set", (key, value) => set(key, value));
  handle("studi:secure:remove", (key) => remove(key));
}

module.exports = { register };
