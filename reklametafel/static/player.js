// Player der Reklametafel: zeigt die Elemente der Playlist nacheinander.
// /player läuft im Vollbild-Browser auf dem Pi. /tafel ist dieselbe Anzeige
// für beliebige andere Browser im Netz: ohne IP-Einblendung, ohne
// Bildschirm-Zeitplan, Vollbild per Klick oder Taste F.
(function () {
  "use strict";

  const POLL_MS = 5000;           // wie oft nach Änderungen gefragt wird
  const IP_BADGE_MS = 30000;      // wie lange die IP nach dem Start sichtbar ist

  const layers = [document.getElementById("slideA"), document.getElementById("slideB")];
  const empty = document.getElementById("empty");
  const badge = document.getElementById("ipbadge");
  const blackout = document.getElementById("blackout");
  const REMOTE = location.pathname.replace(/\/+$/, "") === "/tafel";

  let items = [];
  let version = -1;
  let index = -1;
  let front = 0;
  let timer = null;
  let currentId = null;

  async function fetchJson(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    return res.json();
  }

  async function showInfo() {
    try {
      const info = await fetchJson("/api/info");
      const text = info.url || "IP-Adresse nicht gefunden (WLAN prüfen)";
      document.querySelectorAll(".url").forEach((el) => (el.textContent = text));
    } catch (e) { /* Server noch nicht bereit, nächster Versuch beim Poll */ }
  }

  function preload(url) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(true);
      img.onerror = () => resolve(false);
      img.src = url;
    });
  }

  function setEmpty(isEmpty) {
    empty.classList.toggle("visible", isEmpty);
    if (isEmpty) layers.forEach((l) => l.classList.remove("visible"));
  }

  async function next() {
    clearTimeout(timer);
    if (items.length === 0) {
      currentId = null;
      setEmpty(true);
      return;
    }
    setEmpty(false);
    index = (index + 1) % items.length;
    const item = items[index];

    const ok = await preload(item.url);
    if (!ok) {
      // Defekte Datei überspringen, kurz warten, damit keine Endlosschleife entsteht.
      timer = setTimeout(next, 1000);
      return;
    }

    if (item.id !== currentId || items.length > 1) {
      const back = 1 - front;
      layers[back].src = item.url;
      layers[back].classList.add("visible");
      layers[front].classList.remove("visible");
      front = back;
    }
    currentId = item.id;
    timer = setTimeout(next, Math.max(1, item.duration) * 1000);
  }

  async function poll() {
    try {
      const data = await fetchJson("/api/playlist");
      // Bildschirm laut Zeitplan aus: Schwarz zeigen (auch als Rückfallebene,
      // falls Monitor/TV sich nicht abschalten lässt).
      blackout.classList.toggle("visible", !REMOTE && data.screen === "off");
      if (data.version !== version) {
        const wasEmpty = items.length === 0;
        const currentStillThere = data.items.some((i) => i.id === currentId);
        version = data.version;
        items = data.items;
        // Position des aktuellen Elements in der neuen Liste übernehmen.
        index = items.findIndex((i) => i.id === currentId);
        if (wasEmpty || !currentStillThere) {
          next();
        }
      }
    } catch (e) {
      // Server kurz nicht erreichbar: einfach mit der bekannten Liste weiterlaufen.
    }
  }

  if (REMOTE) {
    document.getElementById("empty").querySelector(".hint").hidden = true;
    setupRemote();
  } else {
    showInfo();
    badge.classList.add("visible");
    setTimeout(() => badge.classList.remove("visible"), IP_BADGE_MS);
    setInterval(showInfo, 60000);
  }

  poll();
  setInterval(poll, POLL_MS);

  // ---------- /tafel in anderen Browsern ----------

  function setupRemote() {
    document.title = "Reklametafel";
    const hint = document.getElementById("fshint");
    hint.hidden = false;
    setTimeout(() => hint.classList.add("fade"), 4000);

    const toggleFullscreen = () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {});
    };
    document.addEventListener("click", toggleFullscreen);
    document.addEventListener("keydown", (e) => { if (e.key === "f" || e.key === "F") toggleFullscreen(); });

    // Mauszeiger nur kurz nach Bewegung zeigen.
    let cursorTimer;
    document.addEventListener("mousemove", () => {
      document.body.style.cursor = "pointer";
      clearTimeout(cursorTimer);
      cursorTimer = setTimeout(() => (document.body.style.cursor = "none"), 2000);
    });

    // Bildschirm nicht sperren, solange die Seite offen ist (wo unterstützt).
    const keepAwake = () => navigator.wakeLock && navigator.wakeLock.request("screen").catch(() => {});
    keepAwake();
    document.addEventListener("visibilitychange", () => { if (!document.hidden) keepAwake(); });
  }
})();
