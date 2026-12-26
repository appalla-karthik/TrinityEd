(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const panel = $("riskCenter"), screen = $("screening"), overview = document.querySelector(".mentor-overview");
  const student = $("timelineStudent"), form = $("outcomeForm");
  let source, section="audit", version=0, chart, report, history, focusBack;
  const percent = x => x == null ? "—" : (100*x).toFixed(1)+"%";
  const points = n => (n>0 ? "+" : "")+n.toFixed(2);
  const score = x => (100*x).toFixed(2);
  const date = value => new Date(value).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"});
  const val = value => typeof value==="boolean" ? value ? "Yes" : "No" : String(value);
  function el(tag,text,cls) {
    const node=document.createElement(tag);
    if (text!=null) node.textContent=text;
    if (cls) node.className=cls;
    return node;
  }
  const badge = (text,warn) => el("span",text,"badge "+(warn?"warn":"ok"));
  function line(left,right,cls="risk-line") {
    const item=el("div",null,cls);
    item.append(el("span",left),el("b",right));
    return item;
  }
  function checks(check) {
    const box=el("details",null,"safety-checks");
    const title=el("summary");
    title.append(el("span","Model checks"));
    box.append(title);
    if(!check){
      title.append(el("span","Unavailable","badge"));
      box.append(el("p","No matching diagnostics for this model version."));
      return box;
    }
    const alert=check.disagreement||check.unusual;
    title.append(badge(check.unusual?"Unfamiliar input":check.disagreement?"Split decision":"Consistent refits",alert));
    box.append(line("Five refits · score range",check.low.toFixed(2)+" – "+check.high.toFixed(2)),
               line("Refits flagging for review",check.votes+" / 5"),
               line("Cluster distance / training P99",check.distance+" / "+check.limit));
    for (const item of check.outside) box.append(el("p",item.feature+" = "+item.value+" · training range "+item.low+"–"+item.high,"risk-caution"));
    if(check.unusual) box.append(el("p","Unfamiliar combination or value. Verify the inputs before relying on this score."));
    if(check.disagreement) box.append(el("p","At least one refit disagrees with the current flag. Review the case manually."));
    box.append(el("p","These models use different training folds. Their spread measures sensitivity to training data, not a confidence interval."));
    return box;
  }
  screen.addEventListener("screening:result",({detail})=>{
    const link=el("button",$("screenStudent").value==="demo"?"Example timeline ›":"Saved timeline ›","text-button");
    link.dataset.riskOpen="history";
    link.dataset.forStudent=$("screenStudent").value;
    $("screenChecks").replaceChildren(checks(detail.checks),link);
  });

  function selectEvent(index) {
    const events=history.events;
    const entry=events[index], prev=events[index-1];
    for(const [i,b] of [...$("riskList").children].entries()) b.setAttribute("aria-pressed",String(index===i));
    $("lastRisk").textContent=score(entry.score)+" / 100";
    $("riskChange").textContent="S"+entry.semester+" · "+(index+1)+" of "+events.length+
      (index?" · "+points(100*(entry.score-events[0].score))+" points since first record":" · First screening");
    const panel=$("riskDetail");
    const flagged=entry.score>=entry.cutoff;
    const head=el("div",null,"tools");
    head.append(el("h2","Semester "+entry.semester+" · "+score(entry.score)), badge(flagged?"Review flagged":"Below cutoff",flagged));
    panel.replaceChildren(head,el("p",entry.source+" · Model "+entry.version.slice(0,10)+" · Cutoff "+Math.round(entry.cutoff*100)));
    const text=el("div",null,"risk-insight");
    const comparable=prev && prev.semester===entry.semester && prev.version===entry.version;
    if(prev) {
      const diff=100*(entry.score-prev.score);
      text.append(el("strong",points(diff)+" points since the previous record"));
      if(!comparable) text.append(el("p","Different semester or model version. Score changes can reflect the model switch. SHAP values are shown for this record alone."));
    } else text.append(el("strong","First screening in this timeline"));
    panel.append(text);
    if(prev) {
      const changes=[...new Set([...Object.keys(entry.inputs),...Object.keys(prev.inputs)])].filter(k=>prev.inputs[k]!==entry.inputs[k]);
      const details=el("details",null,"input-changes");
      details.open=changes.length>0&&changes.length<=4;
      details.append(el("summary",changes.length+" new or changed inputs"));
      for(const key of changes) details.append(line(history.labels[key],(key in prev.inputs?val(prev.inputs[key])+" → ":"New · ")+(key in entry.inputs?val(entry.inputs[key]):"Removed")));
      panel.append(details);
    }
    panel.append(el("h3",comparable?"Largest SHAP changes":"Largest SHAP contributions"));
    const ranked=Object.entries(entry.effects).map(([k,v])=>[k,comparable?v-prev.effects[k]:v]).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]));
    const scale=Math.abs(ranked[0][1])||1;
    for(const [key,value] of ranked.slice(0,4)) {
      const row=el("div",null,"factor "+(value<0?"lower":"higher"));
      const track=el("div",null,"shap-track"), bar=el("span");
      bar.style.width=50*Math.abs(value)/scale+"%";
      track.append(bar);
      row.append(line(history.labels[key],(value>0?"+":"")+value.toFixed(3),"factor-label"),track);
      panel.append(row);
    }
    panel.append(el("p",comparable?"Changes are in log-odds. Even unchanged inputs can shift in contribution through interactions.":"Log-odds · Negative values lower the score. Associations do not establish causes."),checks(entry.checks));
    chart.data.datasets[0].pointRadius=events.map((_,i)=>i===index?7:4);
    chart.update("none");
  }
  function timeline(data) {
    history=data;
    const events=data.events;
    const plans=$("timelinePlans");
    plans.hidden=data.demo||!data.plans?.length;
    plans.replaceChildren(el("h2","Interventions"));
    for(const item of data.plans||[]){
      const row=el("div",null,"risk-insight");
      row.append(line(item.title,item.status==="active"?"In progress":item.status));
      row.append(el("p",(item.started_at?"Started "+date(item.started_at)+" · ":"")+"Follow-up "+item.due+
        (item.outcome?" · Mentor review · "+item.outcome:"")));
      for(const [id,title] of [[item.baseline_id,"Baseline"],[item.followup_id,"Review"]]){
        const index=events.findIndex(entry=>entry.id===id);
        if(index<0)continue;
        const button=el("button",title+" · "+score(events[index].score),"secondary");
        button.onclick=()=>{selectEvent(index);$("riskDetail").scrollIntoView({block:"nearest"});};
        row.append(button);
      }
      plans.append(row);
    }
    document.querySelector(".history-chart").hidden=!events.length;
    document.querySelector(".history-grid").hidden=!events.length;
    $("outcomeCard").hidden=true;
    if(!events.length) {
      $("historyPanel").hidden=plans.hidden;
      return notice("No saved screenings yet. Save a record in Dropout screening or choose the example timeline.");
    }
    $("historyPanel").hidden=false;
    $("historySource").textContent=data.demo?"Illustration · unsaved":"Saved records · "+events.length;

    const labels=events.map((e,i)=>"S"+e.semester+" · "+(i+1));
    const colors=events.map(e=>e.score>=e.cutoff?"#ec7b3f":"#147ef8");
    chart=new Chart($("riskChart"),{
      type:"line",data:{labels,datasets:[
        {label:"Risk score",data:events.map(e=>Number(score(e.score))),fill:true,backgroundColor:"#3999fb13",
         borderWidth:2.6,borderColor:"#2e87ef",pointBackgroundColor:colors,pointBorderColor:"white",pointBorderWidth:2,pointHitRadius:12},
        {label:"Review cutoff",data:events.map(e=>Math.round(e.cutoff*100)),borderColor:"#8997ac",borderDash:[5,5],
         pointRadius:events.length>1?0:4,borderWidth:1.4,stepped:true}
      ]},options:{responsive:true,maintainAspectRatio:false,animation:false,
        interaction:{mode:"index",intersect:false},
        onClick:(_,items)=>{if(items.length) selectEvent(items[0].index);},
        plugins:{legend:{display:false},tooltip:{callbacks:{title:items=>{
          const e=events[items[0].dataIndex];
          return e.recorded_at?date(e.recorded_at):"Example "+(items[0].dataIndex+1);
        }}}},
        scales:{y:{min:0,max:100,grid:{color:"#97a9c52b"},border:{display:false},ticks:{stepSize:25}},
                x:{offset:true,grid:{display:false},ticks:{maxRotation:0,maxTicksLimit:9}}}
      }
    });
    const list=$("riskList");
    list.replaceChildren();
    events.forEach((entry,i)=>{
      const row=el("button");
      const left=el("span","S"+entry.semester+" · "+(i+1));
      left.append(el("small",entry.recorded_at?date(entry.recorded_at):"Example record"));
      row.append(left,badge(score(entry.score),entry.score>=entry.cutoff));
      row.onclick=()=>selectEvent(i);
      list.append(row);
    });
    list.scrollTop=list.scrollHeight;
    selectEvent(events.length-1);
    $("outcomeCard").hidden=data.demo;
    form.reset();
    form.hidden=data.demo||!!data.outcome;
    $("outcomeStatus").textContent="";
    if(data.demo) return;
    $("outcomeNote").textContent=data.outcome?data.outcome.result+" · "+data.outcome.observed_on:
      "Only use a confirmed result at normal course duration, dated after a saved screening. Dates use UTC.";
    if(!data.outcome){
      const earliest=new Date(events[0].recorded_at);
      earliest.setUTCDate(earliest.getUTCDate()+1);
      const day=earliest.toISOString().slice(0,10);
      form.elements.observed_on.min=day;
      form.elements.observed_on.max=data.today;
      if(day>data.today) {
        form.hidden=true;
        $("outcomeNote").textContent+=" The earliest eligible observation date is "+day+".";
      }
    }
  }

  function stats(pairs) {
    const box=el("div",null,"monitor-grid");
    for(const [name,value] of pairs) {
      const card=el("div");
      card.append(el("span",name),el("strong",value));
      box.append(card);
    }
    return box;
  }
  function audit() {
    const key=$("auditGroup").value;
    const local=key==="Local scholarship";
    const rows=Object.entries(local?report.local:report.groups[key]);
    $("auditNote").textContent=local?"Local verified outcomes · Latest eligible prediction per student":
      "UCI test set · "+report.test+" cases · Fixed cutoff "+Math.round(report.threshold*100)+
      " / 100 · Local filters do not change this benchmark.";
    const box=$("auditRows");
    box.replaceChildren();
    if(!rows.length) {
      $("gapNote").textContent="Local group results need at least "+report.minimum+" verified outcomes per scholarship group.";
      return;
    }
    for(const [name,r] of rows) {
      const card=el("article");
      card.append(el("h3",name),el("p",r.n+" cases · "+r.positive+" dropouts · "+r.flagged+" flagged"));
      for(const [label,metric] of [["Recall","recall"],["False positive rate","fpr"],["Flag rate","flag"]]){
        const value=metric==="flag"?r.flagged/r.n:r[metric];
        const track=el("div",null,"audit-track "+metric);
        const fill=el("span");
        fill.style.width=100*(value||0)+"%";
        track.append(fill);
        card.append(line(label,percent(value)),track);
      }
      if(Math.min(r.positive,r.n-r.positive)<30) card.append(el("p","Small class count. Interpret rates cautiously.","risk-caution"));
      box.append(card);
    }
    const gap=key=>{
      const [a,b]=rows.map(([,r])=>r[key]);
      return a==null||b==null?"unavailable":(100*Math.abs(a-b)).toFixed(1)+" pp";
    };
    $("gapNote").textContent="Absolute gaps · Recall "+gap("recall")+" · False positive rate "+gap("fpr")+" (percentage points)";
  }
  $("auditGroup").onchange=audit;
  function drift(data){
    $("driftNote").textContent=data.n+" local students compared with "+data.train.toLocaleString("en-US")+" training records. "+
      (data.n<data.minimum?"PSI needs at least "+data.minimum+" students. Expand a feature to inspect counts.":"Ranked by PSI. Expand any feature to see bucket counts.");
    const box=$("driftRows");
    box.replaceChildren();
    for(const item of data.drift){
      const details=el("details");
      const header=el("summary");
      const status=item.psi==null?"Pending":item.psi>=.25?"Investigate":item.psi>=.10?"Review":"Low shift";
      header.append(el("span",item.label),el("span",(item.psi==null?"":item.psi.toFixed(3)+" · ")+status,"badge"+(item.psi>=.1?" warn":"")));
      details.append(header,el("p",item.outside+" outside the training range"),line("Input interval","Training / local"));
      const edges=item.edges.map(v=>Number(v.toFixed(3)));
      item.actual.forEach((v,i)=>{
        const label=!edges.length?"All":!i?"Below "+edges[0]:i===edges.length?"≥ "+edges[i-1]:edges[i-1]+" to < "+edges[i];
        details.append(line(label,item.expected[i]+" / "+v));
      });
      box.append(details);
    }
  }
  function monitoring(data) {
    report=data;
    $("monitorPanel").hidden=false;
    const title=el("div",null,"tools");
    title.append(el("h2","Local screening activity"),el("span","Model "+data.version.slice(0,10),"badge"));
    $("monitorStats").replaceChildren(title,stats([["Students",data.n],["Review flags",data.flagged],
      ["Unfamiliar inputs",data.checked?data.unfamiliar:"—"],["Refit disagreement",data.checked?data.unstable:"—"]]),
      el("p",data.n?"Latest per student · "+data.checked+" of "+data.n+" have model checks.":"No saved records for this selection. Example predictions are excluded."));
    const choice=$("auditGroup").value;
    $("auditGroup").replaceChildren(...[...Object.keys(data.groups),"Local scholarship"].map(name=>new Option(name,name)));
    $("auditGroup").value=choice||"Age at enrollment";
    audit();
    drift(data);
    const v=data.validation;
    const info=$("validationInfo");
    info.replaceChildren(el("p",v.n+" verified outcome"+(v.n===1?"":"s")+" among "+data.n+" student"+(data.n===1?"":"s")+"."));
    if(v.n<data.minimum) {
      const bar=el("progress");bar.max=data.minimum;bar.value=v.n;bar.setAttribute("aria-label","Verified outcomes");
      info.append(bar,el("p","Metrics appear after "+data.minimum+" eligible outcomes. "+(data.minimum-v.n)+" more needed."));
    } else {
      info.append(stats([["Accuracy",percent(v.accuracy)],["Recall",percent(v.recall)],["Precision",percent(v.precision)],["Brier score",v.brier.toFixed(3)]]));
      ["True negatives","False positives","False negatives","True positives"].forEach((name,i)=>info.append(line(name,v.matrix[i])));
    }
    $("modelList").replaceChildren(el("p","Active · "+data.version,"model-code"));
    if(!data.versions.length) $("modelList").append(el("p","No saved versions for this semester yet."));
    for(const item of data.versions) {
      const row=el("div",null,"risk-insight");
      row.append(el("strong",item.version===data.version?"Active":"Previous"),el("p",item.version,"model-code"),
                 el("p",date(item.first)+" – "+date(item.last)),el("p",item.students+" students · "+item.count+" saved scores"));
      $("modelList").append(row);
    }
    showSection(section);
  }
  function showSection(name){
    section=name;
    for(const b of $("cohort").querySelectorAll("[data-check]")){
      b.setAttribute("aria-pressed",String(name===b.dataset.check));
      $(b.dataset.check+"View").hidden=name!==b.dataset.check;
    }
  }
  for(const b of $("cohort").querySelectorAll("[data-check]")) b.onclick=()=>showSection(b.dataset.check);
  function notice(message){
    $("riskNotice").hidden=false;
    $("riskNotice").textContent=message;
  }
  async function request(url, options={}) {
    const response=await fetch(url,{cache:"no-store",...options});
    if(!response.headers.get("content-type")?.includes("application/json")) throw new Error("Check your session and refresh.");
    const data=await response.json();
    if(!response.ok) throw new Error(data.error||"Could not load the report.");
    return data;
  }
  async function load() {
    const id=++version;
    chart?.destroy();
    chart=null;
    $("historyPanel").hidden=true;
    $("riskTitle").textContent="Risk Evolution Timeline";
    $("riskSubtitle").textContent="Scores in save order · Select a screening for details";
    if(!student.value) return notice("Select a student or view the example timeline.");
    notice("Loading…");
    try {
      const data=await request(panel.dataset.history+"?student="+encodeURIComponent(student.value));
      if(id!==version) return;
      $("riskNotice").hidden=true;
      timeline(data);
    }catch(error){if(id===version) notice(error.message);}
  }
  form.onsubmit=async event=>{
    event.preventDefault();
    const key=student.value;
    if(!key||key==="demo") return;
    const id=version;
    panel.inert=true;
    try{
      await request(panel.dataset.outcome.replace("/0/","/"+key+"/"),{method:"POST",body:new FormData(form),
        headers:{"X-CSRFToken":$("academicForm").elements.csrfmiddlewaretoken.value}});
      window.trinityNotify("Verified outcome saved.");
      if(id===version) load();
    }catch(error){$("outcomeStatus").textContent=error.message;}
    finally{panel.inert=false;}
  };
  function open(event){
    const button=event.target.closest("[data-risk-open]");
    if(!button)return;
    source=event.currentTarget;
    focusBack=button;

    const options=Array.from($("screenStudent").options,option=>new Option(option.value==="demo"?"Example timeline · unsaved":option.text,option.value));
    student.replaceChildren(...options);
    const first=Array.from($("screenStudent").options).find(o=>o.dataset.semester);
    student.value=button.dataset.forStudent||first?.value||"demo";
    source.hidden=true;
    panel.hidden=false;
    $("macContent").scrollTop=0;
    $("riskBack").lastElementChild.textContent=source===screen?"Screening":"Overview";
    $("riskBack").focus({preventScroll:true});
    load();
  }
  overview.addEventListener("click",open);
  screen.addEventListener("click",open);
  $("riskBack").onclick=()=>{
    version++;
    chart?.destroy();
    chart=null;
    panel.hidden=true;
    source.hidden=false;
    $("macContent").scrollTop=0;
    focusBack.focus({preventScroll:true});
  };
  student.onchange=load;
  const cohort=$("cohort");
  let reportVersion=0;
  async function refreshChecks() {
    if(!cohort.open || $("validation").hidden || $("analyticsLab").hidden)return;
    const id=++reportVersion;
    const message=$("cohortStatus");
    message.hidden=false;
    message.textContent="Loading checks…";
    $("monitorPanel").hidden=true;
    try{
      const data=await request(cohort.dataset.monitor+"?term="+cohort.dataset.term+"&days="+$("monitorDays").value);
      if(id!==reportVersion) return;
      message.hidden=true;
      monitoring(data);
    }catch(error){if(id===reportVersion)message.textContent=error.message;}
  }
  cohort.ontoggle=refreshChecks;
  cohort.addEventListener("lab:term",refreshChecks);
  $("monitorDays").onchange=refreshChecks;
  $("reloadChecks").onclick=refreshChecks;
  $("reloadRisk").onclick=load;
  window.top.addEventListener("screening:saved",onSave);
  function onSave(){refreshChecks();if(!panel.hidden && !form.elements.verified.checked) load();}
  window.addEventListener("pagehide",()=>window.top.removeEventListener("screening:saved",onSave),{once:true});
})();
