(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const activity = JSON.parse(byId("studentActivity").textContent);
  const today = new Date();
  const longDate = new Intl.DateTimeFormat("en-US", { weekday: "long", month: "long", day: "numeric" });
  const shortDate = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
  byId("dashboardDate").textContent = longDate.format(today);

  const sheet = byId("editProfileModal");
  const edit = byId("editProfileBtn");
  edit.addEventListener("click", event => {
    event.preventDefault();
    sheet.classList.remove("hidden");
    byId("macContent").inert = true;
    sheet.querySelector('[name="student_name"]').focus();
  });
  function closeSheet() {
    sheet.classList.add("hidden");
    byId("macContent").inert = false;
    sheet.querySelector("form").reset();
    edit.focus({ preventScroll: true });
  }
  byId("closeModal").addEventListener("click", closeSheet);
  sheet.addEventListener("click", event => {
    if (event.target === sheet) closeSheet();
  });

  // Session timestamps include a timezone. Group them by the viewer's local day.
  const calendar = byId("calendarDays");
  const sessions = new Map();
  for (const session of activity.sessions) {
    const time = new Date(session.date);
    const key = time.toDateString();
    if (!sessions.has(key)) sessions.set(key, []);
    const clock = time.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
    sessions.get(key).push(clock + " · " + session.label);
  }

  let selected = today;
  function selectDay(date) {
    selected = date;
    for (const day of calendar.children) {
      day.setAttribute("aria-pressed", Number(day.value) === date.getDate());
    }
    const key = date.toDateString();
    const when = key === today.toDateString() ? "today" : "on " + shortDate.format(date);
    byId("daySessions").textContent = sessions.has(key)
      ? "Counselling · " + sessions.get(key).join(" / ")
      : "No sessions " + when;
  }
  function showMonth(date) {
    const year = date.getFullYear();
    const month = date.getMonth();
    const last = new Date(year, month + 1, 0).getDate();
    byId("monthLabel").textContent = date.toLocaleDateString("en-US", { month: "long", year: "numeric" });
    calendar.replaceChildren();
    for (let number = 1; number <= last; number++) {
      const day = new Date(year, month, number);
      const key = day.toDateString();
      const button = document.createElement("button");
      button.type = "button";
      button.value = button.textContent = number;
      if (number === 1) button.style.gridColumnStart = day.getDay() + 1;
      if (key === today.toDateString()) button.setAttribute("aria-current", "date");
      if (sessions.has(key)) button.classList.add("session-day");
      button.setAttribute("aria-label", longDate.format(day) + (sessions.has(key) ? ", counselling" : ""));
      button.addEventListener("click", () => selectDay(day));
      calendar.append(button);
    }
    selectDay(date);
  }
  byId("prevMonth").onclick = () => showMonth(new Date(selected.getFullYear(), selected.getMonth() - 1, 1));
  byId("nextMonth").onclick = () => showMonth(new Date(selected.getFullYear(), selected.getMonth() + 1, 1));
  byId("todayBtn").onclick = () => showMonth(today);
  showMonth(today);

  const canvas = byId("trendPlot");
  const empty = document.querySelector(".student-space .no-records");
  const tabs = document.querySelectorAll(".student-space [data-chart]");
  let chart;
  function renderTrend(key) {
    chart?.destroy();
    tabs.forEach(tab => tab.setAttribute("aria-pressed", tab.dataset.chart === key));
    const records = activity[key];
    const attendance = key === "attendance";
    const title = attendance ? "Attendance" : "Test scores";
    const values = records.map(record => record.value);
    // The records are calendar dates, not UTC instants.
    const labels = records.map(record => shortDate.format(new Date(record.date + "T12:00:00")));
    canvas.hidden = !records.length || !window.Chart;
    empty.hidden = !canvas.hidden;
    byId("chartRange").textContent = records.length ? "Updated " + labels.at(-1) : "";
    if (canvas.hidden) {
      empty.querySelector("strong").textContent = records.length ? "Chart unavailable" : (attendance ? "No attendance records yet" : "No test scores yet");
      empty.querySelector("p").textContent = records.length ? "Reload to try again." : "Your chart will appear when records are added.";
      return;
    }
    const percent = value => Number(value.toFixed(1)) + "%";
    canvas.setAttribute("aria-label", title + ". " + labels.map((day, i) => day + ", " + percent(values[i])).join(". "));
    const series = attendance ? {
      borderColor: "#1677ff", borderWidth: 3, cubicInterpolationMode: "monotone",
      pointBackgroundColor: "#1677ff", pointBorderColor: "#fff", pointBorderWidth: 2,
      pointRadius: 4, pointHoverRadius: 6, fill: true,
      backgroundColor: ({ chart }) => {
        const area = chart.chartArea;
        if (!area) return "transparent";
        const gradient = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
        gradient.addColorStop(0, "#2787ff4d");
        gradient.addColorStop(1, "#2787ff04");
        return gradient;
      }
    } : {
      backgroundColor: "#9271fa", hoverBackgroundColor: "#7349ec", borderRadius: 7, maxBarThickness: 38
    };
    chart = new Chart(canvas, {
      type: attendance ? "line" : "bar",
      data: { labels, datasets: [{ data: values, label: title, ...series }] },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 340, easing: "easeOutCubic" },
        interaction: { intersect: false, mode: "index" },
        color: "#66748c",
        plugins: {
          legend: { display: false },
          tooltip: {
            displayColors: false, padding: 11, cornerRadius: 10,
            callbacks: { label: item => records[item.dataIndex].label + " · " + percent(item.parsed.y) }
          }
        },
        scales: {
          x: {
            offset: !attendance || records.length === 1, border: { display: false },
            grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 14, padding: 8 }
          },
          y: {
            min: attendance ? Math.max(0, Math.floor((Math.min(...values) - 5) / 10) * 10) : 0,
            max: 100, border: { display: false, dash: [4, 4] },
            grid: { color: "#e2e8f2", drawTicks: false },
            ticks: { maxTicksLimit: 6, padding: 9, callback: percent }
          }
        }
      }
    });
  }
  tabs.forEach(tab => tab.onclick = () => {
    if (tab.getAttribute("aria-pressed") !== "true") renderTrend(tab.dataset.chart);
  });
  renderTrend(activity.attendance.length || !activity.scores.length ? "attendance" : "scores");
})();
