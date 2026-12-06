(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const store = {
    get(key, fallback) {
      try {
        const v = localStorage.getItem("lazypad." + key);
        return v === null ? fallback : JSON.parse(v);
      } catch {
        return fallback;
      }
    },
    set(key, value) {
      localStorage.setItem("lazypad." + key, JSON.stringify(value));
    },
    remove(key) {
      localStorage.removeItem("lazypad." + key);
    },
  };

  const settings = Object.assign({ speed: 1.4, scroll: 1, natural: true }, store.get("settings", {}));
  const saveSettings = () => store.set("settings", settings);

  const buzz = (ms = 8) => navigator.vibrate && navigator.vibrate(ms);

  // The QR code on the Mac opens /#pin=123456, so scanning it signs in directly.
  const fromLink = location.hash.match(/pin=(\d{4,8})/);
  if (fromLink) store.set("pin", fromLink[1]);
  let pin = store.get("pin", null);

  // ======================================================================
  // Connection
  // ======================================================================

  let ws = null;
  let authed = false;
  let stoppedReason = null;
  let retryTimer = null;
  let retryDelay = 1000;

  function send(msg) {
    if (authed && ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
  }

  function connect() {
    clearTimeout(retryTimer);
    if (ws && ws.readyState <= WebSocket.OPEN) return;
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const sock = new WebSocket(`${proto}://${location.host}/ws`);
    ws = sock;

    sock.onopen = () => {
      retryDelay = 1000;
      if (pin) sock.send(JSON.stringify({ t: "auth", pin }));
      else showPin();
    };
    sock.onmessage = (e) => {
      let msg;
      try {
        msg = JSON.parse(e.data);
      } catch {
        return;
      }
      onMessage(msg);
    };
    sock.onclose = () => {
      if (ws !== sock) return;
      ws = null;
      authed = false;
      setStatus(false);
      releaseDrag();
      if (!$("pinScreen").hidden) return; // waiting for the PIN; reconnect on submit
      showOff(stoppedReason || "offline");
      scheduleRetry();
    };
  }

  function scheduleRetry() {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(connect, retryDelay);
    retryDelay = Math.min(retryDelay * 1.5, 5000);
  }

  function onMessage(msg) {
    switch (msg.t) {
      case "auth":
        if (msg.ok) {
          authed = true;
          stoppedReason = null;
          store.set("pin", pin);
          $("pinScreen").hidden = true;
          $("offScreen").hidden = true;
          $("app").hidden = false;
          $("permBanner").hidden = !!msg.permission;
          setStatus(true);
        } else {
          pin = null;
          store.remove("pin");
          showPin(msg.error === "locked" ? "Too many tries. Wait a minute, then try again." : "That PIN didn't work.");
        }
        break;
      case "volume":
        setVolumeUI(msg.level, msg.muted);
        break;
      case "permission":
        $("permBanner").hidden = !!msg.ok;
        break;
      case "bye":
        stoppedReason = msg.reason;
        break;
    }
  }

  function setStatus(on) {
    $("statusDot").classList.toggle("on", on);
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && !ws) {
      retryDelay = 1000;
      connect();
    }
  });

  // ======================================================================
  // Screens: PIN, offline
  // ======================================================================

  const pinInput = $("pinInput");
  const pinBoxes = [...document.querySelectorAll(".pin span")];

  function renderPin() {
    const v = pinInput.value;
    pinBoxes.forEach((box, i) => {
      box.textContent = v[i] ? "•" : "";
      box.classList.toggle("cur", i === Math.min(v.length, 5) && document.activeElement === pinInput);
    });
  }

  function showPin(error = "") {
    $("app").hidden = true;
    $("offScreen").hidden = true;
    $("pinScreen").hidden = false;
    $("pinError").textContent = error;
    pinInput.value = "";
    renderPin();
    if (error) {
      const el = document.querySelector(".pin");
      el.classList.remove("shake");
      void el.offsetWidth;
      el.classList.add("shake");
      buzz(40);
    }
    pinInput.focus();
  }

  pinInput.addEventListener("input", () => {
    pinInput.value = pinInput.value.replace(/\D/g, "").slice(0, 6);
    renderPin();
    if (pinInput.value.length === 6) {
      pin = pinInput.value;
      $("pinError").textContent = "";
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ t: "auth", pin }));
      else connect();
    }
  });
  pinInput.addEventListener("focus", renderPin);
  pinInput.addEventListener("blur", renderPin);

  const OFF_TEXT = {
    offline: ["Can't reach your Mac", "Make sure Lazypad is running on your Mac and both are on the same Wi‑Fi."],
    stopped: ["Lazypad is stopped", "Start it again on your Mac when you need it. This page reconnects on its own."],
    idle: ["Lazypad stopped", "It stopped after 2 hours without use. Start it again on your Mac when you need it."],
  };

  function showOff(reason) {
    const [title, text] = OFF_TEXT[reason] || OFF_TEXT.offline;
    $("offTitle").textContent = title;
    $("offText").textContent = text;
    $("offRetry").textContent = "Looking for your Mac…";
    $("app").hidden = true;
    $("pinScreen").hidden = true;
    $("offScreen").hidden = false;
    closeSheets();
    closeTyping();
  }

  $("retryBtn").addEventListener("click", () => {
    retryDelay = 1000;
    connect();
  });

  // ======================================================================
  // Trackpad
  // ======================================================================

  const pad = $("pad");
  const touches = new Map();
  let g = null; // current gesture
  let pending = { mx: 0, my: 0, sx: 0, sy: 0 };
  let frameQueued = false;
  let holdTimer = null;
  let dragging = false;
  let momentumId = 0;

  const TAP_TRAVEL = 10;
  const TAP_MS = 280;
  const HOLD_MS = 450;

  function flush() {
    frameQueued = false;
    if (pending.mx || pending.my) {
      send({ t: "move", dx: +pending.mx.toFixed(2), dy: +pending.my.toFixed(2) });
    }
    if (Math.abs(pending.sx) >= 0.5 || Math.abs(pending.sy) >= 0.5) {
      send({ t: "scroll", dx: Math.round(pending.sx), dy: Math.round(pending.sy) });
      pending.sx -= Math.round(pending.sx);
      pending.sy -= Math.round(pending.sy);
    }
    pending.mx = pending.my = 0;
  }

  function queue() {
    if (!frameQueued) {
      frameQueued = true;
      requestAnimationFrame(flush);
    }
  }

  function centroid() {
    let x = 0, y = 0;
    for (const p of touches.values()) { x += p.x; y += p.y; }
    const n = touches.size;
    return { x: x / n, y: y / n, n };
  }

  function startDrag() {
    holdTimer = null;
    if (!g || g.maxFingers !== 1 || g.travel > TAP_TRAVEL) return;
    dragging = true;
    send({ t: "down" });
    pad.classList.add("dragging");
    $("padDrag").hidden = false;
    buzz(15);
  }

  function releaseDrag() {
    if (!dragging) return;
    dragging = false;
    send({ t: "up" });
    pad.classList.remove("dragging");
    $("padDrag").hidden = true;
  }

  function cancelHold() {
    clearTimeout(holdTimer);
    holdTimer = null;
  }

  function stopMomentum() {
    momentumId++;
  }

  function startMomentum(vx, vy) {
    const id = ++momentumId;
    const step = () => {
      if (id !== momentumId) return;
      vx *= 0.93;
      vy *= 0.93;
      if (Math.hypot(vx, vy) < 0.4) return;
      pending.sx += vx;
      pending.sy += vy;
      queue();
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  pad.addEventListener("touchstart", (e) => {
    e.preventDefault();
    stopMomentum();
    for (const t of e.changedTouches) touches.set(t.identifier, { x: t.clientX, y: t.clientY });
    const now = performance.now();
    if (!g) g = { start: now, last: now, lastScroll: 0, maxFingers: 0, travel: 0, vx: 0, vy: 0 };
    g.maxFingers = Math.max(g.maxFingers, touches.size);
    g.c = centroid();
    cancelHold();
    if (touches.size === 1 && g.maxFingers === 1 && !dragging) holdTimer = setTimeout(startDrag, HOLD_MS);
    pad.classList.add("touching");
    $("padHint").classList.add("gone");
  }, { passive: false });

  pad.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (!g) return;
    for (const t of e.changedTouches) {
      if (touches.has(t.identifier)) touches.set(t.identifier, { x: t.clientX, y: t.clientY });
    }
    const c = centroid();
    if (c.n !== g.c.n) { g.c = c; return; } // a finger was added or lifted: re-anchor
    const dx = c.x - g.c.x;
    const dy = c.y - g.c.y;
    g.c = c;
    const now = performance.now();
    const dt = Math.max(1, now - g.last);
    g.last = now;
    g.travel += Math.hypot(dx, dy);
    if (g.travel > TAP_TRAVEL) cancelHold();

    if (c.n === 1 && g.maxFingers === 1) {
      // Pointer acceleration: slow finger = precise, fast flick = far.
      const v = Math.hypot(dx, dy) / dt; // px per ms
      const gain = settings.speed * (0.65 + Math.min(v, 2.5) * 0.95);
      pending.mx += dx * gain;
      pending.my += dy * gain;
      queue();
    } else if (c.n >= 2) {
      const dir = settings.natural ? 1 : -1;
      const s = settings.scroll * 1.8 * dir;
      pending.sx += dx * s;
      pending.sy += dy * s;
      g.vx = ((dx * s) / dt) * 16;
      g.vy = ((dy * s) / dt) * 16;
      g.lastScroll = now;
      queue();
    }
  }, { passive: false });

  function touchEnd(e) {
    e.preventDefault();
    for (const t of e.changedTouches) touches.delete(t.identifier);
    if (!g) return;
    if (touches.size > 0) { g.c = centroid(); return; }

    cancelHold();
    const now = performance.now();
    const quick = now - g.start < TAP_MS && g.travel < TAP_TRAVEL;
    if (dragging) {
      releaseDrag();
    } else if (quick && g.maxFingers === 1) {
      send({ t: "click", b: "left" });
      buzz(6);
    } else if (quick && g.maxFingers === 2) {
      send({ t: "click", b: "right" });
      buzz(6);
    } else if (g.maxFingers >= 2 && now - g.lastScroll < 70 && Math.hypot(g.vx, g.vy) > 1.5) {
      startMomentum(g.vx, g.vy);
    }
    g = null;
    pad.classList.remove("touching");
  }
  pad.addEventListener("touchend", touchEnd, { passive: false });
  pad.addEventListener("touchcancel", touchEnd, { passive: false });

  // Mouse fallback so the page can be tried in a desktop browser.
  let mouseDown = null;
  pad.addEventListener("mousedown", (e) => { mouseDown = { x: e.clientX, y: e.clientY, moved: 0 }; });
  window.addEventListener("mousemove", (e) => {
    if (!mouseDown) return;
    const dx = e.clientX - mouseDown.x, dy = e.clientY - mouseDown.y;
    mouseDown.x = e.clientX; mouseDown.y = e.clientY;
    mouseDown.moved += Math.hypot(dx, dy);
    pending.mx += dx * settings.speed;
    pending.my += dy * settings.speed;
    queue();
  });
  window.addEventListener("mouseup", () => {
    if (mouseDown && mouseDown.moved < 4) send({ t: "click", b: "left" });
    mouseDown = null;
  });
  pad.addEventListener("contextmenu", (e) => { e.preventDefault(); send({ t: "click", b: "right" }); });
  pad.addEventListener("wheel", (e) => {
    e.preventDefault();
    pending.sx -= e.deltaX;
    pending.sy -= e.deltaY;
    queue();
  }, { passive: false });

  // ======================================================================
  // Buttons
  // ======================================================================

  // Fires on touch-down for an instant response. preventDefault also keeps the
  // phone keyboard open while tapping keys in the typing bar.
  function bindPress(el, fn, repeat) {
    let t1 = null, t2 = null;
    const start = (e) => {
      e.preventDefault();
      el.classList.add("held");
      buzz();
      fn();
      if (repeat) t1 = setTimeout(() => { t2 = setInterval(fn, 90); }, 380);
    };
    const end = () => {
      el.classList.remove("held");
      clearTimeout(t1);
      clearInterval(t2);
    };
    el.addEventListener("touchstart", start, { passive: false });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", end);
    el.addEventListener("mousedown", start);
    el.addEventListener("mouseup", end);
    el.addEventListener("mouseleave", end);
  }

  document.querySelectorAll("[data-media]").forEach((el) => {
    bindPress(el, () => send({ t: "media", k: el.dataset.media }));
  });

  document.querySelectorAll("[data-key]").forEach((el) => {
    bindPress(el, () => send({ t: "key", k: el.dataset.key }), el.hasAttribute("data-repeat"));
  });

  // ======================================================================
  // Volume
  // ======================================================================

  const vol = $("volSlider");
  const volBox = document.querySelector(".volume");
  let volMuted = false;
  let volTouching = false;
  let volHoldUntil = 0;
  let volSendTimer = null;

  function paintVolume() {
    vol.style.setProperty("--fill", vol.value + "%");
    $("volValue").textContent = vol.disabled ? "–" : vol.value;
    volBox.classList.toggle("muted", volMuted);
    const btn = $("muteBtn");
    btn.classList.toggle("muted", volMuted);
    btn.querySelector("use").setAttribute("href", volMuted ? "#i-mute" : "#i-vol");
    btn.setAttribute("aria-label", volMuted ? "Unmute" : "Mute");
  }

  function setVolumeUI(level, muted) {
    if (volTouching || performance.now() < volHoldUntil) return;
    vol.disabled = level === null || level === undefined;
    if (!vol.disabled) vol.value = level;
    volMuted = !!muted;
    paintVolume();
  }

  function sendVolumeSoon() {
    if (volSendTimer) return;
    volSendTimer = setTimeout(() => {
      volSendTimer = null;
      send({ t: "volume", level: +vol.value });
    }, 50);
  }

  function volumeFromTouch(x) {
    const r = vol.getBoundingClientRect();
    const pct = Math.round(Math.min(1, Math.max(0, (x - r.left - 12) / (r.width - 24))) * 100);
    if (pct !== +vol.value) {
      vol.value = pct;
      volMuted = false;
      paintVolume();
      sendVolumeSoon();
    }
  }

  // Tap anywhere on the bar to jump, drag to adjust.
  vol.addEventListener("touchstart", (e) => {
    e.preventDefault();
    volTouching = true;
    volumeFromTouch(e.touches[0].clientX);
  }, { passive: false });
  vol.addEventListener("touchmove", (e) => {
    e.preventDefault();
    volumeFromTouch(e.touches[0].clientX);
  }, { passive: false });
  const volEnd = () => {
    volTouching = false;
    volHoldUntil = performance.now() + 1500;
  };
  vol.addEventListener("touchend", volEnd);
  vol.addEventListener("touchcancel", volEnd);
  vol.addEventListener("input", () => {
    volMuted = false;
    volHoldUntil = performance.now() + 1500;
    paintVolume();
    sendVolumeSoon();
  });

  $("muteBtn").addEventListener("click", () => {
    volMuted = !volMuted;
    volHoldUntil = performance.now() + 1500;
    paintVolume();
    send({ t: "mute", muted: volMuted });
    buzz();
  });

  paintVolume();

  // ======================================================================
  // Typing
  // ======================================================================

  // The field always starts with an invisible character, so a backspace on an
  // "empty" field still produces an input event we can forward to the Mac.
  const ZW = "​";
  const typing = $("typing");
  const field = $("typingInput");
  let prevText = ZW;

  const typingForm = $("typingForm");
  const paintField = () => typingForm.classList.toggle("empty", field.value === ZW);

  function resetField() {
    field.value = ZW;
    prevText = ZW;
    try { field.setSelectionRange(1, 1); } catch {}
    paintField();
  }

  field.addEventListener("input", () => {
    const cur = field.value;
    let i = 0;
    while (i < prevText.length && i < cur.length && prevText[i] === cur[i]) i++;
    const removed = [...prevText.slice(i)].length;
    const added = cur.slice(i).split(ZW).join("");
    for (let k = 0; k < removed; k++) send({ t: "key", k: "delete" });
    if (added) send({ t: "text", s: added });
    if (!cur.startsWith(ZW)) {
      field.value = ZW + cur.split(ZW).join("");
      try { field.setSelectionRange(field.value.length, field.value.length); } catch {}
    }
    prevText = field.value;
    paintField();
  });

  typingForm.addEventListener("submit", (e) => {
    e.preventDefault();
    send({ t: "key", k: "return" });
    resetField();
  });

  function openTyping() {
    typing.hidden = false;
    resetField();
    field.focus();
    placeTyping();
  }

  function closeTyping() {
    field.blur();
    typing.hidden = true;
    typing.style.transform = "";
  }

  // Keep the typing bar sitting right above the phone keyboard.
  function placeTyping() {
    if (typing.hidden || !window.visualViewport) return;
    const vv = window.visualViewport;
    const covered = Math.max(0, window.innerHeight - vv.height - vv.offsetTop);
    typing.style.transform = covered ? `translateY(${-covered}px)` : "";
    typing.classList.toggle("kb-open", covered > 40);
  }
  if (window.visualViewport) {
    visualViewport.addEventListener("resize", placeTyping);
    visualViewport.addEventListener("scroll", placeTyping);
  }

  $("kbdBtn").addEventListener("click", () => (typing.hidden ? openTyping() : closeTyping()));
  $("typingClose").addEventListener("click", closeTyping);

  // ======================================================================
  // Sheets: settings, stop
  // ======================================================================

  const backdrop = $("sheetBackdrop");

  function openSheet(id) {
    closeTyping();
    backdrop.hidden = false;
    $(id).hidden = false;
  }

  function closeSheets() {
    backdrop.hidden = true;
    $("settingsSheet").hidden = true;
    $("stopSheet").hidden = true;
  }

  backdrop.addEventListener("click", closeSheets);

  const sSpeed = $("setSpeed"), sScroll = $("setScroll"), sNatural = $("setNatural");
  function paintRange(el) {
    const pct = ((el.value - el.min) / (el.max - el.min)) * 100;
    el.style.setProperty("--fill", pct + "%");
  }
  sSpeed.value = settings.speed;
  sScroll.value = settings.scroll;
  sNatural.checked = settings.natural;
  [sSpeed, sScroll].forEach(paintRange);
  sSpeed.addEventListener("input", () => { settings.speed = +sSpeed.value; paintRange(sSpeed); saveSettings(); });
  sScroll.addEventListener("input", () => { settings.scroll = +sScroll.value; paintRange(sScroll); saveSettings(); });
  sNatural.addEventListener("change", () => { settings.natural = sNatural.checked; saveSettings(); });

  $("settingsBtn").addEventListener("click", () => openSheet("settingsSheet"));
  $("powerBtn").addEventListener("click", () => openSheet("stopSheet"));
  $("stopCancel").addEventListener("click", closeSheets);
  $("stopConfirm").addEventListener("click", () => {
    stoppedReason = "stopped";
    send({ t: "quit" });
    closeSheets();
  });

  $("forgetBtn").addEventListener("click", () => {
    store.remove("pin");
    pin = null;
    closeSheets();
    showPin();
    if (ws) ws.close();
  });

  // ======================================================================

  connect();
})();
