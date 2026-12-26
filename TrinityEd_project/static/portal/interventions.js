(() => {
  "use strict";
  const $=id=>document.getElementById(id);
  const box=$("support"), overview=document.querySelector(".mentor-overview");
  const student=$("supportStudent"), cards=$("supportCards");
  let version=0, tab="suggest", data, back, busy=false;
  const displayDate=d=>new Date(d.slice(0,10)+"T12:00:00").toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});
  function node(tag,text,cls){
    const n=document.createElement(tag);
    if(text!=null)n.textContent=text;
    if(cls)n.className=cls;
    return n;
  }
  function button(label,fn,cls="secondary"){
    const b=node("button",label,cls);
    b.type="button";b.onclick=fn;return b;
  }
  function field(tag,name,label,value){
    const wrap=node("label",label), input=node(tag);
    input.name=name;input.required=true;
    if(tag==="input"){
      input.type="date";input.min=data.today;input.max=data.max_date;
    }else if(tag==="textarea"){
      input.rows=3;input.maxLength=600;
    }else{
      for(const [key,text] of [["","Choose a result"],["improved","Improved"],["unchanged","No change"],["declined","Declined"],["unknown","Not yet assessed"]])input.add(new Option(text,key));
    }
    input.value=value||"";wrap.append(input);return wrap;
  }
  function editor(card,row,op){
    const titles={create:"Save plan",reschedule:"Save date",cancel:"Cancel plan",complete:"Complete review"};
    const form=node("form",null,"plan-editor");
    card.querySelector("form")?.remove();
    if(op==="create")form.append(field("textarea","action","Agreed action",row.action));
    if(op==="create"||op==="reschedule"){
      const d=new Date(data.today+"T00:00:00Z");
      d.setUTCDate(d.getUTCDate()+(row.days||0));
      form.append(field("input","due","Follow-up date",row.due>=data.today?row.due:d.toISOString().slice(0,10)));
    }else{
      if(op==="complete")form.append(field("select","outcome","Mentor assessment"));
      form.append(field("textarea","notes",op==="complete"?"What changed?":"Reason for cancellation"));
    }
    const actions=node("div",null,"tools");
    const status=node("p",null,"error");status.setAttribute("role","alert");
    actions.append(node("button",titles[op],"primary"),button("Dismiss",()=>form.remove()));
    form.append(actions,status);
    form.onsubmit=e=>{e.preventDefault();save(op,row,new FormData(form),status);};
    card.append(form);
    form.querySelector("input,select,textarea").focus();
  }
  function suggestion(row){
    const card=node("article",null,"widget intervention");
    const head=node("div",null,"tools");
    const icon={attendance:"event_available",funding:"account_balance",counselling:"forum",subject:"menu_book",verify:"fact_check",assessments:"assignment",academic:"school",checkin:"event"};
    head.append(node("span",icon[row.kind],"material-icons plan-icon"),node("h2",row.title));
    card.append(head,node("p",row.reason,"evidence"),node("div",row.action,"plan-action"));
    const controls=node("div",null,"tools");
    const exists=data.plans.some(p=>!p.closed&&p.kind===row.kind);
    controls.append(node("span",exists?"Already planned":"Suggested follow-up · "+row.days+" days","muted"),
      exists?button("View plan",()=>switchTab("open")):button("Create plan",()=>editor(card,row,"create"),"primary"));
    card.append(controls);return card;
  }
  function plan(row){
    const card=node("article",null,"widget intervention");
    card.dataset.plan=row.id;
    const title=node("div",null,"tools");
    const names={planned:"Planned",active:"In progress",completed:"Completed",cancelled:"Cancelled"};
    title.append(node("h2",row.title),node("span",names[row.status],"badge"+(row.status==="completed"?" ok":"")));
    card.append(title,node("p",row.owner+" · Created "+displayDate(row.created)+" · "+(row.closed?"Closed "+displayDate(row.closed):"Follow-up "+displayDate(row.due)),row.overdue?"overdue":""),
      node("p",row.reason,"evidence"),node("div",row.action,"plan-action"));
    if(row.notes)card.append(node("div",(row.outcome?row.outcome+" · ":"")+row.notes,"review-note"));
    if(row.started){
      const msg=row.delta==null?(row.before==null?"No baseline screening at the start of this plan.":row.closed?"No comparable screening at closure.":"No later screening with the same semester and model yet."):
        "Score "+row.before.toFixed(2)+" → "+row.after.toFixed(2)+" · "+(row.delta>0?"+":"")+row.delta.toFixed(2)+" points. This change cannot establish the effect of support.";
      card.append(node("p",msg));
    }
    if(!row.closed&&row.editable){
      const actions=node("div",null,"tools");
      const error=node("p",null,"error");
      actions.append(row.status==="planned"?button("Start plan",()=>save("start",row,new FormData(),error),"primary"):
        button("Review & close",()=>editor(card,row,"complete"),"primary"),
        button("Reschedule",()=>editor(card,row,"reschedule")),button("Cancel",()=>editor(card,row,"cancel")));
      card.append(actions,error);
    }
    return card;
  }
  function switchTab(name){
    tab=name;
    for(const b of box.querySelectorAll("[data-support-tab]"))b.setAttribute("aria-pressed",String(b.dataset.supportTab===tab));
    const list=tab==="suggest"?data.suggestions.map(suggestion):data.plans.filter(p=>Boolean(p.closed)===(name==="past")).map(plan);
    cards.replaceChildren(...list);
    if(!list.length)cards.append(node("div",name==="past"?"Completed and cancelled plans will appear here.":"No open plans. Choose Suggested to review support options.","widget muted"));
  }
  function render(){
    $("supportName").textContent=data.student;
    const s=data.screening;
    $("supportScore").textContent=s?"S"+s.semester+" · "+s.score.toFixed(2)+" / 100":"No saved screening";
    $("supportScore").className="badge"+(s?.flagged?" warn":"");
    $("supportNote").textContent=s?"Using the latest saved screening and available student records.":"Based on student records only. Save a screening to include SHAP evidence.";
    const queue=data.queue;
    $("queueCount").textContent=queue.length+" open";
    $("queueScope").textContent=(box.dataset.scope==="student"?"This student":"All students")+" · Earliest follow-up first · UTC";
    $("queueStats").replaceChildren();
    for(const [name,count] of [["Overdue",queue.filter(r=>r.due<data.today).length],["Today",queue.filter(r=>r.due===data.today).length],["Upcoming",queue.filter(r=>r.due>data.today).length]]){
      const item=node("div");item.append(node("strong",count),node("small",name));$("queueStats").append(item);
    }
    const list=$("queueList");list.replaceChildren();
    if(!queue.length)list.append(node("p","Save a plan to add its follow-up here."));
    for(const row of queue){
      const b=button("",async()=>{
        student.value=row.student_id;tab="open";
        if(await load())cards.querySelector('[data-plan="'+row.pk+'"]')?.scrollIntoView({block:"center"});
      },"queue-item");
      b.append(node("strong",row.student__name),node("span",row.title),node("small",displayDate(row.due)+" · "+(row.owner__username||"Unassigned"),row.due<data.today?"overdue":""));
      list.append(b);
    }
    switchTab(tab);
  }
  async function request(url,options={}){
    const res=await fetch(url,{cache:"no-store",...options});
    if(!res.headers.get("content-type")?.includes("application/json"))throw new Error("Check your session and refresh.");
    const result=await res.json();
    if(!res.ok)throw new Error(result.error||"Could not load support plans.");
    return result;
  }
  async function load(){
    const id=++version;
    $("supportLayout").hidden=true;$("supportStatus").hidden=false;
    if(!student.value){$("supportStatus").textContent="Choose a student to begin.";return false;}
    $("supportStatus").textContent="Loading student support…";
    try{
      const result=await request(box.dataset.url+"?student="+student.value+"&scope="+box.dataset.scope);
      if(id!==version)return false;
      data=result;render();
      $("supportStatus").hidden=true;$("supportLayout").hidden=false;return true;
    }catch(err){if(id===version)$("supportStatus").textContent=err.message;return false;}
  }
  async function save(op,row,fields,status){
    if(busy)return;
    busy=true;box.inert=true;
    fields.set("student",student.value);fields.set("op",op);
    for(const key of ["id","kind","revision","evidence"])if(row[key]!=null)fields.set(key,row[key]);
    try{
      await request(box.dataset.url,{method:"POST",body:fields,headers:{"X-CSRFToken":$("academicForm").elements.csrfmiddlewaretoken.value}});
      tab=["cancel","complete"].includes(op)?"past":"open";
      window.trinityNotify(({create:"Plan saved.",start:"Plan started.",reschedule:"Follow-up rescheduled.",complete:"Review saved.",cancel:"Plan cancelled."})[op]);
      await load();
      $("macContent").scrollTop=0;
    }catch(err){status.textContent=err.message;}
    finally{box.inert=false;busy=false;}
  }
  for(const b of box.querySelectorAll("[data-support-tab]"))b.onclick=()=>switchTab(b.dataset.supportTab);
  overview.addEventListener("click",e=>{
    const btn=e.target.closest("[data-support-open]");
    if(!btn)return;
    back=btn;
    const options=Array.from($("screenStudent").options).filter(o=>o.value&&o.value!=="demo");
    student.replaceChildren(...options.map(o=>new Option(o.text,o.value)));
    student.value=btn.dataset.supportOpen||options.find(o=>o.dataset.semester)?.value||options[0]?.value||"";
    overview.hidden=true;box.hidden=false;tab="suggest";$("macContent").scrollTop=0;load();
  });
  student.onchange=()=>{tab="suggest";load();};
  $("supportRefresh").onclick=load;
  $("supportBack").onclick=()=>{version++;box.hidden=true;overview.hidden=false;$("macContent").scrollTop=0;back.focus({preventScroll:true});};
})();