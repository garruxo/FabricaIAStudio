/* ═══════════════════════════════════════════════════
   GÉNESIS · MASTER STUDIO AI — PWA App
   Canvas de nodos + Ajustes + API
   ═══════════════════════════════════════════════════ */
const $=s=>document.querySelector(s);
const tokenKey="masterStudioToken";
const jobsKey="masterStudioJobs";
let token=localStorage.getItem(tokenKey)||"";
let jobs=JSON.parse(localStorage.getItem(jobsKey)||"[]");
let deferredInstall=null;

/* ─── API ─── */
const headers=()=>({"Authorization":"Bearer "+token,"Content-Type":"application/json"});
async function api(path,opts={}){
  const r=await fetch(path,{...opts,headers:{...headers(),...(opts.headers||{})}});
  let d={};try{d=await r.json()}catch{}
  if(!r.ok)throw new Error(d.detail||"Error de conexión ("+r.status+")");
  return d;
}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}

/* ─── STATE ─── */
let apiData=null; // last /api/estado response
let nodesData=[]; // processed node list for canvas

/* ═══ VIEW SWITCHING ═══ */
function showView(name){
  document.querySelectorAll(".view").forEach(v=>v.classList.remove("active"));
  const target=$("#view-"+name);
  if(target){target.classList.add("active");target.classList.remove("hidden")}
  $("#btn-settings").classList.toggle("hidden",name==="settings");
  $("#btn-canvas").classList.toggle("hidden",name==="canvas");
  if(name==="canvas")resizeCanvas();
}
function showApp(on){
  $("#login").classList.toggle("hidden",on);
  $("#app").classList.toggle("hidden",!on);
  if(on){showView("canvas");resizeCanvas()}
}

/* ═══ CANVAS ENGINE ═══ */
const canvas=$("#node-canvas");
const ctx=canvas.getContext("2d");
let W=0,H=0,dpr=1;
let genesisX=0,genesisY=0;

// Nodes
const NODE_RADIUS=28;
const GENESIS_RADIUS=38;
const ICONS={shorts:"▶",cine:"✦",guion:"✎",imagen:"▧",audio:"♫",render:"⚡",master:"◈"};
const COLORS=["#6ca8ff","#57d6a0","#f1c36d","#ff8181","#c084fc","#fb923c","#67e8f9"];

function buildNodes(estado){
  if(!estado)return;
  const deps=estado.departamentos||[];
  const count=Math.max(deps.length,1);
  const angleStep=(Math.PI*2)/count;
  const orbitR=Math.min(W,H)*0.3;

  nodesData=deps.map((m,i)=>{
    const angle=angleStep*i - Math.PI/2;
    const existing=nodesData.find(n=>n.id===m.id);
    return {
      id:m.id,
      nombre:m.nombre,
      estado:m.estado,
      icon:ICONS[m.id]||"●",
      color:COLORS[i%COLORS.length],
      // keep dragged positions
      x:existing?existing.x:genesisX+Math.cos(angle)*orbitR,
      y:existing?existing.y:genesisY+Math.sin(angle)*orbitR,
      targetX:genesisX+Math.cos(angle)*orbitR,
      targetY:genesisY+Math.sin(angle)*orbitR,
      dragging:existing?existing.dragging:false,
      particles:existing?existing.particles:[],
      raw:m
    };
  });
}

/* ─── Particles (light traveling toward Genesis) ─── */
function spawnParticle(node){
  node.particles.push({t:0,speed:0.003+Math.random()*0.004});
}

function updateParticles(dt){
  for(const n of nodesData){
    // spawn new particles periodically
    if(Math.random()<0.02)spawnParticle(n);
    for(let i=n.particles.length-1;i>=0;i--){
      n.particles[i].t+=n.particles[i].speed*dt;
      if(n.particles[i].t>=1)n.particles.splice(i,1);
    }
  }
}

/* ─── Drawing ─── */
function drawFrame(ts){
  const dt=16; // approx
  updateParticles(dt);
  ctx.clearRect(0,0,W,H);

  // Background grid
  drawGrid();

  // Connections + particles
  for(const n of nodesData){
    drawConnection(n);
    drawParticles(n);
  }

  // Genesis core
  drawGenesis(ts);

  // Nodes
  for(const n of nodesData)drawNode(n);

  requestAnimationFrame(drawFrame);
}

function drawGrid(){
  ctx.strokeStyle="#ffffff06";
  ctx.lineWidth=1;
  const step=60;
  for(let x=step;x<W;x+=step){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,H);ctx.stroke()}
  for(let y=step;y<H;y+=step){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(W,y);ctx.stroke()}
}

function drawConnection(n){
  const mx=(n.x+genesisX)/2;
  const my=Math.min(n.y,genesisY)-40;
  ctx.beginPath();
  ctx.moveTo(n.x,n.y);
  ctx.quadraticCurveTo(mx,my,genesisX,genesisY);
  ctx.strokeStyle=n.color+"30";
  ctx.lineWidth=2;
  ctx.stroke();
}

function drawParticles(n){
  const mx=(n.x+genesisX)/2;
  const my=Math.min(n.y,genesisY)-40;
  for(const p of n.particles){
    const t=p.t;
    // Quadratic bezier interpolation
    const px=(1-t)*(1-t)*n.x + 2*(1-t)*t*mx + t*t*genesisX;
    const py=(1-t)*(1-t)*n.y + 2*(1-t)*t*my + t*t*genesisY;
    const r=3+2*(1-Math.abs(t-0.5)*2);
    ctx.beginPath();
    ctx.arc(px,py,r,0,Math.PI*2);
    const alpha=1-Math.abs(t-0.5)*2;
    ctx.fillStyle=n.color+ hexAlpha(alpha*0.9);
    ctx.fill();
    // glow
    ctx.beginPath();
    ctx.arc(px,py,r+4,0,Math.PI*2);
    ctx.fillStyle=n.color+ hexAlpha(alpha*0.25);
    ctx.fill();
  }
}

function hexAlpha(a){
  const v=Math.round(Math.max(0,Math.min(1,a))*255);
  return v.toString(16).padStart(2,"0");
}

function drawGenesis(ts){
  const pulse=Math.sin(ts/800)*0.15+0.85;
  // Outer glow
  const grad=ctx.createRadialGradient(genesisX,genesisY,GENESIS_RADIUS*0.5,genesisX,genesisY,GENESIS_RADIUS*2);
  grad.addColorStop(0,"rgba(108,168,255,"+0.15*pulse+")");
  grad.addColorStop(1,"rgba(108,168,255,0)");
  ctx.beginPath();
  ctx.arc(genesisX,genesisY,GENESIS_RADIUS*2,0,Math.PI*2);
  ctx.fillStyle=grad;
  ctx.fill();
  // Core circle
  ctx.beginPath();
  ctx.arc(genesisX,genesisY,GENESIS_RADIUS,0,Math.PI*2);
  ctx.fillStyle="#121e30";
  ctx.strokeStyle="#6ca8ff88";
  ctx.lineWidth=2;
  ctx.fill();
  ctx.stroke();
  // Letter
  ctx.fillStyle="#6ca8ff";
  ctx.font="bold 24px system-ui";
  ctx.textAlign="center";
  ctx.textBaseline="middle";
  ctx.fillText("G",genesisX,genesisY);
  // Label
  ctx.fillStyle="#91a2b9";
  ctx.font="bold 9px system-ui";
  ctx.fillText("GÉNESIS",genesisX,genesisY+GENESIS_RADIUS+14);
}

function drawNode(n){
  // Shadow/glow
  ctx.beginPath();
  ctx.arc(n.x,n.y,NODE_RADIUS+6,0,Math.PI*2);
  ctx.fillStyle=n.color+"18";
  ctx.fill();
  // Circle
  ctx.beginPath();
  ctx.arc(n.x,n.y,NODE_RADIUS,0,Math.PI*2);
  ctx.fillStyle="#121e30";
  ctx.strokeStyle=n.color+"88";
  ctx.lineWidth=2;
  ctx.fill();
  ctx.stroke();
  // Icon
  ctx.fillStyle=n.color;
  ctx.font="17px system-ui";
  ctx.textAlign="center";
  ctx.textBaseline="middle";
  ctx.fillText(n.icon,n.x,n.y);
  // Label
  ctx.fillStyle="#eef4fc";
  ctx.font="bold 10px system-ui";
  ctx.fillText(n.nombre||n.id,n.x,n.y+NODE_RADIUS+12);
  // Status dot
  const statusColor=n.estado==="DISPONIBLE"?"#57d6a0":"#f1c36d";
  ctx.beginPath();
  ctx.arc(n.x+NODE_RADIUS*0.65,n.y-NODE_RADIUS*0.65,5,0,Math.PI*2);
  ctx.fillStyle=statusColor;
  ctx.fill();
}

/* ─── Canvas resize ─── */
function resizeCanvas(){
  dpr=window.devicePixelRatio||1;
  const rect=canvas.parentElement.getBoundingClientRect();
  W=rect.width;H=rect.height;
  canvas.width=W*dpr;canvas.height=H*dpr;
  canvas.style.width=W+"px";canvas.style.height=H+"px";
  ctx.setTransform(dpr,0,0,dpr,0,0);
  genesisX=W/2;genesisY=H/2;
  if(nodesData.length)buildNodes(apiData);
}
window.addEventListener("resize",resizeCanvas);

/* ═══ TOUCH / MOUSE INTERACTION ═══ */
let dragNode=null;
let dragOffX=0,dragOffY=0;
let lastTapTime=0,lastTapNode=null;

function getPointerPos(e){
  const rect=canvas.getBoundingClientRect();
  const ev=e.touches?e.touches[0]:e;
  return {x:ev.clientX-rect.left, y:ev.clientY-rect.top};
}

function hitTest(px,py){
  for(let i=nodesData.length-1;i>=0;i--){
    const n=nodesData[i];
    const dx=px-n.x,dy=py-n.y;
    if(dx*dx+dy*dy<=NODE_RADIUS*NODE_RADIUS*1.5)return n;
  }
  return null;
}

function onPointerDown(e){
  const p=getPointerPos(e);
  const hit=hitTest(p.x,p.y);
  if(!hit)return;
  // Double-tap detection
  const now=Date.now();
  if(lastTapNode===hit && now-lastTapTime<350){
    showTelemetry(hit);
    lastTapNode=null;lastTapTime=0;
    return;
  }
  lastTapNode=hit;lastTapTime=now;
  // Start drag
  dragNode=hit;
  dragNode.dragging=true;
  dragOffX=p.x-hit.x;
  dragOffY=p.y-hit.y;
  canvas.classList.add("grabbing");
  e.preventDefault();
}

function onPointerMove(e){
  if(!dragNode)return;
  const p=getPointerPos(e);
  dragNode.x=p.x-dragOffX;
  dragNode.y=p.y-dragOffY;
  e.preventDefault();
}

function onPointerUp(){
  if(dragNode){dragNode.dragging=false;dragNode=null}
  canvas.classList.remove("grabbing");
}

canvas.addEventListener("mousedown",onPointerDown);
canvas.addEventListener("mousemove",onPointerMove);
canvas.addEventListener("mouseup",onPointerUp);
canvas.addEventListener("mouseleave",onPointerUp);
canvas.addEventListener("touchstart",onPointerDown,{passive:false});
canvas.addEventListener("touchmove",onPointerMove,{passive:false});
canvas.addEventListener("touchend",onPointerUp);

/* ═══ TELEMETRY POPUP ═══ */
function showTelemetry(node){
  const popup=$("#telemetry");
  const m=node.raw||{};
  $("#tele-icon").textContent=node.icon;
  $("#tele-icon").style.color=node.color;
  $("#tele-name").textContent=node.nombre||node.id;

  let html='';
  html+=teleRow("Estado",m.estado||"—",m.estado==="DISPONIBLE"?"ok":"warn");
  html+=teleRow("ID",node.id,"");
  html+=teleRow("Color",node.color,"");

  // Show tasks from jobs matching this node
  const nodeTasks=jobs.filter(j=>j.state&&j.state!=="FAILURE").slice(0,5);
  if(nodeTasks.length){
    html+='<div class="tele-tasks"><h4>TAREAS RECIENTES</h4>';
    for(const t of nodeTasks){
      html+='<div class="tele-task"><span>'+escapeHtml(t.topic||"—")+'</span><span class="state">'+escapeHtml(t.state||"")+'</span></div>';
    }
    html+='</div>';
  }

  $("#tele-body").innerHTML=html;
  popup.classList.remove("hidden");
  // Animate in
  requestAnimationFrame(()=>popup.classList.add("show"));
}

function teleRow(label,value,cls){
  return '<div class="tele-row"><span class="label">'+escapeHtml(label)+'</span><span class="value'+(cls?" "+cls:"")+'">'+escapeHtml(value)+'</span></div>';
}

$("#tele-close").addEventListener("click",()=>{
  const popup=$("#telemetry");
  popup.classList.remove("show");
  setTimeout(()=>popup.classList.add("hidden"),300);
});

/* ═══ SETTINGS: JOBS ═══ */
function renderJobs(){
  const root=$("#jobs");
  if(!jobs.length){root.innerHTML='<p class="empty">Sin trabajos en esta sesión.</p>';return}
  root.innerHTML=jobs.map((j,i)=>
    '<div class="job"><div><strong>'+escapeHtml(j.topic)+'</strong><small>'+escapeHtml(j.task_id||"")+'</small></div>'+
    '<div class="job-actions"><span class="job-state">'+escapeHtml(j.state||"EN_COLA")+'</span>'+
    (j.state==="SUCCESS"||j.state==="COMPLETED"?'<button class="button secondary" data-download="'+i+'">Descargar MP4</button>':"")+
    '</div></div>'
  ).join("");
  root.querySelectorAll("[data-download]").forEach(b=>
    b.addEventListener("click",()=>downloadJob(jobs[Number(b.dataset.download)]))
  );
}

/* ═══ API: REFRESH ═══ */
async function refresh(){
  try{
    const d=await api("/api/estado");
    apiData=d;
    $("#connection").textContent="CONECTADO";
    $("#connection").className="pill online";
    // Settings view stats
    $("#master-status").textContent=d.centralita;
    $("#redis-status").textContent=d.redis;
    $("#node-count").textContent=d.nodos_conectados;
    // Settings modules
    $("#modules").innerHTML=(d.departamentos||[]).map(m=>
      '<article class="module"><div class="module-top"><span class="module-icon">'+(ICONS[m.id]||"●")+'</span>'+
      '<span class="status '+(m.estado==="PREPARADO"?"ready":"")+'">'+m.estado+'</span></div>'+
      '<h3>'+escapeHtml(m.nombre)+'</h3><p>'+(m.estado==="DISPONIBLE"?"Conectado a la centralita.":"Módulo previsto; se activará cuando se integre.")+'</p></article>'
    ).join("");
    // Update canvas nodes
    buildNodes(d);
    await pollJobs();
  }catch(e){
    $("#connection").textContent="SIN CONEXIÓN";
    $("#connection").className="pill muted";
    throw e;
  }
}

async function pollJobs(){
  for(const j of jobs){
    if(!j.task_id||["SUCCESS","FAILURE","COMPLETED"].includes(j.state))continue;
    try{
      const d=await api("/trabajos/"+encodeURIComponent(j.task_id));
      j.state=d.estado;
      if(d.resultado?.estado==="COMPLETADO")j.state="COMPLETED";
      if(d.error)j.state="FAILURE";
    }catch{j.state=j.state||"PENDIENTE"}
  }
  localStorage.setItem(jobsKey,JSON.stringify(jobs));
  renderJobs();
}

async function downloadJob(j){
  try{
    const r=await fetch("/descargas/"+encodeURIComponent(j.job_id),{headers:{"Authorization":"Bearer "+token}});
    if(!r.ok)throw new Error("El MP4 aún no está disponible.");
    const blob=await r.blob();
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");a.href=url;a.download="short-"+j.job_id+".mp4";a.click();
    URL.revokeObjectURL(url);
  }catch(e){alert(e.message)}
}

/* ═══ EVENT LISTENERS ═══ */
// Login
$("#token-form").addEventListener("submit",async e=>{
  e.preventDefault();
  token=$("#token").value.trim();
  try{
    await refresh();
    localStorage.setItem(tokenKey,token);
    showApp(true);
    $("#login-error").textContent="";
  }catch(err){
    $("#login-error").textContent=err.message;
    token="";
  }
});

// Create short
$("#short-form").addEventListener("submit",async e=>{
  e.preventDefault();
  const btn=e.submitter;btn.disabled=true;btn.textContent="Enviando…";
  try{
    const topic=$("#topic").value.trim();
    const d=await api("/crear-short",{method:"POST",body:JSON.stringify({tema:topic})});
    jobs.unshift({topic,job_id:d.job_id,task_id:d.task_id,state:d.estado});
    jobs=jobs.slice(0,12);
    localStorage.setItem(jobsKey,JSON.stringify(jobs));
    $("#topic").value="";
    renderJobs();await refresh();
  }catch(err){alert(err.message)}
  finally{btn.disabled=false;btn.textContent="Enviar a producción"}
});

// Navigation
$("#btn-settings").addEventListener("click",()=>showView("settings"));
$("#btn-canvas").addEventListener("click",()=>showView("canvas"));
$("#refresh").addEventListener("click",()=>refresh().catch(e=>alert(e.message)));
$("#logout").addEventListener("click",()=>{
  localStorage.removeItem(tokenKey);token="";showApp(false);$("#token").value="";
});

/* ═══ INIT ═══ */
renderJobs();

// Auto-login
if(token){
  $("#token").value=token;
  refresh().then(()=>showApp(true)).catch(()=>{
    localStorage.removeItem(tokenKey);token="";showApp(false);
  });
}

// Polling
setInterval(()=>{
  if(token&&!$("#app").classList.contains("hidden"))refresh().catch(()=>{});
},7000);

// Start canvas animation loop
requestAnimationFrame(drawFrame);

// PWA install
window.addEventListener("beforeinstallprompt",e=>{
  e.preventDefault();deferredInstall=e;$("#install").classList.remove("hidden");
});
$("#install").addEventListener("click",async()=>{
  if(!deferredInstall)return;
  deferredInstall.prompt();await deferredInstall.userChoice;
  deferredInstall=null;$("#install").classList.add("hidden");
});
if("serviceWorker"in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("/static/sw.js").catch(()=>{}));
