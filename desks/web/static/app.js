// The desks app in the browser: live board (SSE + a slow poll), Start / End, the admin confirm,
// the account menu, and the session page (idle warning, End, fullscreen, clipboard).
"use strict";

const post = (url, body) => fetch(url, {
  method: "POST", credentials: "same-origin",
  headers: { "Content-Type": "application/json", "X-Tempdesk-Action": "1" },
  body: JSON.stringify(body || {}),
}).then(async (r) => ({ ok: r.ok, status: r.status, data: await r.json().catch(() => ({})) }));

// ---- account menu ----
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-menu]");
  document.querySelectorAll(".account .menu").forEach((m) => {
    const open = btn && m.parentElement.contains(btn) && m.hidden;
    m.hidden = !open;
    m.parentElement.querySelector("[data-menu]").setAttribute("aria-expanded", open ? "true" : "false");
  });
});

// ---- board ----
const board = document.querySelector("[data-board]");
if (board) {
  let flash = "";
  let pending = false;
  const refresh = async () => {
    if (pending) return;
    pending = true;
    try {
      const r = await fetch("/fragment/board" + (flash ? "?flash=" + encodeURIComponent(flash) : ""), { credentials: "same-origin" });
      if (!r.ok) throw new Error(r.status);
      const html = await r.text();
      const doc = new DOMParser().parseFromString(html, "text/html");
      const main = doc.getElementById("board-main"), side = doc.getElementById("board-side");
      if (main && main.innerHTML !== document.getElementById("board-main").innerHTML) document.getElementById("board-main").innerHTML = main.innerHTML;
      if (side && side.innerHTML !== document.getElementById("board-side").innerHTML) document.getElementById("board-side").innerHTML = side.innerHTML;
    } catch (err) {
      document.getElementById("board-main").innerHTML = document.getElementById("tpl-error").innerHTML;
    } finally { pending = false; }
  };
  const es = new EventSource("/events");
  es.onmessage = () => refresh();
  setInterval(refresh, 20000); // the "Started … ago" and "Idle … min" facts

  const confirmBox = document.getElementById("confirm");
  let confirmId = null;
  board.addEventListener("click", async (e) => {
    const start = e.target.closest("[data-start]");
    const end = e.target.closest("[data-end]");
    if (start) {
      start.disabled = true; start.setAttribute("aria-busy", "true");
      const r = await post("/api/desks", { kind: start.dataset.start, slot: Number(start.dataset.slot) });
      flash = r.ok ? "" : (r.data.error || "The desk could not start.");
      await refresh(); flash = "";
    } else if (end && end.hasAttribute("data-confirm")) {
      confirmId = end.dataset.end;
      const who = end.dataset.holder, kind = end.dataset.kind;
      document.getElementById("end-t").textContent = `End ${who}'s ${kind}?`;
      document.getElementById("end-b").textContent = `${who} loses everything on it: files and browser history. ${who} sees that you ended it.`;
      confirmBox.hidden = false;
      confirmBox.querySelector("[data-cancel]").focus();
    } else if (end) {
      end.disabled = true;
      await post("/api/desks/" + end.dataset.end + "/end");
      await refresh();
    }
  });
  confirmBox.addEventListener("click", async (e) => {
    if (e.target.closest("[data-cancel]") || e.target === confirmBox) { confirmBox.hidden = true; return; }
    if (e.target.closest("[data-confirm-end]")) {
      confirmBox.hidden = true;
      await post("/api/desks/" + confirmId + "/end");
      await refresh();
    }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") confirmBox.hidden = true; });
}

// ---- session ----
const session = document.querySelector("[data-session]");
if (session) {
  const id = session.dataset.session;
  const frame = document.getElementById("screen");
  const idleBox = document.getElementById("idle");
  const timer = document.getElementById("timer"), timerText = document.getElementById("timer-text");
  const loadedAt = Date.now();
  let seenClient = false, ending = false, leaving = false;
  const tick = async () => {
    let s;
    try {
      const r = await fetch("/api/desks/" + id, { credentials: "same-origin" });
      s = await r.json();
    } catch { return; }
    if (s.ended) { leaving = true; location.href = "/d/" + id + "/"; return; }
    if (s.clients > 0) seenClient = true;
    const lost = s.state === "running" && s.clients === 0 && (seenClient || Date.now() - loadedAt > 15000);
    if (lost && !ending) {
      const min = Math.max(1, Math.ceil(s.ends_in_seconds / 60));
      timerText.textContent = `Ends in ${min} min`;
      timer.classList.add("timer--warning");
      idleBox.hidden = false;
    } else {
      timerText.textContent = `Ends after ${s.idle_minutes} min idle`;
      timer.classList.remove("timer--warning");
      idleBox.hidden = true;
    }
  };
  setInterval(tick, 2000); tick();

  // Leaving the page. The browser asks "Leave page?" before the tab closes, reloads or navigates away
  // (it shows its own dialog; the page can't word it). Our own links and End desk don't ask.
  const leave = () => { leaving = true; };
  document.querySelectorAll(".session-toolbar a").forEach((a) => a.addEventListener("click", leave));
  window.addEventListener("beforeunload", (e) => {
    if (leaving) return;
    e.preventDefault();
    e.returnValue = "";
  });
  // Back/forward of the browser itself (a gesture, a key, or a mouse button outside the desk) must not leave
  // the desk: an extra history entry absorbs it and is put back.
  history.pushState({ desk: id }, "", location.href);
  window.addEventListener("popstate", () => {
    if (!leaving) history.pushState({ desk: id }, "", location.href);
  });
  // The mouse's back/forward buttons (DOM buttons 3 and 4) belong to the desk. KasmVNC's client sends them
  // as X buttons 8 and 9, so the browser inside the desk goes back and forward; but inside our frame it
  // doesn't cancel them, and the outer browser then navigated this tab back. Cancel their default action in
  // both documents without stopping them, so KasmVNC still sees them.
  const swallow = (e) => { if (e.button === 3 || e.button === 4) e.preventDefault(); };
  const guard = (win) => {
    // Not pointerdown: cancelling it would also suppress the mousedown/mouseup that KasmVNC listens to.
    for (const t of ["mousedown", "mouseup", "auxclick"]) win.addEventListener(t, swallow, true);
  };
  guard(window);
  const guardFrame = () => { try { guard(frame.contentWindow); } catch { /* not loaded yet */ } };
  frame.addEventListener("load", guardFrame);
  guardFrame();
  document.getElementById("reconnect").addEventListener("click", () => {
    seenClient = false; idleBox.hidden = true;
    frame.src = frame.src;
  });
  document.getElementById("end").addEventListener("click", async () => {
    ending = true; leaving = true;
    await post("/api/desks/" + id + "/end");
    location.href = "/d/" + id + "/";
  });
  document.getElementById("fs").addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen(); else session.requestFullscreen();
  });
  // Clipboard: KasmVNC syncs the clipboard by itself where the browser allows it. The button sends text
  // into the desk's clipboard through the KasmVNC client in the frame (same origin).
  const panel = document.getElementById("clip-panel"), text = document.getElementById("clip-text");
  document.getElementById("clip").addEventListener("click", async () => {
    panel.hidden = !panel.hidden;
    if (!panel.hidden) {
      try { text.value = await navigator.clipboard.readText(); } catch { /* permission refused: type or paste */ }
      text.focus();
    }
  });
  document.getElementById("clip-close").addEventListener("click", () => { panel.hidden = true; });
  document.getElementById("clip-send").addEventListener("click", () => {
    // KasmVNC's client takes the parent's clipboard through postMessage ("clipboardsnd").
    frame.contentWindow.postMessage({ action: "clipboardsnd", value: text.value }, location.origin);
    panel.hidden = true;
    frame.focus();
  });
}
