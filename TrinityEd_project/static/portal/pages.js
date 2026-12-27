(() => {
  "use strict";
  const root = document.querySelector(".portal");
  const find = selector => root.querySelector(selector);
  async function post(url, data) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "X-CSRFToken": find("[name=csrfmiddlewaretoken]").value,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(data)
    });
    if (!response.ok) throw new Error("Request failed");
    return response.json();
  }

  const inbox = find("#inbox");
  if (inbox) {
    const markAll = find("#markAllRead");
    root.addEventListener("click", async event => {
      const button = event.target.closest("button");
      if (!button || !button.matches("#markAllRead,[data-read-one]")) return;
      const rows = button === markAll ? [...inbox.querySelectorAll("[data-record]")] : [button.closest("[data-record]")];
      const buttons = root.querySelectorAll("#markAllRead,[data-read-one]");
      buttons.forEach(item => item.disabled = true);
      try {
        const result = await post(inbox.dataset.read, { ids: rows.map(row => Number(row.dataset.record)) });
        if (result.status !== "success") throw new Error();
        rows.forEach(item => item.remove());
        window.trinityNotify(button === markAll ? "All alerts marked as read." : "Alert marked as read.");
        inbox.querySelector("input[type=search]").dispatchEvent(new Event("input"));
      } catch {
        window.trinityNotify("Couldn’t update alerts. Please try again.", "error");
      } finally {
        const count = inbox.querySelectorAll("[data-record]").length;
        find("#alertCount").textContent = count;
        find("#clear").hidden = count > 0;
        buttons.forEach(item => item.disabled = !count);
      }
    });
  }

  const day = find("#sessionDate");
  if (day) {
    const now = new Date();
    day.querySelector("b").textContent = now.toLocaleDateString("en-US", { month: "short" });
    day.querySelector("span").textContent = now.getDate();
    day.dateTime = now.toISOString();
  }

  const collection = find(".collection");
  if (collection) {
    const paid = Number(collection.dataset.paid);
    const ratio = paid / (paid + Number(collection.dataset.pending));
    collection.querySelector("strong").textContent = ratio.toLocaleString("en-US", { style: "percent", maximumFractionDigits: 1 });
    collection.querySelector("progress").value = 100 * ratio;
    collection.hidden = false;
  }

  const layouts = root.querySelectorAll("[data-layout]");
  for (const button of layouts) {
    button.onclick = () => {
      layouts.forEach(item => item.setAttribute("aria-pressed", item === button));
      find(".books").classList.toggle("list-mode", button.dataset.layout === "list");
    };
  }

  const booking = find("#counsellingForm");
  if (booking) {
    const field = booking.elements.scheduled_time;
    const now = new Date();
    field.min = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0,16);
    find("#timeZone").textContent = "(" + Intl.DateTimeFormat().resolvedOptions().timeZone + ")";
    // The booking endpoint reads UTC. Preserve the local value in the visible input.
    booking.addEventListener("formdata", event => {
      if (field.value) event.formData.set("scheduled_time", new Date(field.value).toISOString().slice(0,16));
    });
  }
  for (const row of root.querySelectorAll(".appointment")) {
    const time = row.querySelector("time");
    const date = new Date(time.dateTime);
    time.textContent = date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    row.querySelector("b").textContent = date.toLocaleString("en-US", { month: "short" });
    row.querySelector(".date-stamp").lastChild.textContent = date.getDate();
    const cancel = row.querySelector("[data-cancel]");
    cancel.onclick = async () => {
      if (!confirm("Cancel this counselling session?")) return;
      cancel.disabled = true;
      try {
        const result = await post(cancel.dataset.cancel, {});
        if (!result.success) throw new Error();
        row.remove();
        const remaining = root.querySelectorAll(".appointment").length;
        find("#sessionCount").textContent = remaining;
        find("#noSessions").hidden = remaining > 0;
        window.trinityNotify("Session cancelled.");
      } catch {
        window.trinityNotify("Couldn’t cancel. Please try again.", "error");
        cancel.disabled = false;
      }
    };
  }

  const chat = find("[data-chat]");
  if (chat) {
    const form = find(".composer");
    const input = find("#messageInput");
    const send = form.querySelector("button");
    const log = find("[role=log]");
    const scroll = find(".chat-scroll");
    const history = [];
    function bubble(text, style) {
      const message = document.createElement("p");
      message.className = style;
      message.textContent = text;
      log.append(message);
      scroll.scrollTop = scroll.scrollHeight;
      return message;
    }
    for (const button of chat.querySelectorAll(".suggestions button")) {
      button.onclick = () => {
        input.value = button.lastChild.textContent;
        form.requestSubmit();
      };
    }
    form.onsubmit = async event => {
      event.preventDefault();
      const message = input.value.trim();
      if (!message || send.disabled) return;
      find(".suggestions").hidden = true;
      find(".ai-intro").hidden = true;
      send.disabled = true;
      input.value = "";
      bubble(message, "sent");
      const pending = bubble("Thinking…", "muted");
      try {
        const { reply } = await post(chat.dataset.chat, { message, history });
        pending.className = "";
        pending.textContent = reply;
        history.push({ role: "user", content: message }, { role: "model", content: reply });
      } catch {
        pending.textContent = "AI counsellor is unavailable. Try again later or book a mentor session.";
        if (!input.value) input.value = message;
      } finally {
        scroll.scrollTop = scroll.scrollHeight;
        send.disabled = false;
      }
    };
  }

  find("#exportBtn")?.addEventListener("click", () => {
    const rows = [["Metric", "Value"]];
    for (const item of root.querySelectorAll(".metric,.entry")) {
      rows.push([item.querySelector("h2,strong").textContent, item.querySelector("p,.push").textContent]);
    }
    const quote = value => '"' + value.replace(/^\s*[=+\-@]/, "'$&").replaceAll('"', '""') + '"';
    const csv = rows.map(row => row.map(quote).join(",")).join("\r\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    link.download = "performance.csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  const palette = {
    blue: "#187bff", green: "#15b992", purple: "#8966f6",
    scores: ["#18bb94", "#609bff", "#ffac46"],
    risk: ["#e74b64", "#fc8950", "#ffbf41", "#39bda5", "#60a4ff"]
  };
  function initializePanels(scope) {
    const date = scope.querySelector("#mentorDate");
    if (date) date.textContent = new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });

    // Reuse the column headings as labels when tables collapse into narrow rows.
    for (const table of scope.querySelectorAll("table")) {
      const headings = Array.from(table.tHead.rows[0].cells, cell => cell.textContent);
      for (const row of table.tBodies[0].rows) {
        if (row.cells.length !== headings.length) continue;
        Array.from(row.cells).forEach((cell, i) => cell.dataset.label = headings[i]);
      }
      table.classList.add("responsive");
    }

    for (const group of scope.querySelectorAll(".filterable")) {
      const search = group.querySelector("[type=search]");
      const select = group.querySelector("select:not([name=mentor])");
      const buttons = group.querySelectorAll("[data-filter]");
      function filter() {
        const category = select?.value || group.querySelector("[data-filter][aria-pressed=true]")?.dataset.filter;
        const query = search.value.trim().toLowerCase();
        const rows = group.querySelectorAll("[data-record]");
        let matches = 0;
        for (const row of rows) {
          row.hidden = (category && category !== row.dataset.record) || !(row.dataset.search ?? row.textContent).toLowerCase().includes(query);
          if (!row.hidden) matches++;
        }
        group.querySelector(".no-match").hidden = !rows.length || matches > 0;
      }
      search.oninput = filter;
      select?.addEventListener("change", filter);
      for (const button of buttons) {
        button.onclick = () => {
          buttons.forEach(item => item.setAttribute("aria-pressed", item === button));
          filter();
        };
      }
    }

    for (const canvas of scope.querySelectorAll(".graph canvas[data-labels]")) {
      const { kind, color, unit } = canvas.dataset;
      const labels = JSON.parse(canvas.dataset.labels);
      const data = JSON.parse(canvas.dataset.values);
      const pie = kind === "doughnut";
      const line = kind === "line";
      const format = value => unit === "₹" ? "₹" + value.toLocaleString("en-IN") : Number(value.toFixed(3)) + unit;
      if (!data.length || (pie && !data.some(Boolean)) || !window.Chart) {
        canvas.hidden = true;
        const empty = canvas.nextElementSibling;
        empty.hidden = false;
        if (!window.Chart) empty.textContent = "Chart unavailable";
        continue;
      }
      canvas.setAttribute("aria-label", canvas.getAttribute("aria-label") + ". " +
        labels.map((label, i) => label + " " + format(data[i])).join(", "));
      const ink = palette[color];
      const series = line ? {
        fill: true, borderColor: ink, borderWidth: 3, pointRadius: 4, pointBorderWidth: 2,
        pointBackgroundColor: ink, pointBorderColor: "white", cubicInterpolationMode: "monotone",
        backgroundColor: ({chart}) => {
          const fill = chart.ctx.createLinearGradient(0,0,0,chart.height);
          fill.addColorStop(0,ink + "50");
          fill.addColorStop(1,ink + "02");
          return fill;
        }
      } : { backgroundColor: ink, borderRadius: pie ? 4 : 8, maxBarThickness: 48 };
      new Chart(canvas, {
        type: kind,
        data: { labels, datasets: [{ data, ...series }] },
        options: {
          responsive: true, maintainAspectRatio: false, cutout: pie ? "70%" : undefined,
          animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 330 },
          plugins: {
            legend: { display: pie, position: "bottom", labels: { usePointStyle: true, boxHeight: 8, padding: 14 } },
            tooltip: { callbacks: { label: item => format(item.raw) }, displayColors: false }
          },
          scales: pie ? {} : {
            x: { grid: { display: false }, border: { display: false }, offset: !line || data.length < 2,
                 ticks: { maxRotation: 0, autoSkipPadding: 12, callback(value) {
                   const text = this.getLabelForValue(value);
                   return text.length > 16 ? text.slice(0,15) + "…" : text;
                 } } },
            y: { beginAtZero: true, max: unit === "%" ? 100 : undefined,
                 grid: { color: "#e3e9f3" }, border: { display: false, dash: [4,4] },
                 ticks: { maxTicksLimit: 6, callback: format } }
          }
        }
      });
    }
  }
  initializePanels(root);
  root.addEventListener("portal:refresh", event => initializePanels(event.target));
})();
