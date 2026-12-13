"use strict";
const $ = id => document.getElementById(id);
const canvas = $("graph"), ctx = canvas.getContext("2d");
const CENTRAL = "genesis-central", FACTORY = "genesis-factory";
const palette = {audio:"#57efb6",video:"#8aa9ff",image:"#ed9bea",script:"#ffdb8f",order:"#c8a9ff"};
const departments = {audio:"Audio y vídeo",script:"Guion",marketing:"Marketing",development:"Desarrollo",rnd:"I + D",social:"Redes sociales",quality:"Calidad",archive:"Archivo",organization:"Organización"};
let token = "", socket, retry, topology = {}, transfers = {active:[],history:[],production:[]};
let entities = new Map(), marks = [], zoom = 1, dx = 0, dy = 0, drag, selected, approvals, request;

async function api(path, method = "GET", data) {
  const response = await fetch("/api/core/" + path, {method, headers:{Authorization:"Bearer " + token,
    ...(data ? {"Content-Type":"application/json"} : {})}, body:data ? JSON.stringify(data) : undefined});
  if (!response.ok) throw Error((await response.json()).detail || "Error " + response.status);
  return response;
}
function make(tag, label, cls) {
  const element = document.createElement(tag);
  if (label !== undefined) element.textContent = label;
  if (cls) element.className = cls;
  return element;
}
function button(label, action) {
  const element = make("button", label, "entry");
  element.type = "button";
  element.addEventListener("click", () => Promise.resolve().then(action).catch(report));
  return element;
}
function report(error) { $("notice").textContent = error.message || String(error); }
function units(n) { return Number.isFinite(n) ? new Intl.NumberFormat("es", {maximumFractionDigits:1}).format(n / 1024) + " KiB" : "No disponible"; }
function name(id) { return entities.get(id)?.name || id; }

function openLive() {
  if (!token || document.hidden || socket) return;
  const connection = new WebSocket(new URL("/api/core/live", location.href).href.replace(/^https:/,"wss:"));
  socket = connection;
  connection.onopen = () => connection.send(JSON.stringify({authorization:"Bearer " + token}));
  connection.onmessage = event => {
    if (socket !== connection) return;
    const frame = JSON.parse(event.data);
    $("signal").textContent = "SYNAPSE · En directo";
    if (frame.type === "topology") { topology = frame; updateDevices(); updateSentinel(); }
    else if (frame.type === "snapshot") Object.assign(transfers, frame);
    else return;
    draw();
    updateHistory();
    evolutionProgress();
    if (selected) details(selected);
  };
  connection.onclose = event => {
    if (socket !== connection) return;
    socket = null;
    transfers.active = [];
    draw();
    $("signal").textContent = event.code === 1008 ? "Autorización requerida" : "SYNAPSE · Reconectando";
    if (event.code !== 1008) retry = setTimeout(openLive, 2500);
  };
}
function stopLive() {
  clearTimeout(retry);
  const old = socket;
  socket = null;
  old?.close();
  transfers.active = [];
  draw();
}
document.addEventListener("visibilitychange", () => document.hidden ? stopLive() : openLive());

function route(a, b, offset = 0) {
  const bend = 55 + offset, mid = (a.y + b.y) / 2;
  const points = [a, {x:a.x + bend,y:mid}, {x:b.x - bend,y:mid}, b];
  function at(t) {
    const v = 1 - t, weights = [v*v*v, 3*v*v*t, 3*v*t*t, t*t*t];
    return {x:points.reduce((s,p,i)=>s+p.x*weights[i],0), y:points.reduce((s,p,i)=>s+p.y*weights[i],0)};
  }
  const sample = [at(0)], lengths = [0];
  for (let i=1;i<=36;i++) {
    sample.push(at(i/36));
    lengths.push(lengths[i-1]+Math.hypot(sample[i].x-sample[i-1].x,sample[i].y-sample[i-1].y));
  }
  return {points, fraction(f) {
    const length = lengths[36]*f;
    const index = Math.max(1,lengths.findIndex(v=>v>=length));
    return at((index-1+(length-lengths[index-1])/Math.max(.001,lengths[index]-lengths[index-1]))/36);
  }};
}

function draw() {
  if (!canvas.clientWidth) return;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w*ratio) || canvas.height !== Math.round(h*ratio)) {
    canvas.width = Math.round(w*ratio); canvas.height = Math.round(h*ratio);
  }
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  ctx.translate(w/2+dx,h/2+dy);
  ctx.scale(zoom,zoom);
  entities = new Map([[CENTRAL,{name:"GENESIS CENTRAL",x:0,y:-15,r:25,color:"#5be6ea"}],
    [FACTORY,{name:"FÁBRICA IA",x:0,y:h*.34,r:19,color:"#c4abff"}]]);
  const nodes = topology.nodes || [];
  nodes.forEach((node,i) => {
    const ring = Math.floor(i/12), index = i%12;
    const angle = -Math.PI/2 + 2*Math.PI*index / Math.min(12,nodes.length-ring*12);
    entities.set(node.id,{name:node.name,x:Math.cos(angle)*(w*.38+ring*78),
      y:Math.sin(angle)*(h*.32+ring*65)-20,r:9,color:node.status==="offline" ? "#778ba5" : "#71f9cc"});
  });
  const all = [...transfers.history,...transfers.active];
  if (!entities.has("github-releases") && all.some(t=>t.origin==="github-releases")) {
    entities.set("github-releases",{name:"GitHub Releases",x:-w*.29,y:-h*.25,r:8,color:"#91aaff"});
  }
  if (all.some(t=>t.destination==="production-client")) entities.set("production-client",{name:"CLIENTE WEB",x:w*.31,y:h*.36,r:8,color:"#91aaff"});
  ctx.strokeStyle="#17304f"; ctx.lineWidth=1;
  for(let i=0;i<8;i++){const y=35+i*24;ctx.beginPath();ctx.moveTo(-w*.5,y);ctx.lineTo(w*.5,y);ctx.stroke();}
  const wires = new Set();
  for (const t of all) {
    const a=entities.get(t.origin), b=entities.get(t.destination), key=t.origin+":"+t.destination;
    if (!a || !b || wires.has(key)) continue;
    wires.add(key);
    const [,p,q]=route(a,b).points;
    ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.bezierCurveTo(p.x,p.y,q.x,q.y,b.x,b.y);
    ctx.strokeStyle="#38789f";ctx.lineWidth=1.5;ctx.stroke();
  }
  for(const [id,p] of entities){
    ctx.shadowColor=p.color;ctx.shadowBlur=id===CENTRAL?24:12;ctx.strokeStyle=p.color;ctx.fillStyle=p.color;ctx.lineWidth=1.7;
    ctx.beginPath();ctx.arc(p.x,p.y,p.r+5,0,Math.PI*2);ctx.stroke();
    if(id===CENTRAL){ctx.beginPath();ctx.ellipse(p.x,p.y,44,12,-.28,0,Math.PI*2);ctx.stroke();}
    if(id===FACTORY)ctx.strokeRect(p.x-14,p.y-14,28,28);
    ctx.beginPath();ctx.arc(p.x,p.y,p.r*.30,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;
    ctx.font="11px system-ui";ctx.textAlign="center";ctx.fillStyle="#e1efff";ctx.fillText(p.name,p.x,p.y+p.r+19,150);
  }
  marks=[];
  for(const t of transfers.active){
    const a=entities.get(t.origin), b=entities.get(t.destination);
    if(!a||!b||!t.total||t.bytes<=0)continue;
    const p=route(a,b).fraction(Math.min(1,t.bytes/t.total));marks.push({...p,transfer:t});
    ctx.fillStyle=palette[t.kind]||"#71e4ff";ctx.shadowColor=ctx.fillStyle;ctx.shadowBlur=15;
    ctx.beginPath();ctx.arc(p.x,p.y,5,0,2*Math.PI);ctx.fill();ctx.shadowBlur=0;
  }
  $("traffic").textContent=transfers.active.length ? transfers.active.length+" transferencias activas" : "Sin transferencias activas";
}

function details(id) {
  selected = id;
  const node = (topology.nodes || []).find(n=>n.id===id);
  const metrics = id===CENTRAL ? topology.central_telemetry : node?.telemetry;
  const root=$("detail");
  const existing = root.querySelector("form");
  if (existing?.contains(document.activeElement)) return;
  root.replaceChildren(make("h3",name(id)));
  const fields={cpu_percent:"CPU %",app_cpu_percent:"CPU de la app %",gpu_percent:"GPU %",ram_available_mb:"RAM libre MiB",cpu_temperature_c:"Temperatura CPU °C",
    battery_temperature_c:"Temperatura batería °C",disk_free_gb:"Disco libre GiB",battery_percent:"Batería %",network_rx_bytes:"Red recibida B",network_tx_bytes:"Red enviada B"};
  for(const [key,label] of Object.entries(fields))root.append(make("small",label+" · "+(metrics?.[key]??"No disponible")),make("br"));
  if(!node)return;
  const stats=topology.performance?.[id];
  root.append(make("p","Tareas activas "+node.active_tasks+" · completadas "+(stats?.completed??0)));
  const form=make("form");
  for(const [key,label] of Object.entries(departments)){
    const row=make("label"), box=make("input");box.type="checkbox";box.name="department";box.value=key;
    box.checked=(node.departments||[]).includes(key);row.append(box,label);form.append(row);
  }
  form.append(make("button","Guardar departamentos"));
  form.onsubmit=async event=>{
    event.preventDefault();
    try{await api("nodes/"+encodeURIComponent(id)+"/departments","PUT",{departments:new FormData(form).getAll("department")}); report("Departamentos guardados.");}
    catch(error){report(error);}
  };
  root.append(form);
  if(id.startsWith("android-"))root.append(button("Revocar dispositivo", async()=>{
    if(confirm("¿Revocar la autorización de "+node.name+"?"))await api("devices/"+encodeURIComponent(id),"DELETE");
  }));
}
function transferDetail(t){
  selected=null;
  $("detail").replaceChildren(make("h3",t.name),make("p",name(t.origin)+" → "+name(t.destination)),
    make("p",units(t.bytes)+" / "+units(t.total)+" · "+units(t.rate)+"/s"),make("p",t.state+" · "+t.transport));
}
function updateDevices(){
  const nodes=topology.nodes||[], root=$("devices"), target=$("target"), value=target.value;
  root.replaceChildren(...[CENTRAL,FACTORY].map(id=>button(id===CENTRAL?"GENESIS CENTRAL":"FÁBRICA IA",()=>details(id))));
  target.replaceChildren(new Option("Asignación automática",""));
  for(const node of nodes){
    root.append(button(node.name+" · "+(sentinelNames[node.sentinel_status] || node.status),()=>details(node.id)));
    if(node.id.startsWith("android-"))target.add(new Option(node.name,node.id));
  }
  target.value=[...target.options].some(option=>option.value===value)?value:"";
}
function updateHistory(){
  const rows=[...transfers.active,...transfers.history].slice(0,32).map(t=>{
    const row=button(t.name+" · "+t.state,()=>transferDetail(t));
    if(t.state==="error")row.classList.add("error");
    return row;
  });
  $("transfers").replaceChildren(...(rows.length?rows:[make("p","Aún no hay transferencias.")]));
  const stages=(transfers.production||[]).slice(0,12).map(t=>make("p",t.stage+" · "+t.state,"entry"));
  const tasks=(topology.tasks||[]).slice(0,20).map(task=>{
    const label=task.kind+" · "+task.status+(task.node_name?" · "+task.node_name:"");
    if(task.status!=="completed"||!task.kind.startsWith("node_"))return make("p",label,"entry");
    return button(label+" · Descargar",async()=>{
      const response=await api("tasks/"+encodeURIComponent(task.id)+"/artifact");
      const url=URL.createObjectURL(await response.blob()), link=make("a");
      link.href=url;link.download=/filename="([^"]+)"/.exec(response.headers.get("content-disposition")||"")?.[1]||task.id;
      link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
    });
  });
  const workflows=(topology.workflows||[]).slice(0,10).map(flow=>make("p",flow.stage+" · "+flow.status,"entry"));
  $("production").replaceChildren(...workflows,...stages,...tasks);
}
let requestsLoading = false;
let pairingQr;
async function loadRequests(){
  if (!token || requestsLoading) return;
  requestsLoading = true;
  const session = token;
  try {
  const snapshot = await (await api("requests")).json();
  if (session !== token) return;
  approvals = snapshot;
  const root=$("requests");root.replaceChildren();
  for(const [kind,items] of [["master",approvals.masters],["node",approvals.nodes]]){
    for(const device of items)root.append(button("Revisar "+device.name+
      (device.remaining_ms == null ? "" : " · "+pairingTime(device.remaining_ms)),()=>{
      request={kind,id:device.id,challenge:device.challenge};$("approval-form").reset();
      $("approval-status").textContent="";
      $("approval-title").textContent="Autorizar "+device.name;
      $("reject-pairing").hidden=!device.challenge;
      $("grant-label").hidden=kind!=="master";
      $("approval-form").elements.grant.required=kind==="master";$("approval").showModal();
    }));
  }
  if(!root.childElementCount)root.append(make("p","Sin solicitudes pendientes."));
  for(const device of approvals.devices.filter(d=>!d.revoked_at)){
    root.append(button("Revocar "+device.name,async()=>{
      if(confirm("¿Revocar la autorización de "+device.name+"?")){
        await api("devices/"+encodeURIComponent(device.id),"DELETE");await loadRequests();
      }
    }));
  }
  if ($("approval").open && request?.challenge &&
      ![...approvals.masters,...approvals.nodes].some(row=>row.challenge===request.challenge)) {
    $("approval-status").textContent="La solicitud ya no está pendiente.";
  }
  } finally { requestsLoading = false; }

}
$("approval-form").onsubmit=async event=>{
  event.preventDefault();const form=event.target;
  const submit=event.submitter;submit.disabled=true;
  try{
    await api("requests/"+request.kind+"/"+encodeURIComponent(request.id),"POST",
      {code:form.elements.code.value,grant_master:form.elements.grant.checked,challenge:request.challenge});
    $("approval").close();await loadRequests();
  }catch(e){$("approval-status").textContent=e.message;}finally{submit.disabled=false;}
};
function pairingTime(ms) {
  const secs=Math.max(0,Math.ceil(ms/1000));
  return Math.floor(secs/60)+":"+String(secs%60).padStart(2,"0");
}
$("reject-pairing").onclick=async()=>{
  if (!request?.challenge || !confirm("¿Rechazar esta solicitud?")) return;
  try {
    await api("requests/"+request.kind+"/"+encodeURIComponent(request.id)+"/reject","POST",{challenge:request.challenge});
    $("approval").close(); await loadRequests();
  } catch (error) {$("approval-status").textContent=error.message;}
};
$("pairing-qr").onclick=async()=>{
  try {
    const response=await api("pairing/qr");
    if (pairingQr) URL.revokeObjectURL(pairingQr);
    pairingQr=URL.createObjectURL(await response.blob());
    $("pairing-image").src=pairingQr;
    $("pairing-image").hidden=false;
    $("pairing-address").textContent=response.headers.get("X-Pairing-Address");
  } catch (error) {report(error);}
};
setInterval(()=>{if(token&&!document.hidden)loadRequests().catch(report);},2000);
$("cancel").onclick=()=>$("approval").close();
$("refresh").onclick=()=>loadRequests().catch(report);
$("order").onsubmit=async event=>{
  event.preventDefault();
  try{const data=Object.fromEntries(new FormData(event.target));delete data.submit;await api("orders","POST",data);event.target.elements.instruction.value="";report("Orden en cola.");}
  catch(error){report(error);}
};
$("login").onsubmit=async event=>{
  event.preventDefault();token=$("token").value.trim();
  try{
    await loadRequests();$("token").value="";$("login").hidden=true;$("logout").hidden=false;
    $("console").hidden=false;report("");draw();openLive();evolutionDashboard();
  }catch(error){token="";report(error);}
};
$("logout").onclick=()=>{
  stopLive();token="";
  if (pairingQr) URL.revokeObjectURL(pairingQr);
  pairingQr=undefined;$("pairing-image").hidden=true;$("pairing-address").textContent="";topology={};transfers={active:[],history:[],production:[]};selected=null;$("detail").replaceChildren();
  $("console").hidden=true;$("logout").hidden=true;$("login").hidden=false;$("signal").textContent="Sesión cerrada";
};
$("reset").onclick=()=>{zoom=1;dx=dy=0;draw();};
window.addEventListener("resize",draw);
canvas.addEventListener("wheel",event=>{event.preventDefault();zoom=Math.max(.55,Math.min(3.5,zoom*Math.exp(-event.deltaY/500)));draw();},{passive:false});
canvas.onpointerdown=event=>{
  drag={x:event.clientX,y:event.clientY,dx,dy,moved:false};canvas.setPointerCapture(event.pointerId);
};
canvas.onpointermove=event=>{
  if(!drag)return;
  const x=event.clientX-drag.x,y=event.clientY-drag.y;drag.moved||=Math.hypot(x,y)>4;
  if(drag.moved){dx=drag.dx+x;dy=drag.dy+y;draw();}
};
canvas.onpointerup=event=>{
  if(drag&&!drag.moved){
    const rect=canvas.getBoundingClientRect();
    const x=(event.clientX-rect.left-rect.width/2-dx)/zoom,y=(event.clientY-rect.top-rect.height/2-dy)/zoom;
    const hit=marks.find(m=>Math.hypot(m.x-x,m.y-y)<13);
    if(hit)transferDetail(hit.transfer);
    else for(const [id,p] of entities)if(Math.hypot(p.x-x,p.y-y)<p.r+12){details(id);break;}
  }
  drag=null;
};
canvas.onpointercancel=()=>{drag=null;};


const evStates={approved:"Autorizada",downloading:"En descarga",prepared:"Verificada",applying:"En instalación",
    installed:"Instalada",failed:"Error",rolled_back:"Versión anterior restaurada",cancelled:"Cancelada"};
const evModes={manual:"Manual",supervised:"Supervisada",automatic:"Automática"};
const evBars = new Map();
let evLoading = false;

async function evolutionApi(path, method="GET", body) {
  const response = await fetch("/api/evolution/"+path,{method,headers:{Authorization:"Bearer "+token,
    ...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined});
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || "Error "+response.status);
  return data;
}

function evolutionProgress() {
  for (const [id, bar] of evBars) {
    const row=transfers.active.find(transfer=>transfer.task_id===id);
    if (!row?.total) continue;
    bar.max=row.total;bar.value=row.bytes;
    bar.title=row.bytes+" / "+row.total+" B";
  }
}

async function evolutionDashboard() {
  if (!token || document.hidden || evLoading || $("ev-devices").contains(document.activeElement)) return;
  evLoading=true;
  try {
    const data=await evolutionApi("dashboard");
    if (!token) return;
    evBars.clear();
    const root=$("ev-devices");
    root.replaceChildren();
    for(const device of data.devices) {
      const row=make("article",undefined,"ev-device");
      const summary=make("div");
      const id=device.id, component=device.component;
      const key="devices/"+encodeURIComponent(component)+"/"+encodeURIComponent(id);
      summary.append(make("strong",component+" · "+name(id)),
        make("small",device.os+" / "+device.arch+" · Instalada "+device.build+
          " · Disponible "+(device.available?.tag??"—")));
      const job=data.jobs.find(item=>item.device===id&&item.component===component);
      if(job) {
        summary.append(make("small",evStates[job.state]||job.state));
        const active=job.state==="downloading";
        if(active) {
          const progress=make("progress");
          progress.setAttribute("aria-label","Bytes de la actualización");
          const measured=data.transfers.find(transfer=>transfer.task_id===job.id);
          if(measured?.total){progress.max=measured.total;progress.value=measured.bytes;}
          evBars.set(job.id,progress); summary.append(progress);
        }
      }
      const select=make("select");
      select.setAttribute("aria-label","Modo de actualización de "+component);
      for(const [value,label] of Object.entries(evModes))select.add(new Option(label,value));
      select.value=device.mode;
      select.onchange=async()=>{
        try{await evolutionApi(key+"/policy","PUT",{mode:select.value});}
        catch(error){$("ev-message").textContent=error.message;}finally{select.blur();evolutionDashboard();}
      };
      row.append(summary,select);
      if (device.available) row.append(button("Autorizar "+device.available.tag, async()=>{
        try{await evolutionApi(key+"/approve","POST");$("ev-message").textContent="Actualización autorizada.";}
        catch(error){$("ev-message").textContent=error.message;}finally{document.activeElement?.blur();evolutionDashboard();}
      }));
      if (job && ["approved","downloading","prepared"].includes(job.state)) {
        row.append(button("Cancelar",async()=>{
          await evolutionApi("jobs/"+encodeURIComponent(job.id)+"/cancel","POST");
          document.activeElement?.blur();evolutionDashboard();
        }));
      }
      root.append(row);
    }
    if(!root.childElementCount)root.append(make("p","El inventario aparecerá cuando los componentes busquen actualizaciones."));
    const jobs=new Map(data.jobs.map(job=>[job.id,job]));
    $("ev-history").replaceChildren(...data.history.slice(0,30).map(entry=>{
      const job=jobs.get(entry.job);
      return make("small",(job?job.component+" · "+job.tag+" · ":"")+
        (evStates[entry.state]||entry.state)+" · "+new Date(entry.stamp*1000).toLocaleString(),"entry");
    }));
  }catch(error){$("ev-message").textContent=error.message;}
  finally{evLoading=false;}
}

$("ev-status").onclick=()=>{document.activeElement?.blur();evolutionDashboard();};
$("ev-refresh").onclick=async()=>{
  $("ev-refresh").disabled=true;
  try{const release=await evolutionApi("releases/refresh","POST");$("ev-message").textContent="Publicación verificada · "+release.tag;await evolutionDashboard();}
  catch(error){$("ev-message").textContent=error.message;}finally{$("ev-refresh").disabled=false;}
};
setInterval(evolutionDashboard,10000);

const sentinelNames = {quarantined:"En cuarentena", revoked:"Revocado", expired:"Caducado",
  denied:"Acceso denegado"};
function updateSentinel() {
  const events = topology.sentinel_incidents;
  $("sentinel-panel").hidden = !Array.isArray(events);
  if (!Array.isArray(events)) return;
  const rows = events.map(event => make("p", (sentinelNames[event.event] || event.event)
    + " · " + (topology.nodes.find(node => node.id === event.node)?.name || event.node)
    + " · " + new Date(event.at * 1000).toLocaleString(), "entry error"));
  $("sentinel-incidents").replaceChildren(...(rows.length ? rows : [make("p", "Sin incidentes registrados.")]));
}
