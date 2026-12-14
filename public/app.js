"use strict";
const $=s=>document.querySelector(s);
const brl=c=>(c<0?"-R$ ":"R$ ")+Math.abs(c/100).toLocaleString("pt-BR",{minimumFractionDigits:2,maximumFractionDigits:2});
const esc=s=>String(s??"").replace(/[&<>"]/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[m]));
const monthName=ym=>{const[y,m]=ym.split("-");return new Date(y,m-1,1).toLocaleDateString("pt-BR",{month:"short",year:"numeric"})};
const parseMoney=v=>{let t=String(v).trim().replace(/R\$\s?/,"");if(t.includes(","))t=t.replace(/\./g,"").replace(",",".");return Math.round(parseFloat(t)*100)||0};
const fmtInput=c=>(c/100).toFixed(2).replace(".",",");

/* ícones SVG pretos (linha, estilo padrão) — nenhum emoji */
const ICONS={
 home:'<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9 21v-6h6v6"/>',
 list:'<path d="M8 6h13M8 12h13M8 18h13"/><path d="M3.5 6h.01M3.5 12h.01M3.5 18h.01"/>',
 trending:'<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
 upload:'<path d="M12 16V4"/><path d="m6 10 6-6 6 6"/><path d="M4 20h16"/>',
 bar:'<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
 target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
 flag:'<path d="M5 21V4"/><path d="M5 4h13l-2.5 4L18 12H5"/>',
 download:'<path d="M12 4v12"/><path d="m6 10 6 6 6-6"/><path d="M4 20h16"/>',
 logout:'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 pencil:'<path d="M17 3a2.8 2.8 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>',
 x:'<path d="M18 6 6 18M6 6l12 12"/>',
 file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/>',
 calendar:'<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
 wallet:'<path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"/>',
 alert:'<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
 check:'<path d="M20 6 9 17l-5-5"/>',
 undo:'<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
 dollar:'<path d="M12 2v20"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
 mail:'<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
 lock:'<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
 key:'<circle cx="7.5" cy="15.5" r="4.5"/><path d="m11 12 9.5-9.5"/><path d="M16 7l3 3"/>',
};
const icon=n=>`<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]||""}</svg>`;
document.querySelectorAll("[data-icon]").forEach(el=>el.innerHTML=icon(el.dataset.icon));
$("#loginLogo").innerHTML=icon("dollar"); $("#brandLogo").innerHTML=icon("dollar");
$("#modalClose").innerHTML=`<span class="ic">${icon("x")}</span>`;

let state=null, tab="inicio";
let sim={extra:0, recurring:0, months:12};
let compareYear=new Date().getFullYear();
let importState={files:[], rawFiles:[], lastImportId:null, summary:null};
let selectedDay=null;

async function api(path,opts={}){
  const r=await fetch(path,{headers:{"Content-Type":"application/json"},...opts});
  if(r.status===401){showLogin();throw new Error("sessão expirada")}
  if(!r.ok)throw new Error((await r.json().catch(()=>({}))).error||"erro");
  return r.json();
}
/* telas de acesso: login, esqueci minha senha e redefinir senha */
let resetToken=new URLSearchParams(location.search).get("token")||"";
function showAuth(view){
  $("#login").classList.remove("hidden");$("#app").classList.add("hidden");
  $("#loginForm").classList.toggle("hidden",view!=="login");
  $("#forgotForm").classList.toggle("hidden",view!=="forgot");
  $("#resetForm").classList.toggle("hidden",view!=="reset");
}
function showLogin(){showAuth("login")}
async function authApi(path,body){
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(body)});
  const data=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(data.error||"algo deu errado; tente de novo");
  return data;
}
function setInfo(sel,text){const el=$(sel);el.textContent=text||"";el.classList.toggle("hidden",!text)}
async function load(){
  state=await api("/api/state");
  $("#login").classList.add("hidden");$("#app").classList.remove("hidden");
  $("#todayLabel").textContent=new Date(state.today+"T12:00").toLocaleDateString("pt-BR",{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  render();
}
$("#loginForm").onsubmit=async e=>{e.preventDefault();
  const f=new FormData(e.target);$("#loginError").textContent="";
  try{await authApi("/api/login",{email:f.get("email"),password:f.get("password")});await load()}
  catch(err){$("#loginError").textContent=err.message}};
$("#forgotLink").onclick=e=>{e.preventDefault();showAuth("forgot");
  history.replaceState(null,"","/esqueci-minha-senha")};
for(const id of ["#backToLogin1","#backToLogin2"])
  $(id).onclick=e=>{e.preventDefault();showAuth("login");history.replaceState(null,"","/")};
$("#forgotForm").onsubmit=async e=>{e.preventDefault();
  const f=new FormData(e.target);$("#forgotError").textContent="";setInfo("#forgotInfo","");
  try{const d=await authApi("/api/forgot-password",{email:f.get("email")});
    setInfo("#forgotInfo",d.message);e.target.reset()}
  catch(err){$("#forgotError").textContent=err.message}};
$("#resetForm").onsubmit=async e=>{e.preventDefault();
  const f=new FormData(e.target);$("#resetError").textContent="";
  if(f.get("password")!==f.get("confirm_password")){
    $("#resetError").textContent="As senhas não conferem.";return}
  try{const d=await authApi("/api/reset-password",
      {token:resetToken,password:f.get("password"),confirm_password:f.get("confirm_password")});
    resetToken="";history.replaceState(null,"","/");
    showAuth("login");setInfo("#loginInfo",d.message)}
  catch(err){$("#resetError").textContent=err.message}};
async function initAuth(){
  if(location.pathname==="/redefinir-senha"||resetToken){
    showAuth("reset");
    if(!resetToken){$("#resetError").textContent="Link incompleto. Peça um novo em “Esqueci minha senha”.";
      $("#resetSubmit").disabled=true;return}
    try{const d=await authApi("/api/reset-password/validate",{token:resetToken});
      if(!d.valid){$("#resetError").textContent="Este link é inválido ou já expirou. Peça um novo em “Esqueci minha senha”.";
        $("#resetSubmit").disabled=true}}
    catch(err){$("#resetError").textContent=err.message}
    return;
  }
  if(location.pathname==="/esqueci-minha-senha"){showAuth("forgot");return}
  try{const m=await (await fetch("/api/me")).json();
    if(m.user)await load();else showLogin()}
  catch{showLogin()}
}
$("#logout").onclick=async()=>{await api("/api/logout",{method:"POST",body:"{}"});showLogin()};
$("#btnImport").onclick=()=>{tab="importar";render()};
document.querySelectorAll("#sideNav button").forEach(b=>b.onclick=()=>{tab=b.dataset.tab;render()});

const TITLES={inicio:"Visão geral",lancamentos:"Lançamentos",previsao:"Previsão",importar:"Importar",
  comparar:"Comparar anos",orcamento:"Orçamento",metas:"Metas",relatorios:"Relatórios"};
function render(){
  document.querySelectorAll("#sideNav button").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  $("#pageTitle").textContent=TITLES[tab];
  ({inicio:vInicio,lancamentos:vLancamentos,previsao:vPrevisao,importar:vImportar,
    comparar:vComparar,orcamento:vOrcamento,metas:vMetas,relatorios:vRelatorios}[tab])();
}

/* gráficos SVG */
function lineChart(series,labels){
  const W=760,H=260,P=44,all=series.flatMap(s=>s.values);
  let min=Math.min(0,...all),max=Math.max(0,...all);if(min===max)max+=100;
  const X=i=>P+i*(W-2*P)/Math.max(1,labels.length-1),Y=v=>H-P-(v-min)*(H-2*P)/(max-min);
  let g=`<line x1="${P}" y1="${Y(0)}" x2="${W-P}" y2="${Y(0)}" stroke="#b3261e" stroke-dasharray="4 4"/>`;
  series.forEach(s=>{
    g+=`<path d="M${s.values.map((v,i)=>X(i)+","+Y(v)).join(" L")}" fill="none" stroke="${s.color}" stroke-width="3" stroke-linejoin="round"/>`;
    s.values.forEach((v,i)=>{g+=`<circle cx="${X(i)}" cy="${Y(v)}" r="3.5" fill="${s.color}"><title>${esc(labels[i])}: ${brl(v)}</title></circle>`});
  });
  labels.forEach((l,i)=>{if(i%2===0||labels.length<=6)g+=`<text x="${X(i)}" y="${H-12}" font-size="13" text-anchor="middle" fill="#6b7280">${esc(l)}</text>`});
  g+=`<text x="${P}" y="18" font-size="13" fill="#6b7280">${brl(max)}</text><text x="${P}" y="${H-P+18}" font-size="13" fill="#6b7280">${brl(min)}</text>`;
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>
    <p class="muted">${series.map(s=>`<span style="color:${s.color}">●</span> ${esc(s.name)}`).join(" &nbsp; ")}</p>`;
}
function barChart(items){
  const W=760,H=260,P=44,max=Math.max(1,...items.flatMap(i=>[i.a,i.b]));
  const bw=(W-2*P)/items.length;let g="";
  items.forEach((it,i)=>{const x=P+i*bw;
    g+=`<rect x="${x+3}" y="${H-P-it.a/max*(H-2*P)}" width="${bw/2-5}" height="${it.a/max*(H-2*P)}" fill="#111827" rx="3"><title>${esc(it.label)}: ${brl(it.a)}</title></rect>`;
    g+=`<rect x="${x+bw/2+1}" y="${H-P-it.b/max*(H-2*P)}" width="${bw/2-5}" height="${it.b/max*(H-2*P)}" fill="#c7cedb" rx="3"><title>${esc(it.label)} ano anterior: ${brl(it.b)}</title></rect>`;
    g+=`<text x="${x+bw/2}" y="${H-12}" font-size="12" text-anchor="middle" fill="#6b7280">${esc(it.label)}</text>`});
  return `<svg class="chart" viewBox="0 0 ${W} ${H}">${g}</svg>
    <p class="muted"><span style="color:#111827">●</span> ano selecionado &nbsp; <span style="color:#c7cedb">●</span> ano anterior</p>`;
}
function donut(parts){
  const total=parts.reduce((a,p)=>a+p.value,0)||1;let acc=0;
  const colors=["#111827","#0a9d63","#1414b8","#d97706","#5b5bd6","#b3261e","#6b7280","#0891b2"];
  const R=80,C=2*Math.PI*R;
  const segs=parts.map((p,i)=>{const frac=p.value/total;const s=
    `<circle cx="100" cy="100" r="${R}" fill="none" stroke="${colors[i%colors.length]}" stroke-width="26"
      stroke-dasharray="${frac*C} ${C}" stroke-dashoffset="${-acc*C}" transform="rotate(-90 100 100)"><title>${esc(p.label)}: ${brl(p.value)}</title></circle>`;
    acc+=frac;return s}).join("");
  const legend=parts.map((p,i)=>`<div class="tx"><span style="color:${colors[i%colors.length]}">●</span>
    <div class="info"><b>${esc(p.label)}</b><span>${Math.round(p.value/total*100)}% das despesas do mês</span></div>
    <span class="amount">${brl(p.value)}</span></div>`).join("");
  return `<div style="display:flex;gap:24px;flex-wrap:wrap;align-items:center">
    <svg width="200" height="200" viewBox="0 0 200 200">${segs}
    <text x="100" y="96" text-anchor="middle" font-size="13" fill="#6b7280">Despesas</text>
    <text x="100" y="118" text-anchor="middle" font-size="17" font-weight="800">${brl(total)}</text></svg>
    <div style="flex:1;min-width:240px">${legend||'<p class="muted">Sem despesas neste mês.</p>'}</div></div>`;
}

function txRow(tx){
  const rec={none:"",weekly:" · semanal",monthly:" · mensal",yearly:" · anual"}[tx.recurrence]||"";
  const future=tx.date>state.today?' <span class="badge gray">previsto</span>':"";
  return `<div class="tx"><div class="info"><b>${esc(tx.description||tx.category)}</b>
    <span>${esc(tx.category)} · ${new Date(tx.date+"T12:00").toLocaleDateString("pt-BR")}${rec}${future}</span></div>
    <span class="amount ${tx.type==="income"?"pos":"neg"}">${tx.type==="income"?"+":"−"} ${brl(tx.amount_cents)}</span>
    <button class="ghost" onclick="editTx(${tx.id})" title="Editar"><span class="ic">${icon("pencil")}</span></button></div>`;
}
const hasExamples=()=>state.transactions.some(t=>t.description.startsWith("EXEMPLO"));
async function examples(add){await api(add?"/api/examples":"/api/examples/remove",{method:"POST",body:"{}"});load()}

function vInicio(){
  const f=state.forecast,r0=f.rows[0];
  const recent=[...state.transactions].sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id).slice(0,8);
  const cats=state.month_categories.filter(c=>c.expense_cents>0)
    .map(c=>({label:c.category,value:c.expense_cents}));
  $("#main").innerHTML=`
  <div class="grid">
    <div class="stat"><span>Saldo atual (realizado)</span><b>${brl(state.balance_cents)}</b>
      <small class="muted">hoje</small></div>
    <div class="stat"><span>Saldo projetado no fim do mês</span><b class="${r0.balance_cents<0?"neg":""}">${brl(r0.balance_cents)}</b>
      <small class="muted">estimado</small></div>
    <div class="stat"><span>Receitas previstas no mês</span><b class="pos">${brl(r0.income_cents)}</b>
      <small class="muted">agendadas e recorrentes</small></div>
    <div class="stat"><span>Despesas previstas no mês</span><b class="neg">${brl(r0.expense_cents)}</b>
      <small class="muted">inclui variável estimado de ${brl(r0.variable_estimate_cents)}</small></div>
  </div>
  ${state.transactions.length===0?`<div class="card"><h2>Comece por aqui</h2>
    <p class="muted">O sistema começa vazio. Lance sua primeira receita ou despesa, importe uma planilha ou
    extrato do banco, ou carregue exemplos marcados para ver como funciona.</p>
    <div class="controls"><button class="primary" onclick="openTx()">Novo lançamento</button>
    <button class="ghost-btn" onclick="tab='importar';render()">Importar arquivo</button>
    <button class="ghost-btn" onclick="examples(true)">Carregar exemplos</button></div></div>`:""}
  <div class="cols">
    <div class="card"><h2>Evolução do saldo projetado</h2>
      ${lineChart([{name:"Saldo projetado",color:"#0a9d63",values:f.rows.map(r=>r.balance_cents)}],
                   f.rows.map(r=>monthName(r.month)))}
      <p class="muted">Gasto variável estimado: ${brl(f.variable_average_cents)}/mês (${esc(f.variable_source)}).</p></div>
    <div class="card"><h2>Despesas do mês por categoria</h2>${donut(cats)}</div>
  </div>
  <div class="cols">
    <div class="card"><h2>Lançamentos recentes</h2>
      ${recent.map(txRow).join("")||'<p class="muted">Nenhum lançamento ainda.</p>'}
      ${hasExamples()?`<button class="ghost-btn" onclick="examples(false)">Remover exemplos</button>`:""}</div>
    <div class="card"><h2>Configuração rápida</h2>
      <label>Saldo inicial (R$)<input id="cfgInitial" inputmode="decimal" value="${fmtInput(+state.settings.initial_balance_cents||0)}"></label>
      <label>Orçamento mensal (R$)<input id="cfgBudget" inputmode="decimal" value="${fmtInput(+state.settings.monthly_budget_cents||0)}"></label>
      <label>Gasto variável estimado/mês (R$, vazio = automático)
        <input id="cfgVar" inputmode="decimal" value="${state.settings.variable_estimate_cents!==""&&state.settings.variable_estimate_cents!=null?fmtInput(+state.settings.variable_estimate_cents):""}"></label>
      <label style="display:flex;gap:8px;align-items:center;color:var(--ink)">
        <input type="checkbox" id="cfgIncludeVar" style="width:auto" ${state.settings.include_variable!=="0"?"checked":""}>
        Incluir gasto variável estimado na previsão</label>
      <button class="primary" onclick="saveCfg()">Salvar</button></div>
  </div>`;
}
async function saveCfg(){await api("/api/settings",{method:"POST",body:JSON.stringify({
  initial_balance_cents:parseMoney($("#cfgInitial").value),
  monthly_budget_cents:parseMoney($("#cfgBudget").value),
  variable_estimate_cents:$("#cfgVar").value.trim()===""?"":parseMoney($("#cfgVar").value),
  include_variable:$("#cfgIncludeVar").checked?"1":"0"})});load()}

let txFilter="all", txSearch="";
function vLancamentos(){
  let list=[...state.transactions].sort((a,b)=>b.date.localeCompare(a.date)||b.id-a.id);
  if(txFilter!=="all")list=list.filter(t=>t.type===txFilter);
  if(txSearch){const q=txSearch.toLowerCase();
    list=list.filter(t=>(t.description+" "+t.category).toLowerCase().includes(q))}
  $("#main").innerHTML=`<div class="card">
    <div class="controls" style="justify-content:space-between">
      <div class="controls">
        <button class="${txFilter==="all"?"primary":"ghost-btn"}" onclick="txFilter='all';render()">Todos</button>
        <button class="${txFilter==="income"?"primary":"ghost-btn"}" onclick="txFilter='income';render()">Receitas</button>
        <button class="${txFilter==="expense"?"primary":"ghost-btn"}" onclick="txFilter='expense';render()">Despesas</button>
      </div>
      <label style="min-width:240px">Buscar<input id="txSearch" value="${esc(txSearch)}" placeholder="descrição ou categoria"></label>
    </div>
    <div style="margin-top:14px">${list.map(txRow).join("")||'<p class="muted">Nenhum lançamento encontrado.</p>'}</div>
    ${hasExamples()?`<button class="ghost-btn" onclick="examples(false)">Remover exemplos</button>`:""}
  </div>`;
  $("#txSearch").oninput=e=>{txSearch=e.target.value;const v=e.target.value;render();
    const el=$("#txSearch");el.focus();el.setSelectionRange(v.length,v.length)};
}

/* ---------- Previsão + grade dia a dia ---------- */
const WEEKDAYS=["seg.","ter.","qua.","qui.","sex.","sáb.","dom."];
const MONTHS_PT=["JANEIRO","FEVEREIRO","MARÇO","ABRIL","MAIO","JUNHO","JULHO","AGOSTO","SETEMBRO","OUTUBRO","NOVEMBRO","DEZEMBRO"];
async function vPrevisao(){
  $("#main").innerHTML='<div class="card"><p class="muted">Calculando previsão…</p></div>';
  const [data,daily]=await Promise.all([
    api(`/api/forecast?extra_now=${sim.extra}&extra_recurring=${sim.recurring}`),
    api(`/api/forecast/daily?months=${sim.months}&extra_now=${sim.extra}&extra_recurring=${sim.recurring}`)]);
  const base=data.base,scen=data.scenario;
  const simulating=sim.extra>0||sim.recurring>0;
  const firstNegDay=(()=>{for(const m of daily.months)for(const d of m.days)
    if(!d.today&&d.date>state.today&&d.balance_cents<0)return d.date;return null})();
  const alerts=[];
  if(simulating){
    alerts.push(`<div class="alert"><b>Simulação ativa:</b> gasto extra de ${brl(sim.extra)} neste mês`+
      (sim.recurring?` e ${brl(sim.recurring)}/mês nos seguintes`:"")+
      `. Impacto no saldo em 12 meses: <b class="neg">${brl(data.impact_12m_cents)}</b>.`+
      (data.save_monthly_to_recover_cents?` Para voltar ao cenário atual em 12 meses, economize <b>${brl(data.save_monthly_to_recover_cents)}/mês</b>.`:"")+`</div>`);
  }
  if(firstNegDay)alerts.push(`<div class="alert bad"><b>Saldo negativo previsto</b> a partir de ${new Date(firstNegDay+"T12:00").toLocaleDateString("pt-BR")}`+
    (data.save_monthly_to_avoid_negative_cents?`. Economizar <b>${brl(data.save_monthly_to_avoid_negative_cents)}/mês</b> evitaria o negativo.`:"")+`</div>`);
  if(data.over_budget_months.length)alerts.push(`<div class="alert"><b>Orçamento estourado</b> em: ${data.over_budget_months.map(monthName).join(", ")}.</div>`);
  if(!alerts.length)alerts.push(`<div class="alert good">Nenhum mês negativo nem estouro de orçamento na projeção atual.</div>`);

  const grid=daily.months.map(m=>`<div class="daily-month">
    <div class="daily-head"><small>${m.year}</small>${MONTHS_PT[m.month_num-1]}</div>
    <div class="daily-cols"><span>Data</span><span>Saldo</span></div>
    ${m.days.map(d=>`<button class="day ${d.weekend?"weekend":""} ${d.balance_cents<0?"negative":""} ${d.today?"today":""} ${d.change_cents?"changed":""}"
      onclick="showDay('${d.date}')" title="${esc(d.date)}">
      <span class="d">${String(d.day).padStart(2,"0")} - ${WEEKDAYS[d.weekday]}${d.change_cents?' <span class="dot">•</span>':""}</span>
      <span class="b">${brl(d.balance_cents)}</span></button>`).join("")}
  </div>`).join("");

  const rows=scen.rows.map((r,i)=>`<tr><td>${monthName(r.month)}</td>
    <td class="pos">${brl(r.income_cents)}</td><td class="neg">${brl(r.expense_cents)}</td>
    <td class="${r.net_cents<0?"neg":"pos"}">${brl(r.net_cents)}</td>
    <td class="${r.balance_cents<0?"neg":""}"><b>${brl(r.balance_cents)}</b></td>
    <td>${brl(base.rows[i].balance_cents)}</td>
    <td>${r.negative?'<span class="badge red">negativo</span>':r.over_budget?'<span class="badge red">estoura orçamento</span>':'<span class="badge green">ok</span>'}</td></tr>`).join("");

  $("#main").innerHTML=`
  <div class="card"><h2>E se eu gastar demais?</h2>
    <div class="controls">
      <label>Gasto extra neste mês: <b id="simExtraLabel">${brl(sim.extra)}</b>
        <input type="range" id="simExtra" min="0" max="2000000" step="5000" value="${sim.extra}"></label>
      <label>Ou digite (R$)<input id="simExtraNum" inputmode="decimal" value="${fmtInput(sim.extra)}"></label>
      <label>Gasto extra todo mês: <b id="simRecLabel">${brl(sim.recurring)}</b>
        <input type="range" id="simRec" min="0" max="1000000" step="2500" value="${sim.recurring}"></label>
      <label>Ou digite (R$)<input id="simRecNum" inputmode="decimal" value="${fmtInput(sim.recurring)}"></label>
      <button class="ghost-btn" onclick="sim={extra:0,recurring:0,months:sim.months};render()">Limpar simulação</button>
    </div>
    <p class="muted">Premissas: recorrentes e agendados + gasto variável estimado de ${brl(base.variable_average_cents)}/mês
      (${esc(base.variable_source)}). Realizado até hoje; depois disso é previsão/estimativa.</p>
    ${alerts.join("")}
    ${lineChart([
      {name:"Cenário atual",color:"#0a9d63",values:base.rows.map(r=>r.balance_cents)},
      ...(simulating?[{name:"Com gasto extra",color:"#b3261e",values:scen.rows.map(r=>r.balance_cents)}]:[])],
      base.rows.map(r=>monthName(r.month)))}
  </div>
  <div class="card"><div class="controls" style="justify-content:space-between">
      <h2 style="margin:0">Saldo dia a dia</h2>
      <label>Período<select id="simMonths">
        ${[6,12,18,24].map(n=>`<option value="${n}" ${sim.months===n?"selected":""}>${n} meses</option>`).join("")}
      </select></label></div>
    <p class="muted">Saldo projetado ao fim de cada dia. Fins de semana em preto, saldo negativo em vermelho,
      hoje com contorno. Clique num dia para ver os lançamentos dele.</p>
    <div class="daily-wrap"><div class="daily">${grid}</div></div>
    <div id="dayDetail" style="margin-top:16px"></div>
  </div>
  <div class="card"><h2>Projeção mês a mês</h2><div class="table-wrap"><table>
    <tr><th>Mês</th><th>Receitas previstas</th><th>Despesas previstas</th><th>Resultado</th>
    <th>Saldo projetado</th><th>Saldo sem extra</th><th>Situação</th></tr>${rows}</table></div></div>`;
  window._daily=daily;
  const bind=(range,num,key,label)=>{
    $(range).oninput=e=>{sim[key]=+e.target.value;$(label).textContent=brl(sim[key]);$(num).value=fmtInput(sim[key])};
    $(range).onchange=()=>render();
    $(num).onchange=e=>{sim[key]=Math.max(0,parseMoney(e.target.value));render()};
  };
  bind("#simExtra","#simExtraNum","extra","#simExtraLabel");
  bind("#simRec","#simRecNum","recurring","#simRecLabel");
  $("#simMonths").onchange=e=>{sim.months=+e.target.value;render()};
  if(selectedDay)showDay(selectedDay,true);
}
function showDay(dateStr,keep){
  selectedDay=dateStr;
  const day=(window._daily?.months||[]).flatMap(m=>m.days).find(d=>d.date===dateStr);
  const el=$("#dayDetail");if(!day||!el)return;
  const items=day.items.length?day.items.map(i=>`<div class="tx"><div class="info">
      <b>${esc(i.description)}</b><span>${esc(i.category)} · ${esc(i.situation)}</span></div>
      <span class="amount ${i.type==="income"?"pos":"neg"}">${i.type==="income"?"+":"−"} ${brl(i.amount_cents)}</span></div>`).join("")
    :'<p class="muted">Nenhum lançamento neste dia; o saldo se mantém.</p>';
  el.innerHTML=`<div class="alert" style="background:#f8fafc;border-color:var(--line)">
    <b>${new Date(dateStr+"T12:00").toLocaleDateString("pt-BR",{weekday:"long",day:"numeric",month:"long",year:"numeric"})}</b>
    · saldo ao fim do dia: <b class="${day.balance_cents<0?"neg":""}">${brl(day.balance_cents)}</b>
    · variação do dia: <b class="${day.change_cents<0?"neg":day.change_cents>0?"pos":""}">${brl(day.change_cents)}</b>
    ${items}</div>`;
  if(!keep)el.scrollIntoView({behavior:"smooth",block:"nearest"});
}

/* ---------- Importar ---------- */
function fileToBase64(file){return new Promise((res,rej)=>{const r=new FileReader();
  r.onload=()=>res(String(r.result).split(",")[1]||"");r.onerror=rej;r.readAsDataURL(file)})}
async function parseImport(payload){
  const data=await api("/api/import/parse",{method:"POST",body:JSON.stringify(payload)});
  importState.files=data.files;importState.summary=null;render();
}
async function handleFiles(fileList){
  const files=[...fileList];if(!files.length)return;
  importState.rawFiles=await Promise.all(files.map(async f=>({name:f.name,content_base64:await fileToBase64(f)})));
  await parseImport({files:importState.rawFiles});
}
function vImportar(){
  const summary=importState.summary?`<div class="alert good"><b>Importação concluída:</b>
    ${importState.summary.income_count} entrada(s) somando ${brl(importState.summary.income_cents)} e
    ${importState.summary.expense_count} gasto(s) somando ${brl(importState.summary.expense_cents)}.
    <button class="ghost-btn" style="margin-left:10px" onclick="undoImport()"><span class="ic">${icon("undo")}</span>Desfazer importação</button></div>`:"";
  const previews=importState.files.map((f,fi)=>{
    if(f.error)return `<div class="card"><h3>${esc(f.name)}</h3><div class="alert bad">${esc(f.error)}</div></div>`;
    const mapping=f.headers?`<div class="mapping">${["date","description","amount","debit","credit","category","type","recurrence"]
      .map(field=>`<label>${{date:"Data",description:"Descrição",amount:"Valor",debit:"Débito",credit:"Crédito",category:"Categoria",type:"Tipo",recurrence:"Recorrência"}[field]}
        <select onchange="remap(${fi},'${field}',this.value)">
          <option value="">— não usar —</option>
          ${f.headers.map((h,i)=>`<option value="${i}" ${f.mapping&&f.mapping[field]===i?"selected":""}>${esc(h)}</option>`).join("")}
        </select></label>`).join("")}</div>`:"";
    const rows=f.rows.map((r,ri)=>`<tr class="${r.duplicate?"duplicate":""}">
      <td><input type="checkbox" style="width:auto" ${r.selected?"checked":""}
        onchange="importState.files[${fi}].rows[${ri}].selected=this.checked;updateImportTotals()"></td>
      <td class="num">${new Date(r.date+"T12:00").toLocaleDateString("pt-BR")}</td>
      <td><input type="text" value="${esc(r.description)}"
        onchange="importState.files[${fi}].rows[${ri}].description=this.value"></td>
      <td><input type="text" value="${esc(r.category)}" list="cats"
        onchange="importState.files[${fi}].rows[${ri}].category=this.value"></td>
      <td><select onchange="importState.files[${fi}].rows[${ri}].type=this.value;updateImportTotals()">
        <option value="expense" ${r.type==="expense"?"selected":""}>Despesa</option>
        <option value="income" ${r.type==="income"?"selected":""}>Receita</option></select></td>
      <td class="num"><b class="${r.type==="income"?"pos":"neg"}">${r.type==="income"?"+":"−"} ${brl(r.amount_cents)}</b>
        ${r.duplicate?'<br><span class="badge gray">possível duplicado</span>':""}</td></tr>`).join("");
    return `<div class="card"><h3>${esc(f.name)} <span class="badge gray">${esc(f.format||"")}</span></h3>
      ${f.errors?`<p class="muted">${f.errors} linha(s) sem data/valor foram ignoradas (ex.: linha de saldo).</p>`:""}
      ${mapping}
      <div class="table-wrap"><table class="preview-table">
        <tr><th></th><th>Data</th><th>Descrição</th><th>Categoria</th><th>Tipo</th><th>Valor</th></tr>
        ${rows||'<tr><td colspan="6">Nenhum lançamento lido neste arquivo.</td></tr>'}</table></div></div>`;
  }).join("");
  const hasRows=importState.files.some(f=>f.rows&&f.rows.length);
  $("#main").innerHTML=`
  ${summary}
  <div class="card"><h2>Importar planilha ou extrato bancário</h2>
    <div class="dropzone" id="dropzone">
      <span class="ic">${icon("upload")}</span>
      <p><b>Arraste os arquivos aqui</b> ou</p>
      <label class="primary" style="display:inline-flex;cursor:pointer">Selecionar arquivos
        <input type="file" id="fileInput" multiple hidden
          accept=".csv,.tsv,.txt,.xlsx,.ofx,.qfx,.qif,.pdf"></label>
      <p class="muted">Planilha de lançamentos: CSV, TSV ou Excel (.xlsx). Extrato da conta: OFX, QIF ou CSV do banco.
        Vários arquivos de uma vez. Extrato em PDF não é lido — baixe do banco em OFX ou CSV.</p>
      <p><a href="/api/import/template.csv">Baixar modelo de planilha (CSV)</a></p>
    </div>
    <label>Ou cole o texto da planilha/extrato aqui
      <textarea id="pasteText" rows="5" placeholder="data;descricao;valor&#10;05/01/2026;Salário;5.000,00"></textarea></label>
    <button class="ghost-btn" onclick="parsePasted()">Ler texto colado</button>
  </div>
  ${previews}
  ${hasRows?`<div class="card"><h3>Confirmar importação</h3>
    <p id="importTotals" class="muted"></p>
    <label style="display:flex;gap:8px;align-items:center;color:var(--ink)">
      <input type="checkbox" id="keepBalance" style="width:auto" checked>
      Manter meu saldo atual (ajustar o saldo inicial para a importação não mudar o saldo de hoje)</label>
    <button class="primary" onclick="confirmImport()"><span class="ic light">${icon("check")}</span>Importar selecionados</button>
    <p class="muted">Nada é gravado antes desta confirmação. Duplicados já vêm desmarcados.</p></div>`:""}`;
  const dz=$("#dropzone"),fi=$("#fileInput");
  fi.onchange=()=>handleFiles(fi.files);
  ["dragover","dragenter"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.add("drag")}));
  ["dragleave","drop"].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove("drag")}));
  dz.addEventListener("drop",e=>handleFiles(e.dataTransfer.files));
  updateImportTotals();
}
function updateImportTotals(){
  const el=$("#importTotals");if(!el)return;
  let inc=0,exp=0,incN=0,expN=0;
  importState.files.forEach(f=>(f.rows||[]).forEach(r=>{if(!r.selected)return;
    if(r.type==="income"){inc+=r.amount_cents;incN++}else{exp+=r.amount_cents;expN++}}));
  el.textContent=`Selecionados: ${incN} entrada(s) de ${brl(inc)} e ${expN} gasto(s) de ${brl(exp)}.`;
}
async function remap(fi,field,value){
  const raw=importState.rawFiles[fi];if(!raw)return;
  const mapping={...(importState.files[fi].mapping||{})};
  if(value==="")delete mapping[field];else mapping[field]=+value;
  const data=await api("/api/import/parse",{method:"POST",
    body:JSON.stringify({files:[{...raw,mapping}]})});
  importState.files[fi]=data.files[0];render();
}
async function parsePasted(){
  const text=$("#pasteText").value.trim();if(!text)return;
  importState.rawFiles=[{name:"texto-colado.csv",
    content_base64:btoa(unescape(encodeURIComponent(text)))}];
  await parseImport({files:importState.rawFiles});
}
async function confirmImport(){
  const rows=importState.files.flatMap(f=>f.rows||[]).filter(r=>r.selected);
  if(!rows.length){alert("Nenhum lançamento selecionado.");return}
  const data=await api("/api/import/confirm",{method:"POST",
    body:JSON.stringify({rows,keep_balance:$("#keepBalance").checked})});
  importState.lastImportId=data.import_id;importState.summary=data.summary;
  importState.files=[];importState.rawFiles=[];
  state=await api("/api/state");render();
}
async function undoImport(){
  if(!importState.lastImportId)return;
  await api("/api/import/undo",{method:"POST",body:JSON.stringify({import_id:importState.lastImportId})});
  importState.lastImportId=null;importState.summary=null;
  state=await api("/api/state");render();
}

/* ---------- Comparar anos ---------- */
async function vComparar(){
  $("#main").innerHTML='<div class="card"><p class="muted">Calculando comparação…</p></div>';
  const d=await api(`/api/compare?year=${compareYear}`);
  const pct=(a,b)=>b?`${a-b>=0?"+":""}${Math.round((a-b)*1000/b)/10}%`.replace(".",","):"—";
  const tot=(arr,k)=>arr.reduce((s,m)=>s+m[k],0);
  const monthRows=d.months.map((m,i)=>{const p=d.prev_months[i];return `<tr>
    <td>${monthName(m.month)}</td><td class="pos">${brl(m.income_cents)}</td>
    <td class="neg">${brl(m.expense_cents)}</td><td>${brl(p.expense_cents)}</td>
    <td class="${m.expense_cents>p.expense_cents?"neg":"pos"}">${brl(m.expense_cents-p.expense_cents)} (${pct(m.expense_cents,p.expense_cents)})</td>
    <td class="${m.net_cents<0?"neg":"pos"}">${brl(m.net_cents)}</td></tr>`}).join("");
  const catRows=d.categories.map(c=>`<tr><td>${esc(c.category)}</td>
    <td class="neg">${brl(c.expense_cents)}</td><td>${brl(c.prev_expense_cents)}</td>
    <td class="${c.diff_cents>0?"neg":"pos"}">${brl(c.diff_cents)}${c.diff_pct!=null?` (${c.diff_pct>0?"+":""}${String(c.diff_pct).replace(".",",")}%)`:""}</td></tr>`).join("");
  const sameMonth=d.same_month_last_year&&d.current_month?`<div class="alert">
    <b>Mesmo mês do ano anterior:</b> despesas de ${brl(d.current_month.expense_cents)} agora contra
    ${brl(d.same_month_last_year.expense_cents)} em ${monthName(d.same_month_last_year.month)}
    (${pct(d.current_month.expense_cents,d.same_month_last_year.expense_cents)}).</div>`:"";
  $("#main").innerHTML=`
  <div class="grid">
    <div class="stat"><span>Receitas em ${d.year}</span><b class="pos">${brl(tot(d.months,"income_cents"))}</b>
      <small class="muted">ano anterior: ${brl(tot(d.prev_months,"income_cents"))}</small></div>
    <div class="stat"><span>Despesas em ${d.year}</span><b class="neg">${brl(tot(d.months,"expense_cents"))}</b>
      <small class="muted">ano anterior: ${brl(tot(d.prev_months,"expense_cents"))} (${pct(tot(d.months,"expense_cents"),tot(d.prev_months,"expense_cents"))})</small></div>
    <div class="stat"><span>Resultado em ${d.year}</span><b>${brl(tot(d.months,"net_cents"))}</b>
      <small class="muted">ano anterior: ${brl(tot(d.prev_months,"net_cents"))}</small></div>
  </div>
  ${sameMonth}
  <div class="card"><div class="controls" style="justify-content:space-between">
      <h2 style="margin:0">Despesas mês a mês: ${d.year} × ${d.year-1}</h2>
      <label>Ano<select id="compareYear">${[0,1,2,3].map(i=>{const y=new Date().getFullYear()-i;
        return `<option value="${y}" ${y===compareYear?"selected":""}>${y}</option>`}).join("")}</select></label></div>
    ${barChart(d.months.map((m,i)=>({label:monthName(m.month).split(" ")[0],
      a:m.expense_cents,b:d.prev_months[i].expense_cents})))}
    <div class="table-wrap"><table>
      <tr><th>Mês</th><th>Receitas</th><th>Despesas</th><th>Despesas ano anterior</th><th>Diferença</th><th>Resultado</th></tr>
      ${monthRows}</table></div></div>
  <div class="card"><h2>Despesas por categoria: ${d.year} × ${d.year-1}</h2>
    <div class="table-wrap"><table>
      <tr><th>Categoria</th><th>${d.year}</th><th>${d.year-1}</th><th>Diferença</th></tr>
      ${catRows||'<tr><td colspan="4">Sem despesas registradas.</td></tr>'}</table></div></div>`;
  $("#compareYear").onchange=e=>{compareYear=+e.target.value;render()};
}

/* ---------- Orçamento ---------- */
function vOrcamento(){
  const budget=+state.settings.monthly_budget_cents||0;
  const spent=state.month_categories.reduce((s,c)=>s+c.expense_cents,0);
  const pctUsed=budget?Math.min(100,Math.round(spent/budget*100)):0;
  const cats=[...new Set([...state.month_categories.map(c=>c.category),
    ...Object.keys(state.category_budgets)])];
  const rows=cats.map(cat=>{
    const spentCat=(state.month_categories.find(c=>c.category===cat)||{}).expense_cents||0;
    const limit=state.category_budgets[cat]||0;
    const pct=limit?Math.min(100,Math.round(spentCat/limit*100)):0;
    return `<div class="tx"><div class="info"><b>${esc(cat)}</b>
      <span>${brl(spentCat)} gastos no mês${limit?` de ${brl(limit)} (${pct}%)`:" · sem limite"}</span>
      ${limit?`<div class="progress ${spentCat>limit?"over":""}"><i style="width:${pct}%"></i></div>`:""}</div>
      <label style="margin:0;min-width:150px">Limite mensal (R$)
        <input inputmode="decimal" value="${limit?fmtInput(limit):""}" placeholder="sem limite"
          onchange="setCatBudget('${esc(cat).replace(/'/g,"\\'")}',this.value)"></label></div>`;
  }).join("");
  $("#main").innerHTML=`
  <div class="card"><h2>Orçamento mensal</h2>
    ${budget?`<p><b>${brl(spent)}</b> gastos de <b>${brl(budget)}</b> (${pctUsed}%) ·
      restam <b class="${budget-spent<0?"neg":"pos"}">${brl(budget-spent)}</b></p>
      <div class="progress ${spent>budget?"over":""}"><i style="width:${pctUsed}%"></i></div>`
      :'<p class="muted">Defina um orçamento mensal para acompanhar quanto já gastou e quanto resta.</p>'}
    <div class="controls"><label>Orçamento mensal (R$)
      <input id="budgetInput" inputmode="decimal" value="${budget?fmtInput(budget):""}"></label>
      <button class="primary" onclick="saveBudget()">Salvar</button></div></div>
  <div class="card"><h2>Limites por categoria</h2>
    ${rows||'<p class="muted">Nenhuma categoria ainda. Lance ou importe despesas para definir limites.</p>'}
    <div class="controls" style="margin-top:14px">
      <label>Nova categoria<input id="newCat" list="cats" placeholder="Ex.: Alimentação"></label>
      <label>Limite (R$)<input id="newCatLimit" inputmode="decimal" placeholder="0,00"></label>
      <button class="ghost-btn" onclick="setCatBudget(document.querySelector('#newCat').value,document.querySelector('#newCatLimit').value)">Adicionar limite</button>
    </div></div>`;
}
async function saveBudget(){await api("/api/settings",{method:"POST",
  body:JSON.stringify({monthly_budget_cents:parseMoney($("#budgetInput").value)})});load()}
async function setCatBudget(cat,val){if(!cat.trim())return;
  await api("/api/category-budget",{method:"POST",
    body:JSON.stringify({category:cat.trim(),limit_cents:parseMoney(val)})});load()}

/* ---------- Metas ---------- */
function vMetas(){
  const goals=state.goals.map(g=>{
    const pct=g.target_cents?Math.min(100,Math.round(g.saved_cents/g.target_cents*100)):0;
    return `<div class="card"><div class="controls" style="justify-content:space-between">
      <h3 style="margin:0">${esc(g.name)}</h3>
      <button class="ghost" onclick="deleteGoal(${g.id})" title="Excluir meta"><span class="ic">${icon("x")}</span></button></div>
      <p><b>${brl(g.saved_cents)}</b> de <b>${brl(g.target_cents)}</b> (${pct}%)
      ${g.deadline?`· prazo ${new Date(g.deadline+"T12:00").toLocaleDateString("pt-BR")}`:""}</p>
      <div class="progress"><i style="width:${pct}%"></i></div>
      <div class="controls"><label>Aporte (R$)<input id="aporte-${g.id}" inputmode="decimal" placeholder="0,00"></label>
      <button class="ghost-btn" onclick="aporte(${g.id})">Registrar aporte</button></div></div>`;
  }).join("");
  $("#main").innerHTML=`${goals||'<div class="card"><p class="muted">Nenhuma meta ainda. Crie a primeira abaixo.</p></div>'}
  <div class="card"><h2>Nova meta</h2><div class="controls">
    <label>Nome<input id="goalName" placeholder="Ex.: Reserva de emergência"></label>
    <label>Valor alvo (R$)<input id="goalTarget" inputmode="decimal" placeholder="0,00"></label>
    <label>Já guardado (R$)<input id="goalSaved" inputmode="decimal" placeholder="0,00"></label>
    <label>Prazo (opcional)<input id="goalDeadline" type="date"></label>
    <button class="primary" onclick="newGoal()">Criar meta</button></div></div>`;
}
async function newGoal(){await api("/api/goals",{method:"POST",body:JSON.stringify({
  name:$("#goalName").value,target_cents:parseMoney($("#goalTarget").value),
  saved_cents:parseMoney($("#goalSaved").value),deadline:$("#goalDeadline").value||null})});load()}
async function aporte(id){await api("/api/goals/"+id,{method:"POST",
  body:JSON.stringify({add_cents:parseMoney($("#aporte-"+id).value)})});load()}
async function deleteGoal(id){if(confirm("Excluir esta meta?")){
  await api("/api/goals/"+id,{method:"POST",body:JSON.stringify({_delete:true})});load()}}

/* ---------- Relatórios ---------- */
function vRelatorios(){
  const y=new Date().getFullYear();
  const link=(href,title,desc,ic)=>`<a href="${href}"><b><span class="ic">${icon(ic)}</span>${title}</b><span>${desc}</span></a>`;
  $("#main").innerHTML=`<div class="card"><h2>Baixar relatórios</h2>
    <p class="muted">CSV abre no Excel e no Google Planilhas. O relatório para imprimir pode ser salvo como PDF pelo navegador.</p>
    <div class="report-links">
      ${link(`/api/report/monthly.csv?year=${y}`,`Relatório mensal ${y}`,"Receitas, despesas e resultado por mês (CSV)","calendar")}
      ${link(`/api/report/annual.csv?year=${y}`,`Relatório anual ${y}`,"Resumo do ano mês a mês (CSV)","bar")}
      ${link(`/api/report/categories.csv?year=${y}`,`Resumo por categoria ${y}`,"Totais por categoria (CSV)","list")}
      ${link(`/api/report/print?year=${y}`,"Relatório para imprimir / PDF","Meses, categorias e previsão de 12 meses","file")}
      ${link(`/api/report/transactions.csv`,"Todos os lançamentos","Histórico completo, realizado e previsto (CSV)","download")}
      ${link(`/api/import/template.csv`,"Modelo de planilha","Para preencher e importar depois (CSV)","upload")}
    </div>
    <h3 style="margin-top:26px">Lançamentos por período</h3>
    <div class="controls">
      <label>De<input type="date" id="repFrom"></label>
      <label>Até<input type="date" id="repTo"></label>
      <button class="primary" onclick="downloadPeriod()">Baixar CSV do período</button>
    </div></div>`;
}
function downloadPeriod(){
  const f=$("#repFrom").value,t=$("#repTo").value;
  const qs=new URLSearchParams();if(f)qs.set("from",f);if(t)qs.set("to",t);
  location.href="/api/report/transactions.csv?"+qs.toString();
}

/* ---------- modal de lançamento ---------- */
function openTx(tx){
  const f=$("#txForm");f.reset();
  $("#modalTitle").textContent=tx?"Editar lançamento":"Novo lançamento";
  f.id.value=tx?tx.id:"";
  f.type.value=tx?tx.type:"expense";
  f.amount.value=tx?fmtInput(tx.amount_cents):"";
  f.category.value=tx?tx.category:"";
  f.description.value=tx?tx.description:"";
  f.date.value=tx?tx.date:state.today;
  f.recurrence.value=tx?tx.recurrence:"none";
  f.recurrence_end.value=tx&&tx.recurrence_end?tx.recurrence_end:"";
  $("#txDelete").classList.toggle("hidden",!tx);
  $("#modal").classList.remove("hidden");
}
function editTx(id){openTx(state.transactions.find(t=>t.id===id))}
$("#fab").onclick=()=>openTx();
$("#modalClose").onclick=()=>$("#modal").classList.add("hidden");
$("#modal").addEventListener("click",e=>{if(e.target.id==="modal")$("#modal").classList.add("hidden")});
$("#txForm").onsubmit=async e=>{e.preventDefault();
  const f=new FormData(e.target);
  const data={type:f.get("type"),amount_cents:parseMoney(f.get("amount")),
    category:f.get("category"),description:f.get("description"),date:f.get("date"),
    recurrence:f.get("recurrence"),recurrence_end:f.get("recurrence_end")||null};
  const id=f.get("id");
  await api(id?"/api/transactions/"+id:"/api/transactions",{method:"POST",body:JSON.stringify(data)});
  $("#modal").classList.add("hidden");load()};
$("#txDelete").onclick=async()=>{
  const id=$("#txForm").id.value;
  if(id&&confirm("Excluir este lançamento?")){
    await api("/api/transactions/"+id,{method:"POST",body:JSON.stringify({_delete:true})});
    $("#modal").classList.add("hidden");load()}};

initAuth();
