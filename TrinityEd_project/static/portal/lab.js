(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const lab = $("analyticsLab");
  const overview = document.querySelector(".mentor-overview");
  const slider = $("labCut");
  const pct = n => n == null ? "—" : (100*n).toFixed(2) + "%";
  const fixed = n => n.toFixed(3);
  const charts = new Map();
  let report, term = "2", view = "decision", loading = false;
  const selected = () => report.terms[term];
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function rates([tn,fp,fn,tp]) {
    return [(tp+tn)/(tp+tn+fp+fn), tp+fp ? tp/(tp+fp) : null, tp/(tp+fn), 2*tp/(2*tp+fp+fn)];
  }

  function curve(id, values, color, xTitle, yTitle, baseline = [[0,0],[1,1]]) {
    const data = values.map(([x,y,n]) => ({x,y,n}));
    const axis = text => ({
      type:"linear", min:0, max:1, ticks:{stepSize:0.2, color:"#647290", maxRotation:0},
      grid:{color:"#ebeff6"}, border:{display:false}, title:{display:true,text,color:"#56647d"}
    });
    const cal = id === "labCal";
    const chart = new Chart($(id), {
      type:"line",
      data:{datasets:[
        {data:[], pointBackgroundColor:color, pointRadius:6, pointBorderWidth:2,
         pointBorderColor:"white", showLine:false},
        {data, borderColor:color, backgroundColor:color+"12", fill:!cal, pointBackgroundColor:color,
         borderWidth:2.3, pointRadius:cal ? 4 : 0, pointHitRadius:7, stepped:id === "labPr" ? "before" : false},
        {data:baseline.map(([x,y])=>({x,y})), pointRadius:0, borderColor:"#9aa7bc", borderWidth:1.5,borderDash:[5,5]}
      ]},
      options:{animation:false, maintainAspectRatio:false, responsive:true,
        scales:{x:axis(xTitle),y:axis(yTitle)},
        plugins:{legend:{display:false}, tooltip:{
          filter:item=>item.datasetIndex!==2,
          callbacks:{title:()=>"",label:({raw})=>[xTitle+" "+pct(raw.x),yTitle+" "+pct(raw.y),
            ...(raw.n ? [raw.n+" records"] : [])]}
        }}
      }
    });
    charts.set(id,chart);
  }

  function updateThreshold() {
    const t = selected();
    const matrix = t.matrix[slider.value];
    const [tn,fp,fn,tp] = matrix;
    const results = rates(matrix);
    const deployed = Number(slider.value) === t.cutoff;
    $("labValue").textContent = slider.value + " / 100";
    $("labReset").disabled = deployed;
    $("cutLabel").textContent = deployed ? "Live cutoff" : "Live cutoff " + t.cutoff;
    $("labImpact").textContent = (tp+fp) + " flagged for review · " + tp + " of " + (tp+fn) + " dropouts identified.";
    $("matrixTotal").textContent = report.test + " test cases";
    $("labStats").replaceChildren(...["Accuracy","Precision","Recall","F1 score"].map((name,i)=>{
      const item = node("div");
      item.append(node("span",name),node("strong",pct(results[i])));
      return item;
    }));
    $("labMatrix").replaceChildren(...["True negatives","False positives","False negatives","True positives"].map((name,i)=>{
      const box = node("div",null,i===0 || i===3 ? "correct" : "incorrect");
      box.append(node("strong",matrix[i]),node("span",name));
      return box;
    }));
    for (const [key, x, y] of [["labRoc",fp/(fp+tn),results[2]],["labPr",results[2],results[1]]]) {
      const chart = charts.get(key);
      chart.data.datasets[0].data = y == null ? [] : [{x,y}];
      chart.update("none");
    }
  }
  function performance() {
    const t = selected();
    const prevalence = report.positives/report.test;
    $("labAUC").textContent = "AUC " + fixed(t.auc);
    $("labAP").textContent = "AP " + fixed(t.ap);
    curve("labRoc", t.roc, "#087afe", "False positive rate", "Recall");
    curve("labPr", t.pr, "#7854e9", "Recall", "Precision", [[0,prevalence],[1,prevalence]]);
    updateThreshold();
  }
  slider.oninput = updateThreshold;
  $("labReset").onclick = () => {slider.value = selected().cutoff; updateThreshold();};

  function validation() {
    $("cohort").dataset.term = term;
    $("cohort").dispatchEvent(new Event("lab:term"));
    const t = selected();
    const table = $("labBench");
    const columns = Array.from(table.querySelectorAll("th"), h=>h.textContent);
    const body = table.tBodies[0];
    body.replaceChildren();
    $("labFolds").replaceChildren();
    t.comparison.forEach((row,i)=>{
      const tr = body.insertRow();
      [row.name, fixed(row.mean)+" ± "+fixed(row.std), ...rates(row.matrix).map(pct), fixed(row.auc)].forEach((v,col)=>{
        const td = tr.insertCell();
        td.dataset.label = columns[col];
        td.textContent = v;
      });
      if (!i) tr.cells[0].append(node("span","Live model","badge"));
      const title = node("div",row.name,"fold-title");
      const strip = node("div",null,"fold-strip");
      row.folds.forEach((v,j)=>{
        const tile = node("span",fixed(v));
        tile.title = "Fold " + (j+1) + " · " + pct(v);
        tile.style.background = "rgb(67 126 254 / " + Math.max(.08,(v-.5)*.98) + ")";
        strip.append(tile);
      });
      $("labFolds").append(title,strip);
    });
    $("labVariance").textContent = "SD measures variation across folds. The live model was tuned on these training data.";
    $("labBrier").textContent = "Brier " + fixed(t.brier);
    curve("labCal", t.calibration, "#0a9984", "Mean score", "Observed rate");
  }

  function inspect(button, text, target) {
    button.title = text;
    button.setAttribute("aria-label",text);
    button.onfocus = button.onclick = button.onmouseenter = () => {$(target).textContent = text;};
  }
  function features() {
    const t = selected();
    const shap = $("labShap");
    shap.replaceChildren();
    const scale = Math.max(.001,...t.summary.flatMap(f=>f.quantiles.map(Math.abs)));
    for (const item of t.summary) {
      const name = t.labels[item.index];
      const row = node("button",null,"lab-shap-row");
      const track = node("span",null,"lab-track");
      for (const [a,b,cls] of [[0,4,"spread"],[1,3,"quartile"],[2,2,"median"]]) {
        const mark = node("i",null,cls);
        mark.style.left = (50+47*item.quantiles[a]/scale)+"%";
        if (a!==b) mark.style.width = 47*(item.quantiles[b]-item.quantiles[a])/scale+"%";
        track.append(mark);
      }
      row.append(node("span",name), track, node("b",fixed(item.mean)));
      inspect(row,name+" · P5 / P25 / P50 / P75 / P95 = "+item.quantiles.map(fixed).join(" / ")+
        " · Positive effect in "+item.positive+" of "+report.test+" cases.","shapReadout");
      shap.append(row);
    }
    $("shapReadout").textContent = shap.firstChild.title;
    const heat = $("heatmap");
    heat.replaceChildren(node("span","Feature"));
    heat.style.setProperty("--n",t.labels.length);
    t.labels.forEach((name,i)=>{
      const num = node("span",i+1);
      num.title = name;
      heat.append(num);
    });
    let strongest = 0;
    t.correlation.forEach((values,i)=>{
      heat.append(node("span",(i+1)+" · "+t.labels[i],"corr-name"));
      values.forEach((v,j)=>{
        const cell = node("button");
        const color = v < 0 ? "240 115 55" : "33 106 231";
        cell.style.background = "rgb("+color+" / "+(.04+.93*Math.abs(v))+")";
        inspect(cell,t.labels[i]+"  ×  "+t.labels[j]+" · r = "+fixed(v),"corrReadout");
        heat.append(cell);
        if (i!==j && Math.abs(v)>strongest) {
          strongest = Math.abs(v);
          $("corrReadout").textContent = cell.title;
        }
      });
    });
  }

  function render(reset=false) {
    for (const b of lab.querySelectorAll("[data-lab-term]")) b.setAttribute("aria-pressed",b.dataset.labTerm===term);
    for (const b of lab.querySelectorAll("[data-lab-view]")) b.setAttribute("aria-pressed",b.dataset.labView===view);
    if (!report || lab.hidden) return;
    for (const chart of charts.values()) chart.destroy();
    charts.clear();
    $("labMain").hidden = false;
    for (const tab of lab.querySelectorAll(".lab-view")) tab.hidden = tab.id!==view;
    $("labSample").textContent = "UCI 697 · "+report.train.toLocaleString("en-US")+" training · "+report.test+
      " test · "+selected().features.length+" features";
    if (reset) slider.value = selected().cutoff;
    ({decision:performance,validation,features})[view]();
  }
  for (const b of lab.querySelectorAll("[data-lab-term]")) b.onclick = () => {
    if (term !== b.dataset.labTerm) {term = b.dataset.labTerm; render(true);}
  };
  for (const b of lab.querySelectorAll("[data-lab-view]")) b.onclick = () => {view=b.dataset.labView; render();};
  $("labBack").onclick = () => {
    lab.hidden = true;
    overview.hidden = false;
    $("macContent").scrollTop = 0;
    overview.querySelector("[data-lab-open]").focus({preventScroll:true});
  };
  overview.addEventListener("click", async event=>{
    if (!event.target.closest("[data-lab-open]")) return;
    overview.hidden = true;
    lab.hidden = false;
    $("macContent").scrollTop = 0;
    $("labBack").focus({preventScroll:true});
    render();
    if (report || loading) return;
    loading = true;
    $("labSample").textContent = "Loading benchmark…";
    try {
      const response = await fetch(lab.dataset.url,{cache:"no-store"});
      if (!response.headers.get("content-type")?.includes("application/json")) throw new Error("Check your session and reopen the lab.");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      report = data;
      slider.value = selected().cutoff;
      render();
    } catch (err) {
      $("labSample").textContent = err.message;
    } finally { loading=false; }
  });
})();