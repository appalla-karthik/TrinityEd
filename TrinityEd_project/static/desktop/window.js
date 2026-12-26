import { startDesktop } from "./workspace.js";

if (window === top) startDesktop(createWindow);

function createWindow(frame, item, desktop, offset) {
  const bar = frame.querySelector(".desk-bar");
  const title = frame.querySelector(".windowTitle");
  const zoom = frame.querySelector(".btnMaximize");
  const menu = frame.querySelector(".deskActions");
  const dock = document.getElementById("dock");
  const preview = document.createElement("div");
  preview.className = "desk-preview";
  preview.hidden = true;
  document.body.append(preview, menu);
  function icon() {
    const bounds = item.querySelector("img").getBoundingClientRect();
    // Even when tucked, minimize into the icon's resting position.
    const restingY = innerHeight - parseFloat(getComputedStyle(dock).bottom) - dock.offsetHeight;
    bounds.y -= Math.max(0, dock.getBoundingClientRect().top - restingY);
    return bounds;
  }
  const bell = bar.querySelector(".notification-wrapper");
  const notifications = bell?.querySelector(".notification-dropdown");
  if (bell) bell.onclick = () => notifications.classList.toggle("active");

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  let normal, mode = "normal", state = "open", motion, drag, hoverTimer, leaveTimer;
  let width, height, minWidth, minHeight, margin;
  let lastFocus, customized = false;
  const canTile = () => width >= 820;
  const rect = () => frame.getBoundingClientRect();
  function measure() {
    width = document.documentElement.clientWidth;
    const bottom = dock.offsetHeight + parseFloat(getComputedStyle(dock).bottom) + 12;
    height = innerHeight - Math.min(bottom, innerHeight * .32);
    margin = width < 600 ? 6 : Math.min(22, Math.round(height * .03));
    minWidth = Math.min(390, width);
    minHeight = Math.min(275, height);
    for (const action of ["left", "right"]) {
      menu.querySelector('[data-action="' + action + '"]').style.display = canTile() ? "" : "none";
    }
  }
  function fit(box) {
    const w = clamp(box.width, minWidth, width);
    const h = clamp(box.height, minHeight, height);
    return {x: clamp(box.x, 0, width - w), y: clamp(box.y, 0, height - h), width: w, height: h};
  }
  function initial() {
    const w = Math.min(1440, width < 600 ? width - 12 : Math.round(width * .94));
    const step = width < 720 ? 0 : offset * 22;
    return fit({x: (width-w)/2 + step, y: margin + step, width: w - step, height: height - margin - step - 2});
  }
  function layout(kind) {
    if (kind === "maximize") return {x: 0, y: 0, width, height: innerHeight};
    if (kind === "normal") return normal;
    const w = Math.floor((width - 24) / 2);
    return {x: kind === "left" ? 8 : width - w - 8, y: 8, width: w, height: height - 8};
  }
  function position(node, box) {
    Object.assign(node.style, {
      left: box.x + "px", top: box.y + "px", width: box.width + "px", height: box.height + "px"
    });
  }
  function applyLayout() {
    position(frame, layout(mode));
    frame.dataset.mode = mode;
    const label = mode === "maximize" ? "Restore size" : "Maximize window";
    zoom.title = label;
    zoom.setAttribute("aria-label", label);
    desktop.sync();
  }

  // Lay out the destination once. Interpolate only the composited layer between bounds.
  function transform(from, to) {
    return "translate(" + (from.x - to.x) + "px," + (from.y - to.y) + "px) scale(" +
      from.width / to.width + "," + from.height / to.height + ")";
  }
  function play(keys, duration, done) {
    motion?.cancel();
    if (reduced.matches || !frame.animate) {
      done?.();
      return;
    }
    const running = frame.animate(keys, {duration, easing: "cubic-bezier(.2,.78,.24,1)"});
    motion = running;
    running.onfinish = () => {
      if (motion !== running) return;
      motion = null;
      done?.();
    };
  }
  function hideMenu() {
    clearTimeout(hoverTimer);
    clearTimeout(leaveTimer);
    menu.hidden = true;
    zoom.setAttribute("aria-expanded", "false");
    title.setAttribute("aria-expanded", "false");
  }
  function showMenu(anchor, keyboard = false) {
    hideMenu();
    if (state !== "open" || drag) return;
    menu.hidden = false;
    anchor.setAttribute("aria-expanded", "true");
    const bounds = anchor.getBoundingClientRect();
    menu.style.left = clamp(bounds.left + bounds.width / 2 - menu.offsetWidth / 2, 6, width - menu.offsetWidth - 6) + "px";
    menu.style.top = Math.min(bounds.bottom + 5, innerHeight - menu.offsetHeight - 6) + "px";
    if (keyboard) menu.querySelector("button").focus();
  }
  function change(next) {
    hideMenu();
    if (state !== "open" || drag) return;
    const before = rect();
    motion?.cancel();
    if (next === "center") {
      customized = true;
      normal = fit({...normal, x:(width - normal.width) / 2, y:(height - normal.height) / 2});
      next = "normal";
    }
    mode = next;
    applyLayout();
    play([{transform: transform(before, rect())}, {transform: "none"}], 320);
  }
  function toggleZoom() {
    change(mode === "maximize" ? "normal" : "maximize");
  }
  function dismiss(next) {
    hideMenu();
    if (state !== "open" || drag) return;
    state = next;
    lastFocus = document.activeElement;
    const before = rect();
    motion?.cancel();
    frame.inert = true;
    const minimize = next === "minimize";
    desktop.deactivate(api);
    const bounds = rect();
    const target = minimize ? transform(icon(), bounds) :
      "translate(3%,3%) scale(.94)";

    play([{opacity:1, transform:transform(before,bounds)}, {opacity:0, transform:target}],
         minimize ? 370 : 175, () => {
           frame.style.visibility = "hidden";
           if (!minimize) desktop.closed(api);
         });
  }
  function reopen() {
    if (state === "open") return;
    const before = motion ? rect() : icon();
    motion?.cancel();
    frame.inert = false;
    frame.style.visibility = "";
    state = "open";
    const start = transform(before, rect());
    play([{opacity:0, transform:start}, {opacity:1, transform:"none"}], 330);
    (frame.contains(lastFocus) ? lastFocus : title).focus({preventScroll:true});
  }

  bar.querySelector(".btnClose").onclick = () => dismiss("close");
  bar.querySelector(".btnMinimize").onclick = () => dismiss("minimize");
  zoom.onclick = toggleZoom;
  title.onclick = e => {
    if (e.detail > 1) return;
    if (menu.hidden) showMenu(title, !e.detail);
    else hideMenu();
  };
  zoom.addEventListener("pointerenter", e => {
    if (e.pointerType === "mouse") hoverTimer = setTimeout(() => showMenu(zoom), 550);
  });
  zoom.onpointerleave = () => {
    clearTimeout(hoverTimer);
    if (zoom.getAttribute("aria-expanded") === "true") leaveTimer = setTimeout(hideMenu, 240);
  };
  menu.onpointerenter = () => clearTimeout(leaveTimer);
  menu.onpointerleave = () => {
    if (zoom.getAttribute("aria-expanded") === "true") leaveTimer = setTimeout(hideMenu, 280);
  };
  bar.oncontextmenu = e => {
    if (e.target.closest("#notifBtn")) return;
    e.preventDefault();
    showMenu(title);
  };
  menu.onclick = e => {
    const action = e.target.closest("button")?.dataset.action;
    if (!action) return;
    title.focus({preventScroll:true});
    if (action === "close" || action === "minimize") dismiss(action);
    else change(action === "restore" ? "normal" : action);
  };
  function outside(target) {
    if (!menu.contains(target) && !title.contains(target)) hideMenu();
    if (!bell?.contains(target)) notifications?.classList.remove("active");
  }
  function keydown(e) {
    if (e.defaultPrevented || drag) return;
    const sheet = e.target.ownerDocument.querySelector("#editProfileModal:not(.hidden)");
    if (e.key === "Escape" && sheet && (frame.contains(sheet) || e.target.ownerDocument !== document)) {
      sheet.querySelector("#closeModal").click();
      return;
    }
    if (e.key === "Escape" && !menu.hidden) {
      hideMenu();
      title.focus();
      return;
    }
    if (e.target.closest("input, textarea, select, [contenteditable=true]")) return;
    if (state !== "open") return;
    if (e.key === "Escape" && mode !== "normal") change("normal");
    if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.code === "KeyM") dismiss("minimize");
    else if (e.key === "ArrowUp") change("maximize");
    else if (e.key === "ArrowDown") change("normal");
    else return;
    e.preventDefault();
  }

  // Pointer capture keeps a drag alive outside the title bar, including on touch screens.
  const excluded = ".desk-controls, .notification-wrapper";
  bar.ondblclick = e => {
    if (!e.target.closest(excluded)) toggleZoom();
  };
  bar.addEventListener("dragstart", e => e.preventDefault());
  for (const edge of ["n","s","w","e","nw","ne","sw","se"]) {
    const handle = document.createElement("div");
    handle.className = "desk-grip";
    handle.dataset.edge = edge;
    handle.style.cursor = edge + "-resize";
    frame.append(handle);
  }
  frame.addEventListener("pointerdown", e => {
    const edge = e.target.dataset.edge;
    if (e.button || drag || !e.isPrimary || e.target.closest(excluded)) return;
    if (!edge && !bar.contains(e.target)) return;
    drag = {id:e.pointerId, x:e.clientX, y:e.clientY, original:layout(mode), edge, moving:false};
    // Capture on the original button so an ordinary click still opens its menu.
    (e.target.closest("button") || e.target).setPointerCapture(e.pointerId);
  });
  let raf;
  function updateDrag() {
    const {x,y,edge,original:b,px,py} = drag;
    const dx = px - x, dy = py - y;
    if (edge) {
      const left = edge.includes("w") ? clamp(b.x + dx,0,b.x + b.width - minWidth) : b.x;
      const top = edge.includes("n") ? clamp(b.y + dy,0,b.y + b.height - minHeight) : b.y;
      const right = edge.includes("e") ? clamp(b.x + b.width + dx,left + minWidth,width) : b.x + b.width;
      const bottom = edge.includes("s") ? clamp(b.y + b.height + dy,top + minHeight,height) : b.y + b.height;
      normal = {x:left, y:top, width:right-left, height:bottom-top};
      applyLayout();
    } else {
      normal = fit({...b,x:b.x+dx,y:b.y+dy});
      frame.style.transform = "translate3d(" + (normal.x-b.x) + "px," + (normal.y-b.y) + "px,0)";
      const snap = py < 9 ? "maximize" : !canTile() ? null : px < 12 ? "left" : px > width-12 ? "right" : null;
      preview.hidden = !snap;
      if (snap) position(preview, layout(snap));
      drag.snap = snap;
    }
  }
  frame.addEventListener("pointermove", e => {
    if (e.pointerId !== drag?.id) return;
    if (!drag.moving) {
      if (Math.hypot(e.clientX-drag.x,e.clientY-drag.y) < 5) return;
      customized = true;
      drag.moving = true;
      motion?.cancel();
      hideMenu();
      frame.classList.add("dragging");
      if (mode !== "normal" && !drag.edge) {
        const ratio = (drag.x-drag.original.x)/drag.original.width;
        normal = fit({...normal, x:drag.x-ratio*normal.width, y:drag.y-24});
        drag.original = normal;
        position(frame, normal);
      }
      mode = "normal";
      frame.dataset.mode = mode;
    }
    drag.px = e.clientX;
    drag.py = e.clientY;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(updateDrag);
  });
  function finish(e) {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    cancelAnimationFrame(raf);
    if (drag.moving) {
      updateDrag();
      frame.style.transform = "";
      frame.classList.remove("dragging");
      preview.hidden = true;
      applyLayout();
      frame.addEventListener("click", suppress, {once:true, capture:true});
      setTimeout(() => frame.removeEventListener("click", suppress, true), 0);
    }
    const snap = drag.snap;
    drag = null;
    if (snap && e?.type === "pointerup") change(snap);
  }
  function suppress(e) { e.stopPropagation(); }
  for (const event of ["pointerup","pointercancel","lostpointercapture"]) frame.addEventListener(event, finish);
  function reflow() {
    finish();
    hideMenu();
    motion?.cancel();
    motion = null;
    if (state === "close") {
      desktop.closed(api);
      frame.style.visibility = "hidden";
      if (!frame.isConnected) return;
    }
    if (state === "minimize") frame.style.visibility = "hidden";
    measure();
    normal = customized ? fit(normal) : initial();
    if (!canTile() && (mode === "left" || mode === "right")) mode = "normal";
    applyLayout();
  }
  const api = {
    frame, item, menu, reopen, outside, keydown, reflow,
    get state() { return state; },
    get mode() { return mode; },
    blur() { finish(); outside(null); },
    destroy() { motion?.cancel(); hideMenu(); preview.remove(); menu.remove(); frame.remove(); }
  };
  reflow();
  play([{opacity:.2, transform:offset ? transform(icon(), rect()) : "translate(2.5%,5%) scale(.95)"},
        {opacity:1, transform:"none"}], 345);
  return api;
}
