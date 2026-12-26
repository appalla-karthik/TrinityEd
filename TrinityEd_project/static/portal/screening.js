(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const panel = $("screening");
  const overview = document.querySelector(".mentor-overview");
  const endpoint = panel.dataset.url;
  const student = $("screenStudent");
  const form = $("academicForm");
  const importForm = $("importForm");
  const csrf = form.elements.csrfmiddlewaretoken.value;
  const signed = x => (x > 0 ? "+" : "") + x.toFixed(3);
  const display = v => typeof v === "boolean" ? (v ? "Yes" : "No") : String(v);
  let revision, confirmation, importToken, timer, prediction;
  let version = 0, comparisonVersion = 0, csvVersion = 0;

  async function request(id, data) {
    const url = id ? endpoint + "?student_id=" + encodeURIComponent(id) : endpoint;
    const response = await fetch(url, data ? { method: "POST", headers: { "X-CSRFToken": csrf }, body: data } : {});
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Screening unavailable. Check your session and try again.");
    }
    const json = await response.json();
    if (!response.ok) throw new Error(json.error || "Cannot load the screening.");
    return json;
  }

  function status(message) {
    resetSearch();
    $("prediction").hidden = true;
    $("waiting").hidden = false;
    $("screenHint").textContent = message;
    confirmation = null;
    prediction = null;
    $("saveScreen").disabled = true;
  }

  function element(tag, text, style) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (style) node.className = style;
    return node;
  }

  function factors(target, rows, global = false) {
    const scale = Math.max(.001, ...rows.map(row => global ? row.global_mean : Math.abs(row.effect)));
    target.replaceChildren();
    for (const row of rows) {
      const value = global ? row.global_mean : row.effect;
      const item = element("div", null, "factor " + (global ? "global" : value < 0 ? "lower" : "higher"));
      const caption = element("div", null, "factor-label");
      caption.append(element("span", row.label + (global ? "" : " · " + display(row.value))),
                     element("b", global ? value.toFixed(3) : signed(value)));
      const track = element("div", null, "shap-track");
      const bar = element("span");
      bar.style.width = (global ? 100 : 50) * Math.abs(value) / scale + "%";
      track.append(bar);
      item.append(caption, track);
      target.append(item);
    }
  }

  function waterfall(base, ranked) {
    const target = $("waterfall");
    target.replaceChildren();
    const steps = ranked.slice(0, 6);
    steps.push({label: "Remaining " + (ranked.length - 6) + " factors",
                effect: ranked.slice(6).reduce((sum, f) => sum + f.effect, 0)});
    const points = [base];
    for (const step of steps) points.push(points.at(-1) + step.effect);
    const min = Math.min(...points);
    const range = Math.max(...points) - min || 1;
    const position = x => 3 + 94 * (x - min) / range;
    const endpoint = (label, x) => {
      const node = element("div", null, "factor-label");
      node.append(element("strong", label), element("b", signed(x)));
      target.append(node);
    };
    endpoint("Baseline", base);
    steps.forEach(({label, effect}, i) => {
      const start = position(points[i]);
      const end = position(points[i + 1]);
      const step = element("div", null, "fall-step " + (effect < 0 ? "lower" : "higher"));
      const caption = element("div", null, "factor-label");
      caption.append(element("span", label), element("b", signed(effect)));
      const bar = element("div");
      bar.style.left = Math.min(start, end) + "%";
      bar.style.width = Math.abs(start - end) + "%";
      step.style.setProperty("--end", end + "%");
      step.append(caption, bar);
      target.append(step);
    });
    endpoint("Final log-odds", points.at(-1));
  }

  function render(result, state) {
    prediction = result;
    panel.dispatchEvent(new CustomEvent("screening:result", {detail:result}));
    resetSearch(result);
    $("waiting").hidden = true;
    $("prediction").hidden = false;
    $("screenState").textContent = state;
    $("screenScore").textContent = result.risk_score.toFixed(2);
    $("scoreTerm").textContent = "Semester " + result.semester;
    $("screenLevel").textContent = result.risk_level + " risk";
    $("screenDecision").textContent = result.flagged ? "Flagged for mentor review" : "Below review threshold";
    $("screenCutoff").textContent = "Review cutoff " + Math.round(result.threshold * 100) + " / 100";
    const ring = panel.querySelector(".score-ring");
    ring.classList.toggle("flagged", result.flagged);
    ring.style.setProperty("--score", result.risk_score + "%");
    $("saveScreen").hidden = student.value === "demo" || state === "Saved";
    $("saveScreen").disabled = !confirmation;
    const ranked = [...result.factors].sort((a,b) => Math.abs(b.effect) - Math.abs(a.effect));
    const up = ranked.find(f => f.effect > .0005);
    const down = ranked.find(f => f.effect < -.0005);
    const phrase = (f, direction) => f ? f.label + " (" + display(f.value) + ") " + direction + " the score most." : "";
    $("narrative").textContent = [phrase(up,"raised"), phrase(down,"lowered")].filter(Boolean).join(" ");
    factors($("topEffects"), ranked.slice(0,4));
    waterfall(result.baseline, ranked);
    factors($("allEffects"), ranked);
    const sum = result.log_odds - result.baseline;
    $("equation").textContent = "Base " + result.baseline.toFixed(3) + " " + signed(sum) +
      " = " + result.log_odds.toFixed(3) + " log-odds. Applying the logistic function gives " +
      result.risk_score.toFixed(2) + " / 100. Exact interventional SHAP uses " + result.training_size +
      " training rows. Values shown are rounded.";
    $("globalNote").textContent = "Mean absolute contribution across " + result.benchmark_size + " UCI test cases, semester " + result.semester + ".";
    factors($("globalEffects"), [...ranked].sort((a,b) => b.global_mean - a.global_mean), true);
    $("comparePanel").open = false;
    $("comparison").replaceChildren();
    $("compareStudent").replaceChildren(new Option("Choose a saved record", ""));
    for (const option of student.options) {
      if (option.dataset.semester && (option.value !== student.value || state !== "Saved")) {
        $("compareStudent").append(new Option(option.text, option.value));
      }
    }
    $("comparePanel").hidden = $("compareStudent").options.length < 2;
  }

  $("compareStudent").onchange = async event => {
    const id = event.target.value;
    const target = $("comparison");
    const stamp = ++comparisonVersion;
    const left = prediction;
    target.replaceChildren();
    if (!id) return;
    try {
      const {result} = await request(id);
      if (stamp !== comparisonVersion || prediction !== left) return;
      if (!result) throw new Error("No saved record.");
      target.append(element("p", "Selected " + left.risk_score + " · Comparison " + result.risk_score +
        " / 100 (semester " + result.semester + ")"));
      if (left.semester !== result.semester) {
        target.append(element("p", "Choose the same semester to compare contributions on the same model."));
        return;
      }
      for (const [i,f] of left.factors.entries()) {
        const line = element("div", null, "factor-label");
        line.append(element("span", f.label),element("b", signed(f.effect) + " / " + signed(result.factors[i].effect)));
        target.append(line);
      }
    } catch (err) { if (stamp === comparisonVersion) target.textContent = err.message; }
  };

  let searchVersion = 0;
  const cfToggle = $("cfToggle");
  function resetSearch(result) {
    searchVersion++;
    $("cfResult").replaceChildren();
    $("cfLimits").textContent = "";
    if (result) {
      $("cfTarget").value = Math.round(result.threshold * 100);
      $("cfMode").value = "both";
    }
    cfToggle.setAttribute("aria-expanded", "false");
    $("cfBody").hidden = true;
  }
  function showPaths(data) {
    const body = $("cfResult");
    body.replaceChildren();
    const message = {
      below: "Already below this target. No changes needed.",
      unreachable: "No allowed combination reaches this target.",
      found: "Target reached in the model"
    };
    body.append(element("strong", message[data.status], "cf-status"));
    function card(plan, title) {
      const item = element("article", null, "cf-plan");
      const head = element("div", null, "factor-label");
      head.append(element("strong", title), element("span", "−" + plan.drop.toFixed(2) + " points", "badge ok"));
      item.append(head, element("div", data.current.toFixed(2) + " → " + plan.score.toFixed(2), "cf-total"));
      for (const [label, key] of [["Units passed", "units"], ["Mean grade / 20", "grade"]]) {
        const line = element("div", null, "factor-label");
        const before = data[key], after = plan[key];
        line.append(element("span", label), element("b", before === after ? before + " · unchanged" : before + " → " + after));
        item.append(line);
      }
      body.append(item);
    }
    data.plans.forEach((plan, i) => card(plan, i ? "Alternative " + i : "Minimum change"));
    if (data.closest) card(data.closest, "Closest score · target missed");
    if (data.lowest) card(data.lowest, "Lowest score");
    $("cfLimits").textContent = "Semester " + data.semester + " · Up to " + data.limit +
      " passes · Preview only. Scores are rounded. Model changes don’t guarantee outcomes.";
  }
  async function search() {
    const stamp = ++searchVersion;
    const source = prediction;
    if (!source || !$("cfForm").reportValidity()) return;
    const data = new FormData(form);
    data.set("action","counterfactual");
    data.set("target",$("cfTarget").value);
    data.set("lock_grade", $("cfMode").value === "units" ? "1" : "0");
    data.set("lock_units", $("cfMode").value === "grade" ? "1" : "0");
    $("cfResult").textContent = "Checking academic paths…";
    try {
      const reply = await request(null, data);
      if (stamp !== searchVersion || source !== prediction) return;
      if (reply.current !== source.risk_score || reply.semester !== source.semester) {
        throw new Error("Refresh the screening before running the search.");
      }
      showPaths(reply);
    } catch (err) {
      if (stamp === searchVersion && source === prediction) $("cfResult").textContent = err.message;
    }
  }
  cfToggle.onclick = () => {
    const open = $("cfBody").hidden;
    $("cfBody").hidden = !open;
    cfToggle.setAttribute("aria-expanded", String(open));
    if (open) {
      search();
      $("counterfactual").scrollIntoView({block:"start"});
    }
  };
  $("cfForm").oninput = () => {
    searchVersion++;
    $("cfResult").textContent = "Select Find paths to check the new constraints.";
    $("cfLimits").textContent = "";
  };
  $("cfForm").onsubmit = event => { event.preventDefault(); search(); };

  function semester(n) {
    $("secondTerm").disabled = $("secondTerm").hidden = n !== 2;
    for (const field of $("secondTerm").elements) field.required = n === 2;
    for (const b of panel.querySelectorAll("[data-term]")) b.setAttribute("aria-pressed", Number(b.dataset.term) === n);
  }

  async function selectStudent() {
    const stamp = ++version;
    clearTimeout(timer);
    form.reset();
    form.hidden = true;
    revision = null;
    semester(1);
    const id = student.value;
    if (!id) return status("Choose a student or try an example. Previewing a score won’t change any records.");
    status("Reading academic record…");
    try {
      const demo = id === "demo";
      const data = demo ? {fields: {
        admission_grade:140, prior_grade:140, fees_current:true, debtor:false, scholarship:false,
        s1_credited:0, s1_enrolled:6, s1_evaluations:6, s1_approved:2, s1_grade:11, s1_without_evaluations:0
      }} : await request(id);
      if (stamp !== version) return;
      revision = data.revision;
      for (const [key, value] of Object.entries(data.fields || {})) {
        form.elements[key].value = typeof value === "boolean" ? (value ? "True" : "False") : value ?? "";
      }
      const second = data.result?.semester === 2;
      panel.querySelector('[data-term="1"]').disabled = second;
      semester(second ? 2 : 1);
      form.hidden = false;
      if (data.result) render(data.result, "Saved");
      else if (demo) evaluateRecord(false);
      else status("Complete enrollment and semester fields to preview the score. Nothing is saved automatically.");
    } catch (err) { if (stamp === version) status(err.message); }
  }

  function changed() {
    ++version;
    clearTimeout(timer);
    if (!form.checkValidity()) return status("Complete all required fields for a new preview.");
    status("Updating score and explanations…");
    timer = setTimeout(() => evaluateRecord(false), 350);
  }
  function lock(busy) {
    // Freeze controls only during a confirmed write, never during preview.
    panel.inert = busy;
    panel.setAttribute("aria-busy", String(busy));
  }

  async function evaluateRecord(save) {
    clearTimeout(timer);
    if (!form.reportValidity() || (save && !confirmation)) return;
    const stamp = ++version;
    const data = new FormData(form);
    data.set("student_id", student.value);
    data.set("revision", revision || "");
    data.set("action", save ? "save" : "preview");
    if (save) {
      data.set("confirmation", confirmation);
      lock(true);
    }
    try {
      const reply = await request(null, data);
      if (stamp !== version) return;
      confirmation = reply.saved ? null : reply.confirmation;
      if (reply.saved) {
        panel.querySelector('[data-term="1"]').disabled = reply.result.semester === 2;
        revision = reply.revision;
        student.selectedOptions[0].dataset.semester = reply.result.semester;
        afterSave("Academic record saved. Screening updated.");
      }
      render(reply.result, reply.saved ? "Saved" : student.value === "demo" ? "Example · Unsaved" : "Preview · Unsaved");
      if (panel.clientWidth < 740 && !save && document.activeElement.type === "submit") {
        $("prediction").scrollIntoView({block:"start"});
      }
    } catch (err) { if (stamp === version) status(err.message); }
    finally { if (save) lock(false); }
  }

  form.oninput = changed;
  form.onsubmit = event => { event.preventDefault(); evaluateRecord(false); };
  $("saveScreen").onclick = () => evaluateRecord(true);
  student.onchange = selectStudent;
  $("tryExample").onclick = () => { student.value = "demo"; selectStudent(); };
  for (const b of panel.querySelectorAll("[data-term]")) b.onclick = () => { semester(Number(b.dataset.term)); changed(); };

  function csvReset() {
    ++csvVersion;
    importToken = null;
    $("csvPreview").hidden = true;
    $("csvStatus").textContent = "";
  }
  async function upload(save) {
    if (save && !importToken) return;
    const data = new FormData(importForm);
    const stamp = ++csvVersion;
    data.set("mode","csv");
    data.set("action",save ? "save" : "preview");
    if (save) {
      data.set("confirmation", importToken);
      lock(true);
    }
    $("csvStatus").textContent = save ? "Saving…" : "Validating all rows…";
    $("csvPreview").hidden = true;
    try {
      const reply = await request(null,data);
      if (stamp !== csvVersion) return;
      const rows = reply.records;
      if (save) {
        importForm.reset();
        csvReset();
        student.value = "";
        selectStudent();
        $("csvStatus").textContent = "Saved " + rows.length + " records.";
        afterSave("Import complete. Screening updated.");
        return;
      }
      importToken = reply.confirmation;
      const body = $("csvPreview").querySelector("tbody");
      body.replaceChildren();
      const labels = ["Student ID","Name","Record","Semester","Score","Review"];
      for (const r of rows) {
        const tr = element("tr");
        [r.student_id, r.name, r.update ? "Update" : "New", r.semester, r.risk_score, r.flagged ? "Yes" : "No"].forEach((value,i) => {
          const td = element("td",value);
          td.dataset.label = labels[i];
          tr.append(td);
        });
        body.append(tr);
      }
      $("csvStatus").textContent = rows.length + " ready · " + rows.filter(r=>r.update).length + " existing records will be updated · " +
        rows.filter(r=>r.flagged).length + " flagged for review. Nothing saved yet.";
      $("csvPreview").hidden = false;
    } catch (err) { if (stamp === csvVersion) $("csvStatus").textContent = err.message; }
    finally { if (save) lock(false); }
  }
  importForm.onchange = csvReset;
  importForm.onsubmit = event => { event.preventDefault(); upload(false); };
  $("saveImport").onclick = () => upload(true);

  function mode(csv) {
    $("singleScreen").hidden = csv;
    $("csvScreen").hidden = !csv;
    for (const b of panel.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", (b.dataset.mode === "csv") === csv);
  }
  for (const b of panel.querySelectorAll("[data-mode]")) b.onclick = () => mode(b.dataset.mode === "csv");
  overview.onclick = event => {
    const button = event.target.closest("[data-open-screen]");
    if (!button) return;
    const key = button.dataset.openScreen;
    overview.hidden = true;
    panel.hidden = false;
    mode(key === "csv");
    if (key !== "csv" && key !== "single") {
      student.value = key;
      selectStudent();
    }
    $("macContent").scrollTop = 0;
    $("screenBack").focus({preventScroll:true});
  };
  $("screenBack").onclick = () => {
    panel.hidden = true;
    overview.hidden = false;
    $("macContent").scrollTop = 0;
  };

  const dashboardUrl = panel.dataset.overview;
  let refreshVersion = 0;
  async function refresh() {
    const stamp = ++refreshVersion;
    try {
      const response = await fetch(dashboardUrl, {cache:"no-store"});
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      if (stamp !== refreshVersion) return;
      const fresh = doc.querySelector(".mentor-overview");
      if (!fresh) throw new Error();
      for (const canvas of overview.querySelectorAll("canvas")) window.Chart?.getChart(canvas)?.destroy();
      overview.replaceChildren(...fresh.children);
      const selected = student.value;
      student.replaceChildren(...doc.getElementById("screenStudent").children);
      student.value = selected;
      overview.dispatchEvent(new Event("portal:refresh", { bubbles:true }));
    } catch {
      window.trinityNotify("Reload the overview to see the latest results.", "warning");
    }
  }
  // Keep the overview and individual mentor windows in sync without reloading the desktop.
  const bus = window.top;
  bus.addEventListener("screening:saved", refresh);
  window.addEventListener("pagehide", () => bus.removeEventListener("screening:saved", refresh), {once:true});
  function afterSave(message) {
    window.trinityNotify(message);
    bus.dispatchEvent(new Event("screening:saved"));
  }
})();
