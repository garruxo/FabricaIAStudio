const $=s=>document.querySelector(s);
const tokenKey="masterStudioToken";
const jobsKey="masterStudioJobs";
let token=localStorage.getItem(tokenKey)||"";
let jobs=JSON.parse(localStorage.getItem(jobsKey)||"[]");
let deferredInstall=null;
const headers=()=>({"Authorization":"Bearer "+token,"Content-Type":"application/json"});
async function api(path,options={}){const r=await fetch(path,{...options,headers:{...headers(),...(options.headers||{})}});let data={};try{data=await r.json()}catch{}if(!r.ok)throw new Error(data.detail||"Error de conexión ("+r.status+")");return data}
function showDashboard(on){$("#login").classList.toggle("hidden",on);$("#dashboard").classList.toggle("hidden",!on)}
function renderJobs(){const root=$("#jobs");if(!jobs.length){root.innerHTML='<p class="empty">Todavía no hay trabajos en esta sesión.</p>';return}root.innerHTML=jobs.map((j,i)=>'<div class="job"><div><strong>'+escapeHtml(j.topic)+'</strong><small>'+escapeHtml(j.distributed?(j.stage||"EN COLA"):(j.task_id||""))+'</small></div><div class="job-actions"><span class="job-state">'+escapeHtml(j.state||"EN_COLA")+'</span>'+(j.state==="SUCCESS"||j.state==="COMPLETED"?'<button class="button secondary" data-download="'+i+'">Descargar MP4</button>':"")+'</div></div>').join("");root.querySelectorAll("[data-download]").forEach(b=>b.addEventListener("click",()=>downloadJob(jobs[Number(b.dataset.download)])))}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function refresh(){try{const d=await api("/api/estado");$("#connection").textContent="SERVIDOR CONECTADO";$("#connection").className="pill online";$("#master-status").textContent=d.centralita;$("#redis-status").textContent=d.redis;$("#node-count").textContent=d.nodos_conectados;$("#modules").innerHTML=d.departamentos.map(m=>'<article class="module"><div class="module-top"><span class="module-icon">'+(m.id==="shorts"?"▶":m.id==="cine"?"✦":m.id==="guion"?"✎":m.id==="imagen"?"▧":"♫")+'</span><span class="status '+(m.estado==="PREPARADO"?"ready":"")+'">'+m.estado+'</span></div><h3>'+escapeHtml(m.nombre)+'</h3><p>'+(m.estado==="DISPONIBLE"?"Conectado a la centralita.":"Módulo previsto; se activará cuando se integre.")+'</p></article>').join("");await pollJobs();await Promise.all([loadTeam().catch(()=>{}),loadDepartmentTasks().catch(()=>{})])}catch(e){$("#connection").textContent="SIN CONEXIÓN";$("#connection").className="pill muted";throw e}}
async function pollJobs(){for(const j of jobs){if(!j.task_id||["SUCCESS","FAILURE","COMPLETED","FAILED"].includes(j.state))continue;try{if(j.distributed){const d=await api("/trabajos-distribuidos/"+encodeURIComponent(j.workflow_id||j.job_id));j.state=d.status;if(d.stage)j.stage=d.stage;if(d.error)j.error=d.error;if(d.resultado)j.resultado=d.resultado}else{const d=await api("/trabajos/"+encodeURIComponent(j.task_id));j.state=d.estado;if(d.resultado?.estado==="COMPLETADO")j.state="COMPLETED";if(d.error)j.state="FAILURE"}}catch(e){j.state=j.state||"PENDIENTE"}}localStorage.setItem(jobsKey,JSON.stringify(jobs));renderJobs()}
async function downloadJob(j){try{const route=j.distributed?"/descargas-distribuidas/":"/descargas/";const r=await fetch(route+encodeURIComponent(j.workflow_id||j.job_id),{headers:{"Authorization":"Bearer "+token}});if(!r.ok)throw new Error("El MP4 aún no está disponible.");const blob=await r.blob();const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download="short-"+j.job_id+".mp4";a.click();URL.revokeObjectURL(url)}catch(e){alert(e.message)}}
$("#token-form").addEventListener("submit",async e=>{e.preventDefault();token=$("#token").value.trim();try{await refresh();localStorage.setItem(tokenKey,token);showDashboard(true);$("#login-error").textContent="";}catch(err){$("#login-error").textContent=err.message;token=""}});
$("#short-form").addEventListener("submit",async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;button.textContent="Enviando…";try{const topic=$("#topic").value.trim();const d=await api("/crear-short-distribuido",{method:"POST",body:JSON.stringify({tema:topic})});jobs.unshift({topic,job_id:d.job_id,workflow_id:d.workflow_id,distributed:true,task_id:d.workflow_id,state:d.estado,stage:"EN_COLA"});jobs=jobs.slice(0,12);localStorage.setItem(jobsKey,JSON.stringify(jobs));$("#topic").value="";renderJobs();await refresh()}catch(err){alert(err.message)}finally{button.disabled=false;button.textContent="Enviar a producción"}});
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
  root.innerHTML=data.tasks.length?data.tasks.map(t=>'<div class="job"><div><strong>'+escapeHtml(t.payload.title||t.kind)+' · '+escapeHtml(DEPT_LABELS[t.payload.department]||t.kind)+'</strong><small>'+escapeHtml(t.id)+' · '+new Date(t.created_at*1000).toLocaleString()+'</small>'+(t.result&&t.result.output?'<small>'+escapeHtml(t.result.output.slice(0,280))+'</small>':t.error?'<small>'+escapeHtml(t.error)+'</small>':'')+'</div><div class="job-actions"><span class="job-state">'+escapeHtml(t.status.toUpperCase())+'</span></div></div>').join(""):'<p class="empty">Todavía no hay tareas de departamento.</p>';
}
$("#load-team")?.addEventListener("click",()=>loadTeam().catch(e=>alert(e.message)));
$("#load-tasks")?.addEventListener("click",()=>loadDepartmentTasks().catch(e=>alert(e.message)));
$("#task-form")?.addEventListener("submit",async e=>{
  e.preventDefault();const button=e.submitter;button.disabled=true;button.textContent="Creando…";
  try{
    const body={department:$("#department").value,title:$("#task-title").value.trim(),instructions:$("#instructions").value.trim(),context:$("#context").value.trim(),priority:Number($("#priority").value)};
    const result=await api("/api/cluster/work/tasks",{method:"POST",body:JSON.stringify(body)});
    $("#task-title").value="";$("#instructions").value="";$("#context").value="";
    await loadDepartmentTasks();alert("Tarea creada y puesta en cola: "+result.task_id);
  }catch(err){alert(err.message)}finally{button.disabled=false;button.textContent="Crear y enviar tarea"}
});
