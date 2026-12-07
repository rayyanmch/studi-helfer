// Brücke zwischen Oberfläche und Hintergrundteil. Stellt window.studi bereit.
// Typen und Beschreibung: web/src/lib/desktop.ts. Hier nichts anderes freigeben.

const { contextBridge, ipcRenderer } = require("electron");

const call =
  (channel) =>
  (...args) =>
    ipcRenderer.invoke(channel, ...args);

contextBridge.exposeInMainWorld("studi", {
  isDesktop: true,
  getStatus: call("studi:getStatus"),
  login: call("studi:login"),
  logout: call("studi:logout"),
  listCourses: call("studi:listCourses"),
  saveSetup: call("studi:saveSetup"),
  moodleCheck: call("studi:moodleCheck"),
  moodleLogin: call("studi:moodleLogin"),
  moodleSsoLogin: call("studi:moodleSsoLogin"),
  moodleCourses: call("studi:moodleCourses"),
  moodleLogout: call("studi:moodleLogout"),
  moodleEnable: call("studi:moodleEnable"),
  chooseFolder: call("studi:chooseFolder"),
  startSync: call("studi:startSync"),
  cancelSync: call("studi:cancelSync"),
  getSyncState: call("studi:getSyncState"),
  getRuns: call("studi:getRuns"),
  getFiles: call("studi:getFiles"),
  openFile: call("studi:openFile"),
  readPdf: call("studi:readPdf"),
  revealFile: call("studi:revealFile"),
  setSchedule: call("studi:setSchedule"),
  getDeadlines: call("studi:getDeadlines"),
  refreshDeadlines: call("studi:refreshDeadlines"),
  getDoneDeadlines: call("studi:getDoneDeadlines"),
  setDeadlineDone: call("studi:setDeadlineDone"),
  refreshAiDeadlines: call("studi:refreshAiDeadlines"),
  renameModule: call("studi:renameModule"),
  setModuleColor: call("studi:setModuleColor"),
  setSlotChoice: call("studi:setSlotChoice"),
  getCustomEvents: call("studi:getCustomEvents"),
  saveCustomEvent: call("studi:saveCustomEvent"),
  deleteCustomEvent: call("studi:deleteCustomEvent"),
  setEventHidden: call("studi:setEventHidden"),
  mensaThumb: call("studi:mensaThumb"),
  markSeen: call("studi:markSeen"),
  setNotifications: call("studi:setNotifications"),
  setLaunchAtLogin: call("studi:setLaunchAtLogin"),
  getCalendars: call("studi:getCalendars"),
  addCalendar: call("studi:addCalendar"),
  removeCalendar: call("studi:removeCalendar"),
  openIlias: call("studi:openIlias"),
  notifyMail: call("studi:notifyMail"),
  onCommand(callback) {
    const listener = (_event, cmd) => callback(cmd);
    ipcRenderer.on("studi:command", listener);
    return () => ipcRenderer.removeListener("studi:command", listener);
  },
  // Update-Knopf (desktop/lib/updater.js, Typen in web/src/lib/updates.ts)
  updates: {
    getState: call("studi:getUpdateState"),
    check: call("studi:checkForUpdate"),
    install: call("studi:installUpdate"),
    setChannel: call("studi:setUpdateChannel"),
    onState(callback) {
      const listener = (_event, state) => callback(state);
      ipcRenderer.on("studi:updateState", listener);
      return () => ipcRenderer.removeListener("studi:updateState", listener);
    },
  },
  // Google-Konto (desktop/lib/google.js, Typen in web/src/lib/google.ts)
  google: {
    status: call("studi:google:status"),
    connect: call("studi:google:connect"),
    disconnect: call("studi:google:disconnect"),
    events: call("studi:google:events"),
    mails: call("studi:google:mails"),
    modify: call("studi:google:modify"),
    send: call("studi:google:send"),
  },
  // Uni-Postfach mit dem ILIAS-Login (desktop/lib/unimail.js, Typen in web/src/lib/google.ts)
  unimail: {
    status: call("studi:unimail:status"),
    connect: call("studi:unimail:connect"),
    disconnect: call("studi:unimail:disconnect"),
    mails: call("studi:unimail:mails"),
    modify: call("studi:unimail:modify"),
    send: call("studi:unimail:send"),
  },
  // Lernbereich (desktop/lib/study.js, Typen in web/src/lib/study.ts)
  study: {
    status: call("studi:study:status"),
    get: call("studi:study:get"),
    analyze: call("studi:study:analyze"),
    cancel: call("studi:study:cancel"),
    review: call("studi:study:review"),
    resetCards: call("studi:study:resetCards"),
    sheets: call("studi:study:sheets"),
    createSheet: call("studi:study:createSheet"),
    deleteSheet: call("studi:study:deleteSheet"),
    openSheet: call("studi:study:openSheet"),
    sheetState: call("studi:study:sheetState"),
    weekTitles: call("studi:study:weekTitles"),
    glossary: call("studi:study:glossary"),
    saveGlossary: call("studi:study:saveGlossary"),
    suspend: call("studi:study:suspend"),
    exportAnki: call("studi:study:exportAnki"),
    onState(callback) {
      const listener = (_event, state) => callback(state);
      ipcRenderer.on("studi:study:state", listener);
      return () => ipcRenderer.removeListener("studi:study:state", listener);
    },
  },
  // Graph-Ansicht: Volltext und Themenwörter der PDFs (desktop/lib/graph.js), ohne KI
  graph: {
    topics: call("studi:graph:topics"),
    index: call("studi:graph:index"),
    build: call("studi:graph:build"),
    progress: call("studi:graph:progress"),
    onProgress(callback) {
      const listener = (_event, p) => callback(p);
      ipcRenderer.on("studi:graph:progress", listener);
      return () => ipcRenderer.removeListener("studi:graph:progress", listener);
    },
    onChanged(callback) {
      const listener = () => callback();
      ipcRenderer.on("studi:graph:changed", listener);
      return () => ipcRenderer.removeListener("studi:graph:changed", listener);
    },
  },
  // Abgleich zwischen Geräten (desktop/lib/sync-files.js, Vertrag docs/sync.md)
  sync: {
    stamps: call("studi:sync:stamps"),
    read: call("studi:sync:read"),
    patch: call("studi:sync:patch"),
    blobInfo: call("studi:sync:blobInfo"),
    blobUpload: call("studi:sync:blobUpload"),
    blobDownload: call("studi:sync:blobDownload"),
  },
  // Anmeldung beim Ordo-Konto (desktop/lib/secure-store.js, safeStorage-verschlüsselt)
  secure: {
    get: call("studi:secure:get"),
    set: call("studi:secure:set"),
    remove: call("studi:secure:remove"),
  },
  // Newsletter abbestellen (desktop/lib/mailtools.js)
  mailtools: {
    unsubscribe: call("studi:mail:unsubscribe"),
    saveAttachment: call("studi:mail:saveAttachment"),
  },
  // Uni-VPN-Assistent (desktop/lib/vpn.js)
  vpn: {
    status: call("studi:vpn:status"),
    open: call("studi:vpn:open"),
    connect: call("studi:vpn:connect"),
    cancel: call("studi:vpn:cancel"),
    allow: call("studi:vpn:allow"),
    inspect: call("studi:vpn:inspect"), // nur Entwicklung
    disconnect: call("studi:vpn:disconnect"),
    front: call("studi:vpn:front"),
    guide: call("studi:vpn:guide"),
    settings: call("studi:vpn:settings"),
  },
  onDeadlinesChanged(callback) {
    const listener = () => callback();
    ipcRenderer.on("studi:deadlinesChanged", listener);
    return () => ipcRenderer.removeListener("studi:deadlinesChanged", listener);
  },
  onSyncState(callback) {
    const listener = (_event, state) => callback(state);
    ipcRenderer.on("studi:syncState", listener);
    return () => ipcRenderer.removeListener("studi:syncState", listener);
  },
  // Neue Dateien ohne Sync (z. B. PDFs der Selbstlerneinheiten, die die App selbst druckt)
  onFilesChanged(callback) {
    const listener = () => callback();
    ipcRenderer.on("studi:filesChanged", listener);
    return () => ipcRenderer.removeListener("studi:filesChanged", listener);
  },
});
