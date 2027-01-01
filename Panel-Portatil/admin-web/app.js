const pages=['Resumen','Paradas','Tarifas','Ventas','Cierres de caja','Terminales','Rutas','Turnos semanales','Actividad'];
const $=s=>document.querySelector(s);
let page=pages[0], catalog={stops:[],fares:[]}, csrfToken='';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const usd=c=>'$ '+(Number(c)/100).toFixed(2);
const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Guayaquil'}).format(new Date());
function showLogin(message=''){
 csrfToken='';$('#adminApp').hidden=true;$('#loginView').hidden=false;
 $('#loginNotice').textContent=message;
 const password=$('#loginForm [name=password]');if(password)password.value='';
 const otp=$('#loginForm [name=otp]');if(otp)otp.value='';
}
async function api(path,data){
 const options={credentials:'same-origin'};
 if(data){
  options.method='POST';options.headers={'Content-Type':'application/json'};
  options.body=JSON.stringify(data);
  if(path!=='auth/login'){
   if(!csrfToken)throw Error('La sesión administrativa no está activa');
   options.headers['X-CSRF-Token']=csrfToken;
  }
 }
 const r=await fetch('/api/'+path,options);
 let j={};try{j=await r.json()}catch{}
 if(!r.ok){
  if(r.status===401&&path!=='auth/login'){showLogin('La sesión expiró. Inicie sesión nuevamente.')}
  throw Error(j.error||'No se pudo completar la solicitud');
 }
 return j;
}
function table(head,body){return '<table><thead><tr>'+head.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+(body.length?body.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join(''):'<tr><td colspan="'+head.length+'" class="muted">Sin registros</td></tr>')+'</tbody></table>'}
function article(title,html){return '<article><h2>'+title+'</h2>'+html+'</article>'}
function salesTable(s){return table(['N.º','Referencia','Fecha','Origen','Destino','Precio','Bus','Estado'],s.map(x=>[x.number,x.ticket_ref||x.id,x.timestamp,x.origin_name,x.destination_name,usd(x.cents),x.bus,x.void_reason?'Anulada':'Sincronizada']))}
function stopSelect(name){return '<label>'+ (name==='origin'?'Origen':'Destino')+'<select name="'+name+'" required><option value="">Seleccione</option>'+catalog.stops.filter(s=>s.active).map(s=>'<option value="'+s.id+'">'+esc(s.name)+'</option>').join('')+'</select></label>'}
function form(id,html,button){return '<form id="'+id+'">'+html+'<button class="action">'+button+'</button></form>'}
function field(name,label,type='text',value=''){return '<label>'+label+'<input required name="'+name+'" type="'+type+'" value="'+esc(value)+'"></label>'}
function bind(id,fn){let f=$('#'+id);if(f)f.onsubmit=async e=>{e.preventDefault();try{const message=await fn(Object.fromEntries(new FormData(f)));$('#notice').textContent=typeof message==='string'?message:'Operación guardada';await render()}catch(err){$('#notice').textContent=err.message}}}
async function render(){
 $('#title').textContent=page;$('#nav').innerHTML=pages.map((p,i)=>'<button class="'+(p===page?'selected':'')+'" data-i="'+i+'">'+p+'</button>').join('');
 document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{page=pages[+b.dataset.i];$('#notice').textContent='';render().catch(show)});
 catalog=await api('catalog');$('#demoBanner').hidden=!catalog.demo;let out='';
 if(page===pages[0]){let d=await api('dashboard');out='<div class="cards">'+[['Boletos vendidos',d.count],['Recaudación',usd(d.total)],['Ventas de hoy',d.today],['TPV registrados',d.devices.length]].map(x=>'<div class="card"><span class="muted">'+x[0]+'</span><strong>'+x[1]+'</strong></div>').join('')+'</div>'+article('Últimas operaciones',salesTable(d.recent))+article('Ventas por autobús',table(['Bus','Recaudación'],Object.entries(d.buses).map(([b,c])=>[b,usd(c)])))+article('Conexión de terminales',table(['Bus','Último contacto','Pendientes informadas'],d.devices.map(x=>[x.bus,x.seen,x.pending])))}
 if(page===pages[1]){out=article('Añadir parada',form('stop',field('name','Nombre')+field('position','Orden','number','0'),'Guardar'))+article('Paradas del recorrido',table(['ID','Nombre','Orden','Estado'],catalog.stops.map(x=>[x.id,x.name,x.position,x.active?'Activa':'Inactiva']))+form('edit',field('id','ID','number')+field('name','Nombre')+field('position','Orden','number','0')+'<label>Estado<select name="active"><option value="1">Activa</option><option value="0">Inactiva</option></select></label>','Actualizar'));bind('stop',d=>api('stops',d));bind('edit',d=>api('stops',{...d,active:d.active==='1'}))}
 if(page===pages[2]){let names=Object.fromEntries(catalog.stops.map(s=>[s.id,s.name]));out=article('Nueva tarifa',form('fare',stopSelect('origin')+stopSelect('destination')+field('price','Precio USD','number')+field('effective','Vigente desde','date',today()),'Guardar tarifa'))+article('Historial de tarifas',table(['Origen','Destino','Precio','Vigencia'],catalog.fares.map(x=>[names[x.origin],names[x.destination],usd(x.cents),x.effective])));setTimeout(()=>{let p=$('[name=price]');if(p){p.step='0.01';p.min='0'}},0);bind('fare',d=>api('fares',{...d,cents:Math.round(Number(d.price)*100)}))}
 if(page===pages[3]){let s=await api('sales');let filters='<label>Fecha<input name="day" type="date"></label><label>Número<input name="number" type="number"></label><label>Origen<input name="origin"></label><label>Destino<input name="destination"></label>';out=article('Consultar boletos',form('filter',filters,'Filtrar')+'<div id="salesTable">'+salesTable(s)+'</div>')+article('Anular boleto',form('void',field('id','Identificador interno')+field('reason','Motivo'),'Registrar anulación'))+article('Identificadores',table(['N.º','Identificador interno'],s.map(x=>[x.number,x.id])));$('#content').innerHTML=out;bind('void',d=>api('void',d));$('#filter').onsubmit=e=>{e.preventDefault();let d=Object.fromEntries(new FormData(e.target));$('#salesTable').innerHTML=salesTable(s.filter(x=>(!d.day||x.day===d.day)&&(!d.number||String(x.number)===d.number)&&(!d.origin||x.origin_name.toLowerCase().includes(d.origin.toLowerCase()))&&(!d.destination||x.destination_name.toLowerCase().includes(d.destination.toLowerCase()))))};return}
 if(page===pages[4]){let c=await api('closings');out=article('Registrar cierre',form('close',field('bus','Autobús')+field('driver','Conductor')+field('day','Fecha','date',today())+field('cash','Efectivo USD','number'),'Cerrar caja'))+article('Historial',table(['Fecha','Bus','Conductor','Boletos','Esperado','Declarado','Diferencia'],c.map(x=>[x.day,x.bus,x.driver,x.count,usd(x.expected),usd(x.declared),usd(x.declared-x.expected)])));bind('close',d=>api('admin/close',{...d,declared:Math.round(Number(d.cash)*100)}));setTimeout(()=>{let p=$('[name=cash]');if(p)p.step='0.01'},0)}
 if(page===pages[5]){
  let terminals=await api('admin/terminals');
  out=article('Registrar terminal',form('terminal',field('label','Identificación')+field('bus','Autobús'),'Crear credencial'))+
   article('Terminales registradas',table(['Identificación','Terminal ID','Autobús','Estado','Último contacto','Pendientes'],terminals.map(x=>[
    x.label,x.id,x.bus,x.active?'Activa':'Revocada',x.seen||'Sin conexión',x.pending
   ])))+
   article('Revocar terminal',form('revokeTerminal',field('terminal_id','Terminal ID'),'Revocar'));
  $('#content').innerHTML=out;
  $('#terminal').onsubmit=async e=>{
   e.preventDefault();
   try{
    const result=await api('admin/terminals',Object.fromEntries(new FormData(e.currentTarget)));
    $('#notice').textContent='Terminal creada. Guarde ahora el secreto; no se volverá a mostrar. ID: '+result.terminal_id+' · Secreto: '+result.device_secret;
    await render();
   }catch(err){$('#notice').textContent=err.message}
  };
  bind('revokeTerminal',async d=>{
   if(!window.confirm('¿Revocar permanentemente esta terminal?'))return 'Revocación cancelada.';
   await api('admin/terminals/revoke',d);
   return 'Terminal revocada.';
  });
  return;
 }
 if(page===pages[6]){
  let routes=await api('routes');
  function routeSelect(name,selected){
   return '<label>'+name+'<select name="'+name+'" required><option value="">Seleccione ruta</option>'+routes.map(r=>'<option value="'+r.id+'" '+(selected==r.id?'selected':'')+'>'+esc(r.name)+'</option>').join('')+'</select></label>';
  }
  out=article('Nueva ruta',form('route',field('name','Nombre de la ruta')+'<label>Estado<select name="active"><option value="1">Activa</option><option value="0">Inactiva</option></select></label>','Crear ruta'))+
   article('Rutas registradas',table(['ID','Nombre','Estado','Paradas','Tramos'],routes.map(x=>[
    x.id,x.name,x.active?'Activa':'Inactiva',(x.stops||[]).length,(x.segments||[]).length
   ])))+
   article('Editar ruta',form('editRoute',field('id','ID','number')+field('name','Nombre')+'<label>Estado<select name="active"><option value="1">Activa</option><option value="0">Inactiva</option></select></label>','Actualizar ruta'))+
   article('Paradas de ruta',form('routeStop',routeSelect('route_id','Ruta')+field('stop_id','Parada','number')+field('position','Posición','number','0'),'Agregar parada'))+
   article('Precios de tramo',form('routeSegment',routeSelect('segment_route','Ruta')+field('segment_origin','Parada origen','number')+field('segment_destination','Parada destino','number')+field('segment_price','Precio USD','number'),'Guardar precio'));
  $('#content').innerHTML=out;
  bind('route',d=>api('admin/routes',d));
  bind('editRoute',d=>api('admin/routes',{...d,active:d.active==='1'}));
  bind('routeStop',d=>api('admin/route-stops',{...d,route_id:Number(d.route_id),stop_id:Number(d.stop_id),position:Number(d.position)}));
  bind('routeSegment',d=>api('admin/route-segments',{...d,route_id:Number(d.route_id),origin:Number(d.origin),destination:Number(d.destination),cents:Math.round(Number(d.price)*100)}));
  setTimeout(()=>{let p=$('[name=segment_price]');if(p){p.step='0.01';p.min='0'}},0);
  return;
 }
 if(page===pages[7]){
  let turns=await api('weekly-turns');
  let routes=await api('routes');
  function weekdayName(w){return ['Domingo','Lunes','Martes','Miércoles','Jueves','Viernes','Sábado'][w];}
  function turnRouteSelect(name,selected){
   return '<label>'+name+'<select name="'+name+'" required><option value="">Ninguna</option>'+routes.map(r=>'<option value="'+r.id+'" '+(selected==r.id?'selected':'')+'>'+esc(r.name)+'</option>').join('')+'</select></label>';
  }
  out=article('Configurar turno por día',form('weeklyTurn',field('bus','Autobús')+field('weekday','Día de la semana','number','0')+turnRouteSelect('route_id','Ruta')+'<label>Estado<select name="active"><option value="1">Activo</option><option value="0">Inactivo</option></select></label>','Guardar turno'))+
   article('Turnos asignados',table(['Bus','Día','Ruta','Estado'],turns.map(x=>[x.bus,weekdayName(x.weekday),x.route_name||'Sin asignar',x.active?'Activo':'Inactivo'])));
  $('#content').innerHTML=out;
  bind('weeklyTurn',async d=>{
   const weekday=Number(d.weekday);
   if(weekday<0||weekday>6)throw Error('El día debe estar entre 0 y 6');
   return api('admin/weekly-turns',{...d,weekday,active:d.active==='1',route_id:d.route_id||undefined});
  });
  setTimeout(()=>{let p=$('[name=weekday]');if(p){p.min='0';p.max='6'}},0);
  return;
 }
 if(page===pages[8]){
  let events=await api('events');
  out=article('Historial de actividad',table(['Fecha','Acción','Detalle'],events.map(x=>[x.created,x.action,x.detail])));
 }
 $('#content').innerHTML=out;
 // Forms are bound after insertion.
 if(page===pages[1]){bind('stop',d=>api('stops',d));bind('edit',d=>api('stops',{...d,active:d.active==='1'}))}
 if(page===pages[2])bind('fare',d=>api('fares',{...d,cents:Math.round(Number(d.price)*100)}));
 if(page===pages[4])bind('close',d=>api('admin/close',{...d,declared:Math.round(Number(d.cash)*100)}));
}
function show(e){$('#notice').textContent=e.message}
async function start(){
 $('#loginForm').onsubmit=async e=>{
  e.preventDefault();$('#loginNotice').textContent='';
  const data=Object.fromEntries(new FormData(e.currentTarget));
  try{
   const result=await api('auth/login',data);
   csrfToken=result.csrf_token;$('#loginView').hidden=true;$('#adminApp').hidden=false;
   e.currentTarget.reset();await render();
  }catch(err){$('#loginNotice').textContent=err.message}
 };
 $('#logoutButton').onclick=async()=>{
  try{await api('auth/logout',{});showLogin('Sesión cerrada.')}
  catch(err){showLogin(err.message)}
 };
 try{
  const session=await api('auth/session');
  if(!session.authenticated){showLogin();return}
  csrfToken=session.csrf_token;$('#loginView').hidden=true;$('#adminApp').hidden=false;
  await render();
 }catch(err){showLogin(err.message)}
}
start();
setInterval(()=>{if(!$('#adminApp').hidden&&page===pages[0]&&!document.hidden)render().catch(show)},15000);

