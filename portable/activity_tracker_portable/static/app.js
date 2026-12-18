"use strict";
const $ = id => document.getElementById(id);
const views = {Calendar:"calendar", Games:"games", Deadlines:"deadlines", Dailies:"dailies", Plans:"plannedSessions", Data:"data"};
let state, view = "calendar", selected = localDate(new Date()), month = selected.slice(0,7), edit = null;
function localDate(d) {
  return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
}
function dateObj(s) { return new Date(s+"T12:00:00"); }
function shift(s,n) { const d=dateObj(s); d.setDate(d.getDate()+n); return localDate(d); }
function element(tag, text, cls) {
  const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(cls)e.className=cls; return e;
}
function button(label, fn, cls) {const b=element("button",label,cls);b.type="button";b.onclick=fn;return b;}
function error(e) { $("error").textContent=e.message||String(e);$("error").hidden=false;clearTimeout(error.timer);error.timer=setTimeout(()=>$("error").hidden=true,6000); }
async function api(path, body) {
  const r=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const data=await r.json(); if(!r.ok)throw Error(data.error||r.statusText);return data;
}
async function refresh() { state=await api("/api/state"); render(); }
function minutes(n) {return n===null||n===undefined?"Unknown":n>=60?Math.floor(n/60)+"h "+(n%60? n%60+"m":""):n+"m";}
function sum(rows) {return rows.reduce((n,r)=>n+(r.minutes||0),0);}
function render() {
  $("nav").replaceChildren();
  for(const [label,key] of Object.entries(views)) $("nav").append(button(label,()=>{view=key;render();},key===view?"active":""));
  $("main").replaceChildren();
  if(view==="calendar") calendar();
  else if(view==="data") dataView();
  else collectionView(view);
}
function calendar() {
  const main=$("main"), bar=element("div",undefined,"toolbar");
  function change(n) {const d=dateObj(month+"-01");d.setMonth(d.getMonth()+n);month=localDate(d).slice(0,7);selected=month+"-01";render();}
  bar.append(element("h2",dateObj(month+"-01").toLocaleDateString(undefined,{month:"long",year:"numeric"})),button("‹",()=>change(-1)),button("Today",()=>{selected=localDate(new Date());month=selected.slice(0,7);render();}),button("›",()=>change(1)));
  main.append(bar);
  const grid=element("div",undefined,"grid"), monday=state.preferences.weekStartsOn!=="sunday";
  const days=monday?["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]:["Sun","Mon","Tue","Wed","Thu","Fri","Sat"];
  days.forEach(d=>grid.append(element("div",d,"weekday")));
  const first=month+"-01", offset=(dateObj(first).getDay()+(monday?6:0))%7, start=shift(first,-offset);
  for(let i=0;i<42;i++){
    const s=shift(start,i), rows=state.entries.filter(r=>r.date===s), b=button("",()=>{selected=s;if(!s.startsWith(month))month=s.slice(0,7);render();},"day"+(s===selected?" selected":"")+(!s.startsWith(month)?" out":""));
    b.append(element("strong",String(dateObj(s).getDate())));
    if(rows.length)b.append(element("span",minutes(sum(rows))+(rows.some(r=>r.minutes==null)?" + journal":""),"total"));
    const chips=element("div",undefined,"chips");rows.slice(0,3).forEach(r=>chips.append(element("span",r.subject,"chip")));b.append(chips);grid.append(b);
  }
  main.append(grid);
  const rows=state.entries.filter(r=>r.date===selected);
  const section=element("section",undefined,"section");
  section.append(element("h2",dateObj(selected).toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"})),element("p",minutes(sum(rows))+" recorded · "+rows.filter(r=>r.minutes==null).length+" journal-only","muted"));
  const stack=element("div",undefined,"stack");
  rows.forEach(r=>stack.append(card("entries",r)));if(!rows.length)stack.append(element("p","No activity recorded.","empty"));
  section.append(stack,button("Log activity for this day",()=>openEditor("entries",null)));main.append(section);
}
function card(collection,r) {
  const c=element("article",undefined,"card"), row=element("div",undefined,"row"), info=element("div");
  info.append(element("h3",r.subject||r.name||r.title||r.id||r.key||"Record"));
  const meta=collection==="entries"?[minutes(r.minutes),r.categoryId||r.category,r.intention]:[r.date,r.tier,r.dateQuality,r.priority,r.status,r.importance];
  info.append(element("p",meta.filter(Boolean).join(" · "),"tag"));
  row.append(info,button("Edit",()=>openEditor(collection,r)));c.append(row);
  if(r.note||r.notes||r.progress)c.append(element("p",r.note||r.notes||r.progress,"muted"));
  return c;
}
function collectionView(collection) {
  const main=$("main"), bar=element("div",undefined,"toolbar");
  const labels={games:"Game rotation",deadlines:"Deadlines",dailies:"Daily checklist",plannedSessions:"Planned sessions",categories:"Categories",fieldDefinitions:"Field definitions",customFieldValues:"Custom field values"};
  bar.append(element("h2",labels[collection]||collection),button("+ Add",()=>openEditor(collection,null)));main.append(bar);
  if(collection==="dailies"){
    const input=element("input");input.type="date";input.value=selected;input.onchange=()=>{selected=input.value||selected;render();};main.append(input);
    const stack=element("div",undefined,"stack");
    state.dailies.filter(r=>r.active!==false).sort((a,b)=>(a.sortOrder||0)-(b.sortOrder||0)).forEach(r=>{
      const c=card(collection,r), done=state.dailyCompletions.find(x=>x.date===selected&&x.dailyId===r.id);
      const b=button(done&&done.completed?"✓ Completed":"Mark complete",async()=>{try{
        await api("/api/record",{collection:"dailyCompletions",record:{date:selected,dailyId:r.id,completed:!(done&&done.completed)}});await refresh();
      }catch(e){error(e);}});c.append(b);stack.append(c);
    });main.append(stack);return;
  }
  let rows=[...state[collection]];
  if(collection==="deadlines"||collection==="plannedSessions")rows.sort((a,b)=>(a.date||"").localeCompare(b.date||""));
  else rows.sort((a,b)=>(a.sortOrder||0)-(b.sortOrder||0));
  const cards=element("div",undefined,"cards");rows.forEach(r=>cards.append(card(collection,r)));main.append(cards);
  if(!rows.length)main.append(element("p","No records yet.","empty"));
}
function dataView() {
  const main=$("main");main.append(element("h2","Data and backups"),element("p","Export a complete JSON backup or merge a schemaVersion 1 backup. Existing IDs are preserved.","muted"));
  const a=element("a","Export JSON","button");a.href="/api/backup";a.download="activity-tracker-backup.json";main.append(a);
  const label=element("label","Import backup");const file=element("input");file.type="file";file.accept=".json,application/json";
  file.onchange=async()=>{try{if(!file.files[0])return;const data=JSON.parse(await file.files[0].text());
    if(!confirm("Merge this backup? Existing records will be kept."))return;
    const result=await api("/api/import",data);await refresh();alert(result.inserted+" records added, "+result.existing+" already present.");
  }catch(e){error(e);}finally{file.value="";}};label.append(file);main.append(label);
  const box=element("div",undefined,"section");box.append(element("h3","Settings and definitions"));
  for(const collection of ["preferences","categories","fieldDefinitions","customFieldValues"]){
    if(collection==="preferences"){box.append(button("Edit preferences",()=>openEditor(collection,state.preferences)));continue;}
    box.append(button(collection,()=>{view=collection;render();}));
  }main.append(box);
}
function openEditor(collection, record) {
  const defaults={
    entries:{date:selected,subject:"",minutes:null,category:"other",categoryId:"other",intention:"unclassified",note:"",displacedActivity:""},
    games:{id:crypto.randomUUID(),name:"",tier:"secondary",progress:"",next:""},
    deadlines:{id:crypto.randomUUID(),game:"",title:"",date:selected,dateQuality:"estimated",priority:"soft",done:false},
    dailies:{id:crypto.randomUUID(),name:"",importance:"soft",active:true},
    plannedSessions:{id:crypto.randomUUID(),date:selected,subject:"",category:"other",status:"planned",plannedMinutes:null},
    categories:{id:crypto.randomUUID(),name:"",active:true},
    fieldDefinitions:{key:"",displayName:"",fieldType:"short_text",recordType:"session",active:true},
    customFieldValues:{recordType:"session",recordId:"",key:"",value:""}
  };
  edit={collection,record:structuredClone(record||defaults[collection]||{}),isNew:!record};
  $("edit-title").textContent=(record?"Edit ":"Add ")+collection;
  const session=collection==="entries";$("session-fields").hidden=!session;$("json-label").hidden=session;
  if(session){
    const r=edit.record;$("date").value=r.date||selected;$("subject").value=r.subject||"";$("minutes").value=r.minutes??"";
    $("category").replaceChildren();
    const categories=state.categories.filter(c=>c.active!==false);
    if(!categories.length)for(const id of ["gaming","development","maintenance","life_admin","other"])categories.push({id,name:id.replace("_"," ")});
    categories.forEach(c=>{const o=element("option",c.name);o.value=c.id;$("category").append(o);});
    $("category").value=r.categoryId||r.category||"other";$("intention").value=r.intention||"unclassified";
    $("displaced").value=r.displacedActivity||"";$("note").value=r.note||"";
    $("custom").value=JSON.stringify(r.customFields||{},null,2);
  }else $("json").value=JSON.stringify(edit.record,null,2);
  $("editor").showModal();
}
$("edit-form").onsubmit=async e=>{e.preventDefault();try{
  const {collection,isNew}=edit;let r,custom;
  if(collection==="entries"){
    custom=JSON.parse($("custom").value||"{}");
    r={...edit.record,date:$("date").value,subject:$("subject").value,minutes:$("minutes").value?Number($("minutes").value):null,
      categoryId:$("category").value,intention:$("intention").value,displacedActivity:$("displaced").value,note:$("note").value};
    const cat=state.categories.find(c=>c.id===r.categoryId);r.category=cat?.legacyDomain||r.categoryId;
  }else r=JSON.parse($("json").value);
  if(collection==="preferences")await api("/api/preferences",r);
  else {
    const saved=await api("/api/record",{collection,record:r,create:isNew});
    edit.record=saved;edit.isNew=false;
    if(collection==="entries" && JSON.stringify(custom)!==JSON.stringify(saved.customFields||{}))
      await api("/api/custom-fields",{recordType:"session",recordId:saved.id,values:custom});
  }
  $("editor").close();await refresh();
}catch(err){error(err);}};
$("cancel").onclick=()=>$("editor").close();
$("new").onclick=()=>openEditor("entries",null);
refresh().catch(error);
