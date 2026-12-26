(() => {
  if (window !== top) return;
  const dock = document.querySelector("#dock");
  if (!dock) return;
  const edge = document.createElement("div");
  edge.className = "dock-edge";
  edge.hidden = true;
  document.body.append(edge);

  const motion = matchMedia("(prefers-reduced-motion: no-preference) and (hover:hover) and (pointer:fine)");
  let items, centers, size, extent, animation, cursor, lastTick, hideTimer;
  let amount = [];
  function measure() {
    items = Array.from(dock.querySelectorAll(".app"));
    const available = innerWidth - (innerWidth <= 540 ? 40 : 58);
    size = Math.max(40, Math.min(70, Math.floor(available / items.length)));
    dock.classList.toggle("overflowing", size * items.length > available);
    dock.style.setProperty("--size", size + "px");
    extent = dock.offsetWidth;
    const left = (innerWidth - extent) / 2;
    centers = items.map(item => left + item.offsetLeft + size / 2);
    amount = items.map(() => 0);
    cursor = null;
    paint();
  }

  // Work from the resting centers. Measuring magnified icons would feed movement
  // back into the calculation and make the pointer jump between neighbors.
  function paint() {
    const spread = amount.reduce((sum, n) => sum + n, 0);
    let offset = -spread / 2;
    dock.style.setProperty("--spread", 1 + spread / extent);
    items.forEach((item, index) => {
      const extra = amount[index];
      const scale = 1 + extra / size;
      item.style.transform = "translateX(" + (offset + extra / 2) + "px)";
      item.firstElementChild.style.transform = "translateY(" + (-extra * .34) + "px) scale(" + scale + ")";
      item.style.setProperty("--inverse", 1 / scale);
      offset += extra;
    });
  }
  function tick(now) {
    animation = 0;
    const blend = 1 - Math.exp(-Math.min(now - lastTick, 50) / 49);
    lastTick = now;
    let moving = false;
    const max = Math.max(0, Math.min(25, (innerWidth - extent - 8) / 4));
    centers.forEach((center, i) => {
      const distance = cursor === null ? 1 : Math.min(1, Math.abs(cursor - center) / (2.55 * size));
      const goal = max * (1 + Math.cos(distance * Math.PI)) / 2;
      if (Math.abs(goal - amount[i]) < .04) amount[i] = goal;
      else {
        amount[i] += (goal - amount[i]) * blend;
        moving = true;
      }
    });
    paint();
    if (moving) animation = requestAnimationFrame(tick);
  }
  function magnify(x) {
    cursor = x;
    if (!animation) {
      lastTick = performance.now() - 8;
      animation = requestAnimationFrame(tick);
    }
  }
  function concealSoon(delay = 450) {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (!dock.matches(":hover, :has(:focus-visible)")) dock.classList.remove("revealed");
    }, delay);
  }
  function reveal() {
    if (edge.hidden) return;
    dock.classList.add("revealed");
    concealSoon(2100);
  }
  function autoHide(enabled) {
    if (enabled === !edge.hidden) return;
    edge.hidden = !enabled;
    dock.classList.toggle("tucked", enabled);
    dock.classList.remove("revealed");
    if (enabled && dock.matches(":hover")) reveal();
    if (enabled) magnify(null);
  }
  edge.onpointerenter = edge.onpointerdown = reveal;
  dock.addEventListener("pointermove", e => {
    if (!dock.classList.contains("overflowing") && motion.matches && e.pointerType === "mouse") magnify(e.clientX);
  });
  dock.onpointerenter = () => clearTimeout(hideTimer);
  dock.onpointerleave = () => { magnify(null); concealSoon(); };
  dock.addEventListener("focusin", reveal);
  dock.addEventListener("focusout", () => concealSoon());
  dock.addEventListener("click", e => {
    const item = e.target.closest(".app");
    if (!item) return;
    if (motion.matches) item.querySelector("img").animate(
      [{translate:"0 0"}, {translate:"0 -14px", offset:.36}, {translate:"0 0"}],
      {duration:380, easing:"ease-in-out"}
    );
    if (item.classList.contains("dock-exit")) return;
    if (!document.querySelector(".desktop-window")) {
      items.forEach(other => other.classList.toggle("active", other === item));
    }
  });
  window.addEventListener("blur", () => magnify(null));
  window.addEventListener("resize", measure);
  motion.addEventListener("change", measure);
  measure();
  window.trinityDock = {measure, autoHide, reveal};
})();
