(() => {
  const stack = document.querySelector(".toast-stack");
  // A secondary app runs in a same-origin iframe. Let the desktop own its toast
  // so that the notice stays visible when the user moves or minimizes the app.
  function present(toast) {
    if (window !== window.top && window.top.trinityNotify) {
      window.top.trinityNotify(toast.querySelector("p").textContent, toast.classList[1]);
      toast.remove();
      return;
    }
    let timer;
    function dismiss() {
      clearTimeout(timer);
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) return toast.remove();
      toast.classList.add("leaving");
      setTimeout(() => toast.remove(), 210);
    }
    function schedule() {
      clearTimeout(timer);
      if (!toast.matches(":hover, :focus-within")) {
        timer = setTimeout(dismiss, toast.classList.contains("error") ? 8000 : 3800);
      }
    }
    toast.querySelector("button").onclick = dismiss;
    for (const event of ["pointerenter", "focusin"]) {
      toast.addEventListener(event, () => clearTimeout(timer));
    }
    for (const event of ["pointerleave", "focusout"]) {
      toast.addEventListener(event, schedule);
    }
    schedule();
  }

  window.trinityNotify = (text, level = "success") => {
    const toast = document.createElement("div");
    toast.classList.add("toast", level);
    toast.setAttribute("role", level === "error" ? "alert" : "status");
    const body = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = "TrinityEd";
    const message = document.createElement("p");
    message.textContent = text;
    const dismiss = document.createElement("button");
    dismiss.type = "button";
    dismiss.setAttribute("aria-label", "Dismiss notification");
    dismiss.textContent = "×";
    body.append(title, message);
    toast.append(body, dismiss);
    stack.append(toast);
    present(toast);
  };
  stack.querySelectorAll(".toast").forEach(present);
})();
