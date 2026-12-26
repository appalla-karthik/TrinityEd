// The first view is server rendered. Other apps keep their own DOM, forms,
// charts and scripts in same-origin documents, with window chrome in this desktop.
export function startDesktop(createWindow) {
  const primary = document.querySelector(".desktop-window");
  const dock = document.querySelector("#dock");
  if (!primary || !dock) return;
  const host = primary.parentElement;
  const exit = dock.querySelector(".dock-exit");
  const shortcuts = new Map();
  const apps = new Map();
  const stack = [];
  let serial = 0;
  let lastHidden, intended;
  const path = link => new URL(link, location.href).pathname;
  const front = () => stack.at(-1);
  const desktop = {sync, deactivate, closed};
  for (const item of dock.querySelectorAll(".app:not(.dock-exit)")) {
    shortcuts.set(path(item.querySelector("a").href), item);
  }

  function addShortcut(url, name, src) {
    const item = dock.querySelector(".app:not(.dock-exit)").cloneNode(true);
    item.className = "app";
    item.querySelector("a").removeAttribute("aria-current");
    item.querySelector("a").href = url;
    item.querySelector(".tooltip").textContent = name;
    item.querySelector("img").src = src;
    item.dataset.temporary = "true";
    exit.before(item);
    shortcuts.set(url, item);
    window.trinityDock.measure();
    return item;
  }
  function sync() {
    const active = front();
    for (const app of apps.values()) {
      const current = app === active;
      app.frame.classList.toggle("front", current);
      app.frame.style.zIndex = 10 + stack.indexOf(app);
      app.item.classList.toggle("active", current);
      app.item.classList.toggle("running", app.state !== "close");
      app.item.classList.toggle("minimized", app.state === "minimize");
      const link = app.item.querySelector("a");
      if (current) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    window.trinityDock.autoHide(active?.mode === "maximize");
  }
  function focus(app) {
    if (!app) return;
    intended = app.url;
    if (app === front()) return;
    front()?.blur();
    const index = stack.indexOf(app);
    if (index >= 0) stack.splice(index, 1);
    stack.push(app);
    app.reopen();
    sync();
    document.title = app.name;
    if (location.pathname !== app.url) history.replaceState(null, "", app.url);
  }
  function deactivate(app) {
    lastHidden = app;
    const index = stack.indexOf(app);
    if (index >= 0) stack.splice(index, 1);
    sync();
    // Keep the shrinking window above the next one until its animation ends.
    app.frame.style.zIndex = 800;
    if (front()) {
      document.title = front().name;
      history.replaceState(null, "", front().url);
    }
  }
  function closed(app) {
    if (app.frame === primary) return;
    if (lastHidden === app) lastHidden = null;
    apps.delete(app.url);
    app.destroy();
    if (app.item.dataset.temporary) {
      app.item.remove();
      shortcuts.delete(app.url);
      window.trinityDock.measure();
    }
  }
  function mount(frame, item, url, name) {
    const app = createWindow(frame, item, desktop, stack.length ? (stack.length-1)%3+1 : 0);
    Object.assign(app, {url, name});
    apps.set(url, app);
    frame.addEventListener("pointerdown", () => focus(app), true);
    frame.addEventListener("focusin", () => focus(app));
    // A slow request must not cover the window chosen more recently.
    if (front() && url !== intended) {
      stack.unshift(app);
      sync();
    } else focus(app);
    return app;
  }

  const rootTitle = primary.querySelector(".windowTitle");
  const rootItem = shortcuts.get(location.pathname) || addShortcut(
    location.pathname, rootTitle.innerText.trim(), rootTitle.querySelector("img").src
  );
  mount(primary, rootItem, location.pathname, document.title);

  function open(url, item) {
    intended = url;
    const existing = apps.get(url);
    if (existing) {
      focus(existing);
      return;
    }
    if (item.classList.contains("loading")) return;
    item.classList.add("loading");
    item.setAttribute("aria-busy", "true");
    const frame = document.createElement("section");
    frame.className = "desktop-window loading";
    const iframe = document.createElement("iframe");
    iframe.title = item.querySelector(".tooltip").textContent;
    const suffix = "-" + ++serial;
    let app;
    iframe.onload = () => {
      if (!frame.isConnected) return;
      item.classList.remove("loading");
      item.removeAttribute("aria-busy");
      const doc = iframe.contentDocument;
      const bar = doc?.querySelector(".desk-bar");
      const menu = doc?.querySelector(".deskActions");
      if (!bar || !menu || !doc.querySelector("#macContent")) {
        // Expired sessions and non-window responses belong in the top-level tab.
        if (app) app.destroy();
        else frame.remove();
        location.assign(url);
        return;
      }
      if (!app) {
        for (const el of [menu, ...bar.querySelectorAll("[id]")]) el.id += suffix;
        for (const button of bar.querySelectorAll("[aria-controls]")) button.setAttribute("aria-controls",menu.id);
        frame.setAttribute("aria-labelledby",bar.querySelector(".windowTitle").id);
        frame.prepend(bar, menu);
        frame.classList.remove("loading");
        if (item.dataset.temporary) {
          const label = bar.querySelector(".windowTitle span").textContent;
          item.querySelector(".tooltip").textContent = doc.title.split("|")[0].trim() || label;
          iframe.title = label;
        }
        app = mount(frame, item, url, doc.title);
      } else {
        // A form submission replaced the app document, not its window.
        const notifications = doc.querySelector(".notification-dropdown");
        if (notifications) frame.querySelector(".notification-dropdown")?.replaceChildren(...notifications.childNodes);
      }
      doc.addEventListener("pointerdown", () => { focus(app); app.outside(null); }, true);
      doc.addEventListener("focusin", () => focus(app));
      doc.addEventListener("keydown", handleKey);
      doc.addEventListener("click", handleLink);
    };
    iframe.src = url;
    frame.append(iframe);
    host.append(frame);
  }

  function handleLink(e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target.closest("a[href]");
    if (!link || link.target || link.hasAttribute("download") || link.origin !== location.origin) return;
    if (link.hash || link.getAttribute("href").startsWith("#")) return;
    const url = link.pathname;
    let item = shortcuts.get(url);
    if (!item && /^\/(students|student\/\d+|mentor_dashboard\/\d+)\/$/.test(url)) {
      const list = url === "/students/";
      item = addShortcut(url, list ? "Students" : link.innerText.trim() || "Student",
        list ? "/static/img/student.png" : "/static/img/StudentDashboard.png");
    }
    if (!item || url === "/") return;
    e.preventDefault();
    open(url, item);
  }
  function handleKey(e) {
    if (e.key === "Escape" && !front() && lastHidden) {
      focus(lastHidden);
      return;
    }
    front()?.keydown(e);
  }
  document.addEventListener("click", handleLink);
  document.addEventListener("pointerdown", e => front()?.outside(e.target), true);
  document.addEventListener("keydown", handleKey);
  window.addEventListener("blur", () => front()?.blur());
  window.addEventListener("resize", () => {
    for (const app of apps.values()) app.reflow();
  });
}
