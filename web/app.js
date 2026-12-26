// LanDeck Mobile PWA Controller (Apple HIG Edition)
const state = {
  pin: "",
  categories: [],
  activeCatId: null,
  ws: null,
  wsReconnectTimer: null,
  danmakuColor: "#007AFF",
  sensitivity: 3.2,
  theme: "light",
};

// 初始化浅色/深色主题（默认 Apple 浅色，支持手动切换记忆）
function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("landeck_theme", theme);
  const meta = document.getElementById("metaThemeColor");
  if (meta) meta.setAttribute("content", theme === "dark" ? "#000000" : "#F2F2F7");
  document.getElementById("themeIconSun")?.classList.toggle("hidden", theme === "dark");
  document.getElementById("themeIconMoon")?.classList.toggle("hidden", theme !== "dark");
}

function initTheme() {
  const saved = localStorage.getItem("landeck_theme");
  if (saved === "light" || saved === "dark") {
    applyTheme(saved);
  } else {
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(prefersDark ? "dark" : "light");
  }
  document.getElementById("themeBtn").onclick = () => {
    haptic(10);
    applyTheme(state.theme === "dark" ? "light" : "dark");
  };
}

// 初始化 PIN（优先 URL ?pin=xxxx，其次 localStorage）
function initPin() {
  const params = new URLSearchParams(window.location.search);
  const urlPin = params.get("pin");
  if (urlPin !== null) {
    state.pin = urlPin.trim();
    localStorage.setItem("landeck_pin", state.pin);
    window.history.replaceState({}, "", "/");
  } else {
    state.pin = localStorage.getItem("landeck_pin") || "";
  }
}

function haptic(ms = 12) {
  if (navigator.vibrate) navigator.vibrate(ms);
}

let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1800);
}

function showPinModal(show) {
  const modal = document.getElementById("pinModal");
  modal.classList.toggle("hidden", !show);
  if (show) {
    const input = document.getElementById("pinInput");
    input.value = state.pin;
    setTimeout(() => input.focus(), 80);
  }
}

async function apiFetch(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (state.pin) headers["X-LanDeck-Pin"] = state.pin;
  const resp = await fetch(path, { ...options, headers });
  if (resp.status === 401) {
    showPinModal(true);
    throw new Error("需要输入正确的配对码");
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || data.message || `请求失败 (${resp.status})`);
  }
  return data;
}

// WebSocket 连接（低延迟触控板 & 实时前台窗口同步）
function connectWS() {
  clearTimeout(state.wsReconnectTimer);
  if (state.ws) {
    try { state.ws.close(); } catch {}
  }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const qs = state.pin ? `?pin=${encodeURIComponent(state.pin)}` : "";
  const ws = new WebSocket(`${proto}://${location.host}/ws${qs}`);
  state.ws = ws;

  const dot = document.getElementById("statusDot");
  dot.className = "status-dot";

  ws.onopen = () => {
    dot.className = "status-dot online";
  };

  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "active_window") {
        document.getElementById("activeWindow").textContent = msg.title || "桌面";
      }
    } catch {}
  };

  ws.onclose = (ev) => {
    dot.className = "status-dot offline";
    if (ev.code === 4001) {
      showPinModal(true);
      return;
    }
    state.wsReconnectTimer = setTimeout(connectWS, 2500);
  };
}

function sendWS(payload) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify(payload));
  }
}

// 加载配置并渲染 Control Center 磁贴
async function loadConfig() {
  try {
    const data = await apiFetch("/api/config");
    document.getElementById("hostName").textContent = data.hostname || "Windows";
    const verEl = document.getElementById("appVersion");
    if (verEl && data.version) verEl.textContent = `v${data.version}`;
    document.getElementById("activeWindow").textContent = data.active_window || "桌面";
    const badge = document.getElementById("danmakuBadge");
    badge.textContent = data.danmaku_available ? "已就绪" : "未启用";
    state.categories = data.categories || [];
    if (state.categories.length && !state.activeCatId) {
      state.activeCatId = state.categories[0].id;
    }
    renderCategories();
    renderDeckGrid();
    connectWS();
    refreshFiles();
  } catch (err) {
    showToast(err.message);
  }
}

function renderCategories() {
  const wrap = document.getElementById("catTabs");
  wrap.innerHTML = "";
  state.categories.forEach((cat) => {
    const btn = document.createElement("button");
    btn.className = "cat-pill" + (cat.id === state.activeCatId ? " active" : "");
    btn.textContent = cat.name;
    btn.onclick = () => {
      haptic(8);
      state.activeCatId = cat.id;
      renderCategories();
      renderDeckGrid();
    };
    wrap.appendChild(btn);
  });
}

function renderDeckGrid() {
  const grid = document.getElementById("deckGrid");
  grid.innerHTML = "";
  const cat = state.categories.find((c) => c.id === state.activeCatId);
  if (!cat) return;

  cat.buttons.forEach((b) => {
    const el = document.createElement("button");
    el.className = "deck-key";
    el.dataset.accent = b.accent || "blue";
    el.innerHTML = `
      <span class="key-badge">${b.icon || "⚡"}</span>
      <span class="key-label">${b.label}</span>
      <span class="key-sub">${b.sub || ""}</span>
    `;
    el.onclick = async () => {
      haptic(15);
      try {
        const res = await apiFetch("/api/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ button_id: b.id }),
        });
        showToast(res.message || "已执行");
      } catch (err) {
        showToast(err.message);
      }
    };
    grid.appendChild(el);
  });
}

function bindMediaBar() {
  document.querySelectorAll(".media-btn").forEach((btn) => {
    btn.onclick = async () => {
      haptic(10);
      try {
        const res = await apiFetch("/api/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ quick: btn.dataset.quick }),
        });
        showToast(res.message);
      } catch (err) {
        showToast(err.message);
      }
    };
  });
}

// 无线触控板（单指移动+加速度/轻点左键，双指右键/高灵敏平滑滚轮）
function bindTrackpad() {
  const pad = document.getElementById("trackpad");
  const watermark = pad.querySelector(".trackpad-watermark");
  const sensSlider = document.getElementById("sensSlider");
  const sensVal = document.getElementById("sensVal");

  // 记住用户调好的灵敏度，默认提升到 3.2
  const savedSens = parseFloat(localStorage.getItem("landeck_sens") || "");
  if (!Number.isNaN(savedSens) && savedSens >= 1.5 && savedSens <= 6.5) {
    state.sensitivity = savedSens;
  } else {
    state.sensitivity = 3.2;
  }
  sensSlider.value = String(state.sensitivity);
  if (sensVal) sensVal.textContent = state.sensitivity.toFixed(1);

  sensSlider.oninput = () => {
    state.sensitivity = parseFloat(sensSlider.value);
    if (sensVal) sensVal.textContent = state.sensitivity.toFixed(1);
    localStorage.setItem("landeck_sens", String(state.sensitivity));
  };

  let lastTouches = null;
  let touchStartTime = 0;
  let movedDist = 0;
  let maxTouchCount = 0;
  let isTwoFingerScrolling = false;
  let pendingDx = 0;
  let pendingDy = 0;
  let remDx = 0;
  let remDy = 0;
  let scrollAccum = 0;
  let rafScheduled = false;

  function flushMove() {
    rafScheduled = false;
    remDx += pendingDx;
    remDy += pendingDy;
    pendingDx = 0;
    pendingDy = 0;
    const sendX = Math.trunc(remDx);
    const sendY = Math.trunc(remDy);
    if (sendX !== 0 || sendY !== 0) {
      remDx -= sendX;
      remDy -= sendY;
      sendWS({ type: "move", dx: sendX, dy: sendY });
    }
  }

  function snapshotTouches(touchList) {
    return Array.from(touchList).map((t) => ({ id: t.identifier, x: t.clientX, y: t.clientY }));
  }

  function setPadHint(text) {
    if (watermark) watermark.textContent = text;
  }

  pad.addEventListener("touchstart", (e) => {
    e.preventDefault();
    if (e.touches.length === 1 && maxTouchCount === 0) {
      touchStartTime = Date.now();
      movedDist = 0;
    }
    maxTouchCount = Math.max(maxTouchCount, e.touches.length);
    lastTouches = snapshotTouches(e.touches);
    scrollAccum = 0;
    if (e.touches.length >= 2) {
      isTwoFingerScrolling = true;
      setPadHint("双指滚动 · ↕");
    }
  }, { passive: false });

  pad.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (!lastTouches || !e.touches.length) return;
    maxTouchCount = Math.max(maxTouchCount, e.touches.length);

    if (e.touches.length === 1 && lastTouches.length === 1 && !isTwoFingerScrolling) {
      const rawDx = e.touches[0].clientX - lastTouches[0].x;
      const rawDy = e.touches[0].clientY - lastTouches[0].y;
      const speed = Math.hypot(rawDx, rawDy);
      // MacBook 风格轻度指针加速：慢滑精准，快滑轻松跨屏
      const accel = 1 + Math.min(speed / 22, 1.35);
      const dx = rawDx * state.sensitivity * accel;
      const dy = rawDy * state.sensitivity * accel;
      movedDist += speed;
      pendingDx += dx;
      pendingDy += dy;
      if (!rafScheduled) {
        rafScheduled = true;
        requestAnimationFrame(flushMove);
      }
    } else if (e.touches.length >= 2 && lastTouches.length >= 2) {
      isTwoFingerScrolling = true;
      setPadHint("双指滚动 · ↕");
      const prevY = (lastTouches[0].y + lastTouches[1].y) / 2;
      const currY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const dy = currY - prevY;
      movedDist += Math.abs(dy);
      // 累积双指位移，按 Windows 标准 WHEEL_DELTA(120) 比例触发，兼容所有桌面软件
      scrollAccum += dy;
      const STEP_PX = 10;
      if (Math.abs(scrollAccum) >= STEP_PX) {
        const steps = Math.trunc(scrollAccum / STEP_PX);
        scrollAccum -= steps * STEP_PX;
        // 严格按 Windows WHEEL_DELTA (120) 整数倍发送，兼容所有传统与现代桌面软件
        sendWS({ type: "scroll", delta: steps * 120 });
      }
    }

    lastTouches = snapshotTouches(e.touches);
  }, { passive: false });

  pad.addEventListener("touchend", (e) => {
    e.preventDefault();
    if (e.touches.length === 0) {
      const duration = Date.now() - touchStartTime;
      if (duration < 250 && movedDist < 14) {
        if (maxTouchCount >= 2) {
          haptic(16);
          sendWS({ type: "click", button: "right" });
        } else {
          haptic(10);
          sendWS({ type: "click", button: "left" });
        }
      }
      lastTouches = null;
      maxTouchCount = 0;
      isTwoFingerScrolling = false;
      scrollAccum = 0;
      remDx = 0;
      remDy = 0;
      setPadHint("Trackpad");
    } else {
      lastTouches = snapshotTouches(e.touches);
      scrollAccum = 0;
    }
  }, { passive: false });

  pad.addEventListener("touchcancel", () => {
    lastTouches = null;
    maxTouchCount = 0;
    isTwoFingerScrolling = false;
    scrollAccum = 0;
    setPadHint("Trackpad");
  });

  // 专属滚轮滑条（单指滑动即可稳定滚动，WebSocket 断开时自动走 HTTP 兜底）
  function sendScroll(delta) {
    if (!delta) return;
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      sendWS({ type: "scroll", delta });
    } else {
      apiFetch("/api/scroll", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ delta }),
      }).catch(() => {});
    }
  }

  const wheelStrip = document.getElementById("wheelStrip");
  let wheelLastY = null;
  let wheelAccum = 0;

  wheelStrip.addEventListener("touchstart", (e) => {
    e.preventDefault();
    if (!e.touches.length) return;
    wheelLastY = e.touches[0].clientY;
    wheelAccum = 0;
    wheelStrip.classList.add("scrolling");
  }, { passive: false });

  wheelStrip.addEventListener("touchmove", (e) => {
    e.preventDefault();
    if (wheelLastY === null || !e.touches.length) return;
    const currY = e.touches[0].clientY;
    const dy = currY - wheelLastY;
    wheelLastY = currY;
    wheelAccum += dy;
    const WHEEL_STEP_PX = 9;
    if (Math.abs(wheelAccum) >= WHEEL_STEP_PX) {
      const steps = Math.trunc(wheelAccum / WHEEL_STEP_PX);
      wheelAccum -= steps * WHEEL_STEP_PX;
      haptic(5);
      // 向上滑(dy<0) -> 向下滚页面(-120)，向下滑(dy>0) -> 向上滚页面(+120)
      sendScroll(steps * 120);
    }
  }, { passive: false });

  const endWheel = () => {
    wheelLastY = null;
    wheelAccum = 0;
    wheelStrip.classList.remove("scrolling");
  };
  wheelStrip.addEventListener("touchend", endWheel);
  wheelStrip.addEventListener("touchcancel", endWheel);

  // ▲ / ▼ 滚轮按钮（点按滚 3 格，长按连续滚）
  function bindRepeatScroll(btnEl, delta) {
    let timer = null;
    const trigger = () => {
      haptic(8);
      sendScroll(delta);
    };
    const start = (e) => {
      e.preventDefault();
      trigger();
      clearInterval(timer);
      timer = setInterval(trigger, 140);
    };
    const stop = () => {
      clearInterval(timer);
      timer = null;
    };
    btnEl.addEventListener("touchstart", start, { passive: false });
    btnEl.addEventListener("touchend", stop);
    btnEl.addEventListener("touchcancel", stop);
    btnEl.addEventListener("mousedown", start);
    btnEl.addEventListener("mouseup", stop);
    btnEl.addEventListener("mouseleave", stop);
  }
  bindRepeatScroll(document.getElementById("btnScrollUp"), 360);
  bindRepeatScroll(document.getElementById("btnScrollDown"), -360);

  document.getElementById("btnLeftClick").onclick = () => { haptic(10); sendWS({ type: "click", button: "left" }); };
  document.getElementById("btnMidClick").onclick = () => { haptic(10); sendWS({ type: "click", button: "middle" }); };
  document.getElementById("btnRightClick").onclick = () => { haptic(14); sendWS({ type: "click", button: "right" }); };

  async function sendRemoteText(pressEnter) {
    const input = document.getElementById("remoteTypeInput");
    const text = input.value;
    if (!text && !pressEnter) return;
    haptic(10);
    try {
      await apiFetch("/api/type", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, press_enter: pressEnter }),
      });
      input.value = "";
      showToast(pressEnter ? "已输入并回车" : "已输入到电脑");
    } catch (err) {
      showToast(err.message);
    }
  }
  document.getElementById("btnRemoteType").onclick = () => sendRemoteText(false);
  document.getElementById("btnRemoteTypeEnter").onclick = () => sendRemoteText(true);
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function refreshFiles() {
  try {
    const data = await apiFetch("/api/files");
    const list = document.getElementById("fileList");
    list.innerHTML = "";
    if (!data.files || !data.files.length) {
      list.innerHTML = `<li class="empty">暂无文件，将文件放入电脑 uploads 目录即可下载</li>`;
      return;
    }
    data.files.forEach((f) => {
      const li = document.createElement("li");
      li.className = "file-item";
      const qs = state.pin ? `?pin=${encodeURIComponent(state.pin)}` : "";
      li.innerHTML = `
        <span class="file-name" title="${f.name}">${f.name}</span>
        <span class="file-size">${formatSize(f.size)}</span>
        <a class="file-dl" href="/api/files/${encodeURIComponent(f.name)}${qs}" download>下载</a>
      `;
      list.appendChild(li);
    });
  } catch {}
}

function bindDropTab() {
  const clipArea = document.getElementById("clipText");

  document.getElementById("btnPullClip").onclick = async () => {
    haptic(10);
    try {
      const data = await apiFetch("/api/clipboard");
      clipArea.value = data.text || "";
      showToast(data.text ? "已拉取电脑剪贴板" : "电脑剪贴板为空");
    } catch (err) {
      showToast(err.message);
    }
  };

  document.getElementById("btnPushClip").onclick = async () => {
    haptic(10);
    try {
      await apiFetch("/api/clipboard", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clipArea.value }),
      });
      showToast("已同步到电脑剪贴板");
    } catch (err) {
      showToast(err.message);
    }
  };

  document.getElementById("btnCopyLocal").onclick = async () => {
    if (!clipArea.value) return;
    try {
      await navigator.clipboard.writeText(clipArea.value);
      showToast("已复制到手机");
    } catch {
      clipArea.select();
      document.execCommand("copy");
      showToast("已复制到手机");
    }
  };

  document.getElementById("btnClearClip").onclick = () => {
    clipArea.value = "";
  };

  document.getElementById("btnRefreshFiles").onclick = refreshFiles;
  document.getElementById("btnOpenUploads").onclick = async () => {
    try {
      const res = await apiFetch("/api/open-uploads", { method: "POST" });
      showToast(res.message);
    } catch (err) {
      showToast(err.message);
    }
  };

  const fileInput = document.getElementById("fileInput");
  fileInput.onchange = async () => {
    const files = Array.from(fileInput.files || []);
    if (!files.length) return;
    const status = document.getElementById("uploadStatus");
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      status.textContent = `正在传输 (${i + 1}/${files.length}) · ${f.name}`;
      const form = new FormData();
      form.append("file", f);
      try {
        const res = await apiFetch("/api/upload", { method: "POST", body: form });
        showToast(res.message);
      } catch (err) {
        showToast(err.message);
      }
    }
    status.textContent = "传输完成，点击可继续发送";
    fileInput.value = "";
    refreshFiles();
  };
}

function bindDanmakuTab() {
  const input = document.getElementById("danmakuInput");

  async function fire(text) {
    const clean = (text || "").trim();
    if (!clean) return;
    haptic(16);
    try {
      const res = await apiFetch("/api/danmaku", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean, color: state.danmakuColor, size: 30 }),
      });
      showToast(res.message || "弹幕已发射");
    } catch (err) {
      showToast(err.message);
    }
  }

  document.getElementById("btnSendDanmaku").onclick = () => {
    fire(input.value);
    input.value = "";
  };
  input.onkeydown = (e) => {
    if (e.key === "Enter") {
      fire(input.value);
      input.value = "";
    }
  };

  document.querySelectorAll(".swatch").forEach((sw) => {
    sw.onclick = () => {
      document.querySelectorAll(".swatch").forEach((x) => x.classList.remove("active"));
      sw.classList.add("active");
      state.danmakuColor = sw.dataset.color;
    };
  });

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.onclick = () => fire(chip.textContent);
  });
}

function bindNavigation() {
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.onclick = () => {
      haptic(8);
      const target = item.dataset.tab;
      document.querySelectorAll(".nav-item").forEach((n) => n.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      item.classList.add("active");
      document.getElementById(target).classList.add("active");
      if (target === "tab-drop") refreshFiles();
    };
  });

  document.getElementById("pinBtn").onclick = () => showPinModal(true);
  document.getElementById("btnSavePin").onclick = () => {
    state.pin = document.getElementById("pinInput").value.trim();
    localStorage.setItem("landeck_pin", state.pin);
    showPinModal(false);
    loadConfig();
  };
}

initTheme();
initPin();
bindNavigation();
bindMediaBar();
bindTrackpad();
bindDropTab();
bindDanmakuTab();
loadConfig();
