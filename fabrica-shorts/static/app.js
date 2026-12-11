const $=s=>document.querySelector(s);
const tokenKey="masterStudioToken";
const jobsKey="masterStudioJobs";
let token=localStorage.getItem(tokenKey)||"";
let jobs=JSON.parse(localStorage.getItem(jobsKey)||"[]");
let deferredInstall=null;
let aiNodes=[];


const headers=()=>({"Authorization":"Bearer "+token,"Content-Type":"application/json"});
async function api(path,options={}){const r=await fetch(path,{...options,headers:{...headers(),...(options.headers||{})}});let data={};try{data=await r.json()}catch{}if(!r.ok)throw new Error(data.detail||"Error de conexión ("+r.status+")");return data}
function showDashboard(on){$("#login").classList.toggle("hidden",on);$("#dashboard").classList.toggle("hidden",!on)}
function renderJobs(){const root=$("#jobs");if(!jobs.length){root.innerHTML='<p class="empty">Todavía no hay trabajos en esta sesión.</p>';return}root.innerHTML=jobs.map((j,i)=>{const people=(j.contributions||[]).map(x=>escapeHtml(x.node_name)+" ("+escapeHtml(x.kind)+")").join(", ");return '<div class="job"><div><strong>'+escapeHtml(j.topic)+'</strong><small>'+escapeHtml(j.distributed?(j.stage||"EN COLA"):(j.task_id||""))+'</small>'+(people?'<small>Nodos que aportan: '+people+'</small>':'')+'</div><div class="job-actions"><span class="job-state">'+escapeHtml(j.state||"EN_COLA")+'</span>'+(j.state==="SUCCESS"||j.state==="COMPLETED"?'<button class="button secondary" data-download="'+i+'">Descargar MP4</button>':"")+'</div></div>'}).join("");root.querySelectorAll("[data-download]").forEach(b=>b.addEventListener("click",()=>downloadJob(jobs[Number(b.dataset.download)])))}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function loadIntelligence(){const root=$("#factory-intelligence");if(!root)return;try{const [overview,render,script]=await Promise.all([api("/api/intelligence/overview"),api("/api/intelligence/recommend?kind=render"),api("/api/intelligence/recommend?kind=script")]);const nodes=overview.nodes||[];const bestRender=render.recommended,bestScript=script.recommended;root.innerHTML='<article class="module"><div class="module-top"><span class="module-icon">✦</span><span class="status">ACTIVA</span></div><h3>Factory Intelligence</h3><p>Motor de coordinación adaptativa · '+nodes.length+' dispositivos conocidos · '+Object.values(overview.task_counts||{}).reduce((a,b)=>a+b,0)+' tareas registradas</p></article><article class="module"><div class="module-top"><span class="module-icon">▣</span><span class="status '+(bestRender?"":"ready")+'">'+(bestRender?"RECOMENDADO":"SIN CANDIDATOS")+'</span></div><h3>Montaje y render</h3><p>'+(bestRender?escapeHtml(bestRender.name)+" · puntuación "+bestRender.score:"Conecta un equipo con FFmpeg y capacidad de vídeo")+'</p></article><article class="module"><div class="module-top"><span class="module-icon">✎</span><span class="status '+(bestScript?"":"ready")+'">'+(bestScript?"RECOMENDADO":"SIN CANDIDATOS")+'</span></div><h3>Guion e IA</h3><p>'+(bestScript?escapeHtml(bestScript.name)+" · puntuación "+bestScript.score:"Conecta un equipo con Ollama y memoria suficiente")+'</p></article>';}catch(e){root.innerHTML='<article class="module"><h3>IA de fábrica no disponible</h3><p>'+escapeHtml(e.message)+'</p></article>'}}
async function refresh(){try{const d=await api("/api/estado");$("#connection").textContent="SERVIDOR CONECTADO";$("#connection").className="pill online";$("#master-status").textContent=d.centralita;$("#redis-status").textContent=d.redis;$("#node-count").textContent=d.nodos_conectados;await loadIntelligence();$("#modules").innerHTML=d.departamentos.map(m=>'<article class="module"><div class="module-top"><span class="module-icon">'+(m.id==="shorts"?"▶":m.id==="cine"?"✦":m.id==="guion"?"✎":m.id==="imagen"?"▧":"♫")+'</span><span class="status '+(m.estado==="PREPARADO"?"ready":"")+'">'+m.estado+'</span></div><h3>'+escapeHtml(m.nombre)+'</h3><p>'+(m.estado==="DISPONIBLE"?"Conectado a la centralita.":"Módulo previsto; se activará cuando se integre.")+'</p></article>').join("");await pollJobs();await Promise.all([loadTeam().catch(()=>{}),loadDepartmentTasks().catch(()=>{}),loadDevices().catch(()=>{}),loadAIManagement().catch(()=>{}),loadQueueState().catch(()=>{})])}catch(e){$("#connection").textContent="SIN CONEXIÓN";$("#connection").className="pill muted";throw e}}
async function pollJobs(){for(const j of jobs){if(!j.task_id||["SUCCESS","FAILURE","COMPLETED","FAILED"].includes(j.state))continue;try{if(j.distributed){const d=await api("/trabajos-distribuidos/"+encodeURIComponent(j.workflow_id||j.job_id));j.state=d.status;if(d.stage)j.stage=d.stage;if(d.error)j.error=d.error;if(d.resultado)j.resultado=d.resultado;j.contributions=d.contributions||[]}else{const d=await api("/trabajos/"+encodeURIComponent(j.task_id));j.state=d.estado;if(d.resultado?.estado==="COMPLETADO")j.state="COMPLETED";if(d.error)j.state="FAILURE"}}catch(e){j.state=j.state||"PENDIENTE"}}localStorage.setItem(jobsKey,JSON.stringify(jobs));renderJobs()}
async function downloadJob(j){try{const route=j.distributed?"/descargas-distribuidas/":"/descargas/";const r=await fetch(route+encodeURIComponent(j.workflow_id||j.job_id),{headers:{"Authorization":"Bearer "+token}});if(!r.ok)throw new Error("El MP4 aún no está disponible.");const blob=await r.blob();const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download="short-"+j.job_id+".mp4";a.click();URL.revokeObjectURL(url)}catch(e){alert(e.message)}}
$("#token-form").addEventListener("submit",async e=>{e.preventDefault();token=$("#token").value.trim();try{await refresh();localStorage.setItem(tokenKey,token);showDashboard(true);$("#login-error").textContent="";}catch(err){$("#login-error").textContent=err.message;token=""}});
$("#short-form").addEventListener("submit",async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;button.textContent="Enviando…";try{const topic=$("#topic").value.trim();const provider="local";const d=await api("/crear-short-distribuido",{method:"POST",body:JSON.stringify({tema:topic,ai_provider:provider,ai_model:""})});jobs.unshift({topic,job_id:d.job_id,workflow_id:d.workflow_id,distributed:true,task_id:d.workflow_id,state:d.estado,stage:"EN_COLA"});jobs=jobs.slice(0,12);localStorage.setItem(jobsKey,JSON.stringify(jobs));$("#topic").value="";renderJobs();await refresh()}catch(err){alert(err.message)}finally{button.disabled=false;button.textContent="Enviar a producción"}});
$("#refresh").addEventListener("click",()=>refresh().catch(e=>alert(e.message)));
$("#logout").addEventListener("click",()=>{localStorage.removeItem(tokenKey);token="";showDashboard(false);$("#token").value=""});
if(token){$("#token").value=token;refresh().then(()=>showDashboard(true)).catch(()=>{localStorage.removeItem(tokenKey);token="";showDashboard(false)})}
renderJobs();setInterval(()=>{if(token&&!$("#dashboard").classList.contains("hidden"))refresh().catch(()=>{})},7000);
window.addEventListener("beforeinstallprompt",e=>{e.preventDefault();deferredInstall=e;$("#install").classList.remove("hidden")});
$("#install").addEventListener("click",async()=>{if(!deferredInstall)return;deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;$("#install").classList.add("hidden")});
if("serviceWorker"in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("/static/sw.js").catch(()=>{}));
const DEPT_LABELS={audio:"Audio",script:"Guion",marketing:"Marketing",development:"Desarrollo",rnd:"I + D",organization:"Organización"};
async function loadTeam(){
  const data=await api("/api/cluster/departments"),root=$("#team");
  if(!data.nodes.length){root.innerHTML='<p class="empty">No hay dispositivos registrados. Instala node_agent.py en otro equipo y configúralo para conectar con la IP del servidor.</p>';return}
  root.innerHTML=data.nodes.map(n=>'<article class="node-card" data-node="'+escapeHtml(n.id)+'"><div class="node-head"><div><strong>'+escapeHtml(n.name)+' · '+escapeHtml(n.role.toUpperCase())+'</strong><small>'+escapeHtml(n.id)+' · '+escapeHtml(n.status)+' · '+n.active_tasks+' tarea(s) activa(s)</small></div><span class="status">'+(Date.now()/1000-n.last_seen<90?"EN LÍNEA":"SIN SEÑAL")+'</span></div><div class="role-checks">'+data.departments.map(d=>'<label class="role-check"><input type="checkbox" value="'+d.id+'" '+(n.departments.includes(d.id)?"checked":"")+' '+(n.role==="junior"&&d.id==="audio"?"disabled":"")+'>'+escapeHtml(d.label)+'</label>').join("")+'</div><div class="node-actions"><button class="button secondary save-roles" data-node="'+escapeHtml(n.id)+'">Guardar roles</button></div></article>').join("");
  root.querySelectorAll(".save-roles").forEach(button=>button.addEventListener("click",async()=>{
    const card=button.closest(".node-card"),departments=[...card.querySelectorAll("input:checked")].map(x=>x.value);
    button.disabled=true;try{await api("/api/cluster/nodes/"+encodeURIComponent(button.dataset.node)+"/departments",{method:"PUT",body:JSON.stringify({departments})});button.textContent="Guardado";}catch(e){alert(e.message)}finally{button.disabled=false;setTimeout(()=>button.textContent="Guardar roles",1500)}
  }));
}
async function loadDepartmentTasks(){
  const data=await api("/api/cluster/work/tasks"),root=$("#department-tasks");
  root.innerHTML=data.tasks.length?data.tasks.map(t=>{
    const status=t.status.toLowerCase();
    const action=status==="queued"?'<button class="button secondary task-cancel" data-id="'+escapeHtml(t.id)+'" type="button">Cancelar</button>':status==="failed"?'<button class="button secondary task-retry" data-id="'+escapeHtml(t.id)+'" type="button">Reintentar</button>':"";
    return '<div class="job"><div><strong>'+escapeHtml(t.payload.title||t.kind)+' · '+escapeHtml(DEPT_LABELS[t.payload.department]||t.kind)+'</strong><small>'+escapeHtml(t.id)+' · '+new Date(t.created_at*1000).toLocaleString()+'</small><small>IA: '+escapeHtml(t.payload.ai_provider||"local")+(t.payload.ai_model?" · "+escapeHtml(t.payload.ai_model):"")+'</small>'+(t.result&&t.result.output?'<small>'+escapeHtml(t.result.output.slice(0,280))+'</small>':t.error?'<small>'+escapeHtml(t.error)+'</small>':"")+'</div><div class="job-actions"><span class="job-state">'+escapeHtml(status.toUpperCase())+'</span>'+action+'</div></div>';
  }).join(""):'<p class="empty">Todavía no hay tareas de departamento.</p>';
  root.querySelectorAll(".task-cancel").forEach(button=>button.addEventListener("click",async()=>{
    if(!confirm("¿Cancelar esta tarea que todavía está en cola?"))return;
    button.disabled=true;
    try{await api("/api/production/tasks/"+encodeURIComponent(button.dataset.id)+"/cancel",{method:"POST"});await loadDepartmentTasks();}
    catch(e){alert(e.message);button.disabled=false;}
  }));
  root.querySelectorAll(".task-retry").forEach(button=>button.addEventListener("click",async()=>{
    button.disabled=true;
    try{await api("/api/production/tasks/"+encodeURIComponent(button.dataset.id)+"/retry",{method:"POST"});await loadDepartmentTasks();}
    catch(e){alert(e.message);button.disabled=false;}
  }));
}
document.querySelectorAll(".tool-shortcut").forEach(button=>button.addEventListener("click",()=>{const department=button.dataset.dept;$("#department").value=department;$("#task-form").scrollIntoView({behavior:"smooth",block:"center"});$("#task-title").focus()}));
$("#load-team")?.addEventListener("click",()=>loadTeam().catch(e=>alert(e.message)));
$("#load-tasks")?.addEventListener("click",()=>loadDepartmentTasks().catch(e=>alert(e.message)));
$("#task-form")?.addEventListener("submit",async e=>{
  e.preventDefault();const button=e.submitter;button.disabled=true;button.textContent="Creando…";
  try{
    const provider="local";
    const body={department:$("#department").value,title:$("#task-title").value.trim(),instructions:$("#instructions").value.trim(),context:$("#context").value.trim(),priority:Number($("#priority").value),ai_provider:provider,ai_model:""};
    const result=await api("/api/cluster/work/tasks",{method:"POST",body:JSON.stringify(body)});
    $("#task-title").value="";$("#instructions").value="";$("#context").value="";
    await loadDepartmentTasks();alert("Tarea creada y puesta en cola: "+result.task_id);
  }catch(err){alert(err.message)}finally{button.disabled=false;button.textContent="Crear y enviar tarea"}
});

let selectedMasterRequest = null;
const masterLinkDialog = $("#master-link-dialog");

async function loadMasterRequests() {
  const panel = $("#master-link-requests");
  try {
    const {requests} = await api("/api/autolink/master/requests");
    panel.replaceChildren();
    if (!requests.length) {
      panel.textContent = "No hay solicitudes MASTER pendientes.";
      return;
    }
    for (const request of requests) {
      const row = document.createElement("article");
      row.className = "device-row";
      const name = document.createElement("strong");
      name.textContent = request.name;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary";
      button.textContent = "Revisar";
      button.addEventListener("click", () => {
        selectedMasterRequest = {id: request.id, challenge: request.challenge || null};
        $("#master-link-form").reset();
        $("#master-link-device").textContent = request.name;
        $("#master-link-feedback").textContent = "";
        masterLinkDialog.showModal();
      });
      row.append(name, button);
      panel.append(row);
    }
  } catch (error) {
    panel.textContent = error.message;
  }
}

$("#master-link-cancel")?.addEventListener("click", () => masterLinkDialog.close());
$("#master-link-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    await api("/api/autolink/master/requests/" + encodeURIComponent(selectedMasterRequest.id) + "/approve", {
      method: "POST",
      body: JSON.stringify({code: $("#master-link-code").value, grant_master: $("#master-link-grant").checked, challenge: selectedMasterRequest.challenge})
    });
    masterLinkDialog.close();
    await loadDevices();
  } catch (error) {
    $("#master-link-feedback").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

let selectedNodeRequest = null;
const nodeLinkDialog = $("#node-link-dialog");

async function loadNodeRequests() {
  const panel = $("#node-link-requests");
  if (!panel) return;
  try {
    const {requests} = await api("/api/autolink/requests");
    panel.replaceChildren();
    if (!requests.length) {
      panel.textContent = "No hay solicitudes NODE pendientes.";
      return;
    }
    for (const request of requests) {
      const row = document.createElement("article");
      row.className = "device-row";
      const name = document.createElement("strong");
      name.textContent = request.name || request.id;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button secondary";
      button.textContent = "Revisar NODE";
      button.addEventListener("click", () => {
        selectedNodeRequest = {id: request.id, challenge: request.challenge || null};
        $("#node-link-form").reset();
        $("#node-link-device").textContent = request.name || request.id;
        $("#node-link-feedback").textContent = "";
        nodeLinkDialog.showModal();
      });
      row.append(name, button);
      panel.append(row);
    }
  } catch (error) {
    panel.textContent = error.message;
  }
}

$("#node-link-cancel")?.addEventListener("click", () => nodeLinkDialog.close());
$("#node-link-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  if (!selectedNodeRequest) return;
  const button = event.submitter;
  button.disabled = true;
  try {
    const code = $("#node-link-code").value;
    if (!selectedNodeRequest.challenge) throw new Error("Solicitud antigua: renueva la vinculación desde NODE.");
    await api("/api/desktop/requests/node/" + encodeURIComponent(selectedNodeRequest.id), {
      method: "POST",
      body: JSON.stringify({code, challenge: selectedNodeRequest.challenge})
    });
    nodeLinkDialog.close();
    await loadNodeRequests();
    await loadDevices();
  } catch (error) {
    $("#node-link-feedback").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

async function loadDevices(){
  await Promise.all([loadMasterRequests(), loadNodeRequests()]);
  const data=await api("/api/devices"),root=$("#device-list");
  root.innerHTML=data.devices.length?data.devices.map(d=>'<article class="device-row"><div><strong>'+escapeHtml(d.name)+' · '+(d.role==='master'?'MASTER':'WORKER')+'</strong><small>'+(d.ip_address==='AutoLink'?'AutoLink HTTPS':'IP: '+escapeHtml(d.ip_address))+' · Creado: '+new Date(d.created_at*1000).toLocaleString()+'</small><small class="'+(d.revoked_at?'status ready':'status')+'">'+(d.revoked_at?'REVOCADO':(d.role==='master'?'CONTROL TOTAL':'COLABORADOR'))+'</small></div>'+(!d.revoked_at?'<button class="button secondary revoke-device" data-id="'+escapeHtml(d.id)+'" type="button">Revocar</button>':'')+'</article>').join(""):'<p class="empty">Todavía no hay dispositivos autorizados.</p>';
  root.querySelectorAll(".revoke-device").forEach(button=>button.addEventListener("click",async()=>{
    if(!confirm("¿Revocar el acceso de este dispositivo?"))return;
    button.disabled=true;
    try{await api("/api/devices/"+encodeURIComponent(button.dataset.id),{method:"DELETE"});await loadDevices();}
    catch(e){alert(e.message);button.disabled=false;}
  }));
}
$("#device-form")?.addEventListener("submit",async e=>{
  e.preventDefault();const button=e.submitter;button.disabled=true;button.textContent="Generando token…";
  try{
    const body={name:$("#device-name").value.trim(),ip_address:$("#device-ip").value.trim(),role:$("#device-role").value};
    const result=await api("/api/devices",{method:"POST",body:JSON.stringify(body)});
    const panel=$("#new-device-token");panel.classList.remove("hidden");
    panel.innerHTML="";
    const title=document.createElement("strong");title.textContent="Token "+(result.role==="master"?"MASTER":"WORKER")+" · "+result.name+" · "+result.ip_address;
    const warning=document.createElement("p");warning.textContent="Cópialo ahora para configurar un dispositivo anterior. Por seguridad no volverá a mostrarse.";
    const tokenText=document.createElement("textarea");tokenText.readOnly=true;tokenText.rows=3;tokenText.value=result.token;
    const copy=document.createElement("button");copy.type="button";copy.className="button";copy.textContent="Copiar token";
    copy.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(result.token);copy.textContent="Copiado";}catch(_){tokenText.select();document.execCommand("copy");copy.textContent="Seleccionado para copiar";}});
    panel.append(title,warning,tokenText,copy);
    $("#device-name").value="";$("#device-ip").value="";
    await loadDevices();
  }catch(err){alert(err.message);}
  finally{button.disabled=false;button.textContent="＋ Crear token para este dispositivo";}
});
$("#load-devices")?.addEventListener("click",()=>loadDevices().catch(e=>alert(e.message)));

function selectedAiNode(){return aiNodes.find(n=>n.node_id===$("#ai-node")?.value);}
function renderNodeAI(){
  const node=selectedAiNode(),options=$("#ai-model-options"),active=$("#ai-active-model");
  if(!node){$("#ai-node-status").textContent="No hay nodos registrados.";options.innerHTML='<p class="empty">Conecta un agente para administrar modelos locales.</p>';active.innerHTML='<option value="">Sin modelos</option>';return;}
  const online=node.status!=="offline"&&(Date.now()/1000-node.last_seen)<90;
  $("#ai-node-status").textContent=node.name+" · "+(online?"EN LÍNEA":"SIN SEÑAL")+" · Ollama "+(node.ollama_available?"DISPONIBLE":"NO DISPONIBLE")+" · "+Number(node.disk_free_gb||0).toFixed(1)+" GB libres";
  const installed=new Set(node.installed_models||[]);
  options.innerHTML=(node.model_options||[]).map(m=>'<label class="ai-model-option"><input type="checkbox" value="'+escapeHtml(m.name)+'" '+(installed.has(m.name)?"disabled":"")+'><span><strong>'+escapeHtml(m.name)+'</strong><small>'+escapeHtml(m.level||"modelo local")+' · RAM aprox. '+m.ram_mb+' MB · disco '+m.disk_gb+' GB</small></span><em>'+(installed.has(m.name)?"INSTALADO":"DISPONIBLE")+'</em></label>').join("")||'<p class="empty">No hay modelos compatibles con este hardware.</p>';
  const models=[...installed];
  active.innerHTML=models.length?models.map(m=>'<option value="'+escapeHtml(m)+'" '+(m===node.selected_model?"selected":"")+'>'+escapeHtml(m)+'</option>').join(""):'<option value="">No hay modelos instalados</option>';
  $("#download-ai-models").disabled=!online||!node.ollama_available;
  $("#activate-ai-model").disabled=!models.length||!online;
  $("#setup-ollama").disabled=!online;
  $("#setup-ollama").textContent=node.ollama_binary?"Iniciar Ollama en este nodo":"Instalar Ollama en este nodo";
}
async function loadAIManagement(){
  const data=await api("/api/ai/nodes");aiNodes=data.nodes||[];
  const select=$("#ai-node"),previous=select.value;
  select.innerHTML=aiNodes.length?aiNodes.map(n=>'<option value="'+escapeHtml(n.node_id)+'">'+escapeHtml(n.name)+' · '+escapeHtml(n.role.toUpperCase())+'</option>').join(""):'<option value="">Sin nodos</option>';
  if(aiNodes.some(n=>n.node_id===previous))select.value=previous;
  renderNodeAI();
}
$("#ai-node")?.addEventListener("change",renderNodeAI);
$("#setup-ollama")?.addEventListener("click",async()=>{
  const node=selectedAiNode();if(!node)return;
  const action=node.ollama_binary?"start_ollama":"install_ollama";
  const button=$("#setup-ollama");button.disabled=true;
  try{const result=await api("/api/ai/nodes/"+encodeURIComponent(node.node_id)+"/ollama",{method:"POST",body:JSON.stringify({action})});$("#ai-model-feedback").textContent="Preparación de Ollama enviada. Tarea: "+result.task_id;}
  catch(e){alert(e.message)}finally{button.disabled=false;}
});
$("#refresh-ai")?.addEventListener("click",()=>loadAIManagement().catch(e=>alert(e.message)));
$("#download-ai-models")?.addEventListener("click",async()=>{
  const node=selectedAiNode(),models=[...$("#ai-model-options").querySelectorAll('input[type="checkbox"]:checked')].map(x=>x.value);
  if(!node||!models.length){alert("Selecciona al menos un modelo local.");return;}
  const button=$("#download-ai-models");button.disabled=true;button.textContent="Enviando descarga…";
  try{const result=await api("/api/ai/nodes/"+encodeURIComponent(node.node_id)+"/models",{method:"POST",body:JSON.stringify({models})});$("#ai-model-feedback").textContent="Descarga enviada al nodo. ID de tarea: "+result.task_id;await loadDepartmentTasks();}
  catch(e){alert(e.message)}finally{button.disabled=false;button.textContent="Descargar modelos seleccionados";}
});
$("#activate-ai-model")?.addEventListener("click",async()=>{
  const node=selectedAiNode(),model=$("#ai-active-model").value;if(!node||!model)return;
  try{const result=await api("/api/ai/nodes/"+encodeURIComponent(node.node_id)+"/select-model",{method:"POST",body:JSON.stringify({model})});$("#ai-model-feedback").textContent="Selección enviada al nodo. Tarea: "+result.task_id;}
  catch(e){alert(e.message)}
});
async function loadQueueState(){
  const data=await api("/api/production/queue");
  $("#queue-state").textContent=data.paused?"PAUSADA · Los nodos no reclamarán nuevas tareas. Las tareas ya iniciadas seguirán ejecutándose.":"ACTIVA · Los nodos pueden reclamar nuevas tareas.";
  $("#pause-queue").disabled=!!data.paused;
  $("#resume-queue").disabled=!data.paused;
}
async function setQueuePaused(paused){
  await api("/api/production/queue",{method:"PUT",body:JSON.stringify({paused})});
  await loadQueueState();
}
$("#pause-queue")?.addEventListener("click",()=>setQueuePaused(true).catch(e=>alert(e.message)));
$("#resume-queue")?.addEventListener("click",()=>setQueuePaused(false).catch(e=>alert(e.message)));

let lastJoinId = "";
$("#join-form")?.addEventListener("submit",async e=>{
 e.preventDefault(); const button=e.submitter; button.disabled=true;
 try {
 const result=await api("/api/deployment/invitations",{method:"POST",body:JSON.stringify({name:$("#join-name").value.trim(),expires_minutes:Number($("#join-minutes").value)})});
 lastJoinId=result.id; const portal=new URL(result.portal_origin); if(portal.protocol!=="https:"||portal.username||portal.password||portal.pathname!=="/"||portal.search||portal.hash)throw new Error("Configura GENESIS_PORTAL_ORIGIN con un origen HTTPS válido."); $("#join-link").value=new URL(result.path,portal.origin).href;
 $("#join-feedback").textContent="Comparte este enlace con el colaborador. Caduca: "+new Date(result.expires*1000).toLocaleString();
 $("#join-revoke").disabled=false;
 }catch(err){$("#join-feedback").textContent=err.message;}finally{button.disabled=false;}
});
$("#join-revoke")?.addEventListener("click",async()=>{
 if(!lastJoinId)return;
 try{await api("/api/deployment/invitations/"+encodeURIComponent(lastJoinId),{method:"DELETE"});lastJoinId="";$("#join-link").value="";$("#join-revoke").disabled=true;$("#join-feedback").textContent="Invitación revocada.";}catch(err){$("#join-feedback").textContent=err.message;}
});


// Solicitudes de vinculación: comprobación periódica y aviso visible sin aprobación automática.
let previousPendingIds = null;
async function pollPendingLinks() {
  if (!token || $("#dashboard")?.classList.contains("hidden")) return;
  try {
    const [masters, nodes] = await Promise.all([
      api("/api/autolink/master/requests"),
      api("/api/autolink/requests")
    ]);
    const masterList = masters.requests || [];
    const nodeList = nodes.requests || [];
    const ids = [...masterList.map(x=>"master:"+x.id),...nodeList.map(x=>"node:"+(x.id||x.node_id))];
    const newIds = previousPendingIds === null ? [] : ids.filter(id=>!previousPendingIds.includes(id));
    previousPendingIds = ids;
    const panel = $("#master-link-requests");
    if (panel) await loadMasterRequests();
    if ($("#node-link-requests")) await loadNodeRequests();
    let banner = document.getElementById("genesis-pending-alert");
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "genesis-pending-alert";
      banner.setAttribute("role","status");
      banner.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:1000;background:#17304b;color:#fff;padding:14px;border:1px solid #8ab7ff;border-radius:12px;box-shadow:0 6px 24px #0008;max-width:360px";
      document.body.appendChild(banner);
    }
    const count = ids.length;
    banner.hidden = count===0;
    banner.textContent = count+" solicitud(es) pendientes: "+masterList.length+" MASTER y "+nodeList.length+" nodos. ";
    if (count) {
      const go = document.createElement("a");
      go.href = "#device-management";
      go.textContent = "Revisar solicitudes";
      go.style.cssText = "color:#a8e7ff;text-decoration:underline;margin-left:8px";
      banner.appendChild(go);
    }
    if (newIds.length) document.title = "("+count+" pendientes) MASTER STUDIO AI";
    else if (!count) document.title = "MASTER STUDIO AI";
  } catch (error) {
    // Conservar el estado anterior si la conexión se interrumpe.
  }
}
setInterval(pollPendingLinks,5000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)pollPendingLinks()});
pollPendingLinks();
