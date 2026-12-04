const profiles = {
  Administrador: { initials:'AD', access:['dashboard','carga','mantenedor','auditoria','usuarios'] },
  'Analista tributario': { initials:'AT', access:['dashboard','carga','mantenedor'] },
  Auditor: { initials:'AU', access:['dashboard','mantenedor','auditoria'] }
};

const routeByPage = { dashboard:'resumen', carga:'carga', mantenedor:'mantenedor', auditoria:'auditoria', usuarios:'usuarios' };
const savedRoute = location.hash.replace('#/','');
const initialPage = Object.keys(routeByPage).find(key => routeByPage[key] === savedRoute) || 'dashboard';

let state = {
  profile:'Analista tributario',
  username:'analista',
  page:'login',
  selected:null,
  toast:'',
  progress:0,
  file:'',
  fileText:'',
  validation:null,
  isReading:false,
  validationRunning:false,
  dashboard:null,
  serverAudit:null,
  users:[],
  records:[]
};

const app = document.querySelector('#app');
const navItems = [['dashboard','Resumen'],['carga','Carga masiva'],['mantenedor','Mantenedor'],['auditoria','Auditoría'],['usuarios','Usuarios']];
const statusClass = status => status === 'Válido' ? 'ok' : status === 'Advertencia' ? 'warn' : 'bad';
const statusIcon = status => status === 'Válido' ? '●' : status === 'Advertencia' ? '▲' : '●';

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {'Content-Type':'application/json', ...(options.headers || {})},
  });
  const body = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    const error = new Error(body?.error || body?.errors?.join('. ') || 'No fue posible completar la solicitud');
    error.status = response.status;
    throw error;
  }
  return body;
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, character => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[character]);
}

function escapeCsv(value) {
  const raw = String(value ?? '');
  const text = /^[\t\r ]*[=+\-@]/.test(raw) ? `'${raw}` : raw;
  return `"${text.replaceAll('"','""')}"`;
}

function downloadFile(filename, content, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function showToast(text) {
  state.toast = text;
  render();
  window.setTimeout(() => { state.toast = ''; render(); }, 2600);
}

async function recordAudit(action, detail) {
  await api('/api/audit', {
    method:'POST',
    body:JSON.stringify({action,detail})
  });
}

function mapDeclarations(items) {
  return items.map(item => ({
    id:item.id,
    rut:item.rut,
    periodo:item.periodo,
    monto:item.monto,
    montoNumero:item.monto_numero,
    estado:item.estado === 'Valido' ? 'Válido' : item.estado,
    codigo:item.codigo,
    lote:item.lote,
    fecha:item.fecha,
    error:item.observacion
  }));
}

async function loadAuthenticatedData() {
  const session = await api('/api/session');
  if (!session.authenticated) {
    const error = new Error('Autenticación requerida');
    error.status = 401;
    throw error;
  }
  state.profile = session.user.profile;
  state.username = session.user.username;
  if (profiles[state.profile].access.includes('dashboard')) {
    state.dashboard = await api('/api/dashboard');
  }
  const result = await api('/api/declarations');
  state.records = mapDeclarations(result.items);
  if (profiles[state.profile].access.includes('usuarios')) {
    state.users = (await api('/api/users')).items;
  }
}

async function refreshAuthenticatedData() {
  const declarations = await api('/api/declarations');
  state.records = mapDeclarations(declarations.items);
  if (profiles[state.profile].access.includes('dashboard')) {
    state.dashboard = await api('/api/dashboard');
  }
}

async function bootstrap() {
  try {
    await loadAuthenticatedData();
    const page = profiles[state.profile].access.includes(initialPage)
      ? initialPage
      : Object.keys(routeByPage).find(candidate => profiles[state.profile].access.includes(candidate));
    setPage(page);
  } catch (error) {
    state.page = 'login';
    if (error.status !== 401) state.toast = error.message;
    history.replaceState(null,'',location.pathname);
    render();
  }
}

function setPage(page) {
  if (!profiles[state.profile].access.includes(page)) {
    showToast('Tu perfil no tiene permiso para abrir esta sección.');
    return;
  }
  state.page = page;
  state.selected = null;
  const hash = routeByPage[page];
  history.replaceState(null,'', hash ? `#/` + hash : location.pathname);
  render();
  if (page === 'auditoria') {
    api('/api/audit').then(result => {
      state.serverAudit = result.items;
      render();
    }).catch(error => showToast(error.message));
  }
}

function renderLogin() {
  app.innerHTML = `<section class="login-shell">
    <div class="brand-panel">
      <div class="wordmark">NUAM · DATA TRUST</div>
      <h1>Calificaciones tributarias con control desde el origen.</h1>
      <p>Aplicación del mantenedor DJ1948. Controla acceso por roles, ingesta masiva, validación de datos y trazabilidad de auditoría.</p>
      <div class="signals"><span class="signal">Validación de formato</span><span class="signal">Control anti-duplicados</span><span class="signal">Auditoría trazable</span></div>
    </div>
    <div class="login-card"><div class="card">
      <span class="tag">SISTEMA WEB CON BASE DE DATOS</span><h2>Ingresa al entorno</h2>
      <p class="muted">Selecciona un perfil autorizado. Las acciones quedan registradas en la base de datos.</p>
      <div class="role-grid">${Object.keys(profiles).map(role => `
        <button class="role ${role === state.profile ? 'active':''}" data-role="${role}">
          <span class="role-icon">${profiles[role].initials}</span>
          <span><strong>${role}</strong><small>${role === 'Administrador' ? 'Usuarios, operación y auditoría' : role === 'Auditor' ? 'Consulta e informes, sin carga' : 'Carga, validación y consulta'}</small></span>
        </button>`).join('')}        </div>
        <label class="muted" for="password">Contraseña de acceso</label>
        <input id="password" type="password" autocomplete="current-password" style="width:100%;margin:.45rem 0 1rem;padding:.75rem;border:1px solid var(--line);border-radius:8px">
      <button class="primary" id="enter">Acceder al sistema</button>
          <p class="demo-note">Usuarios iniciales: admin · analista · auditor</p>
    </div></div>
  </section>${state.toast ? `<aside class="toast" role="status">${escapeHtml(state.toast)}</aside>` : ''}`;

  document.querySelectorAll('[data-role]').forEach(button => button.onclick = () => {
    state.profile = button.dataset.role;
    state.username = state.profile === 'Administrador' ? 'admin' : state.profile === 'Auditor' ? 'auditor' : 'analista';
    renderLogin();
  });
  document.querySelector('#enter').onclick = async () => {
    try {
      const result = await api('/api/login', {
        method:'POST',
        body:JSON.stringify({username:state.username,password:document.querySelector('#password').value})
      });
      state.profile = result.profile;
      state.username = result.username;
      await loadAuthenticatedData();
      const page = Object.keys(routeByPage).find(candidate => profiles[state.profile].access.includes(candidate));
      setPage(page);
    } catch (error) {
      showToast(error.message);
    }
  };
}

function shell(title, subtitle, body) {
  const config = profiles[state.profile];
  const items = navItems.filter(([id]) => config.access.includes(id));
  app.innerHTML = `<div class="layout">
    <aside class="sidebar">
      <div class="wordmark">NUAM</div>
      <div class="profile"><b>${state.profile}</b><span>sesión autenticada · ${config.initials}</span></div>
      <nav class="nav" aria-label="Navegación principal">${items.map(([id,label]) => `<button data-nav="${id}" class="${state.page === id ? 'active':''}">${label}</button>`).join('')}</nav>
      <button class="logout" id="logout">Salir</button>
    </aside>
    <main class="main">
      <header class="topline"><div><h1>${title}</h1><p>${subtitle}</p></div><span class="tag">${state.profile.toUpperCase()}</span></header>
      ${body}
    </main>
  </div>${state.toast ? `<aside class="toast" role="status">${escapeHtml(state.toast)}</aside>` : ''}`;

  document.querySelectorAll('[data-nav]').forEach(button => button.onclick = () => setPage(button.dataset.nav));
  document.querySelector('#logout').onclick = async () => {
    try {
      await api('/api/logout', { method:'POST', body:'{}' });
    } catch (error) {
      showToast(error.message);
      return;
    }
    state.page = 'login';
    state.selected = null;
    state.dashboard = null;
    state.serverAudit = null;
    state.users = [];
    state.records = [];
    state.progress = 0;
    state.file = '';
    state.fileText = '';
    state.fileRows = null;
    state.validation = null;
    state.isReading = false;
    state.validationRunning = false;
    history.replaceState(null,'',location.pathname);
    render();
  };
}

function dashboard() {
  const metrics = state.dashboard || {declarations:0,batches:0,rejected:0,warnings:0};
  const canUpload = profiles[state.profile].access.includes('carga');
  shell('Resumen operativo','Monitorea el estado del proceso de calificaciones tributarias.',`
    <section class="metrics">
      <article class="metric"><span>Declaraciones almacenadas</span><b>${metrics.declarations}</b><small>Persistencia de datos</small></article>
      <article class="metric"><span>Lotes validados</span><b>${metrics.batches}</b><small>Procesamiento registrado</small></article>
      <article class="metric"><span>Observaciones</span><b>${metrics.warnings}</b><small>Requieren revisión</small></article>
      <article class="metric"><span>Rechazados</span><b>${metrics.rejected}</b><small class="danger">datos de control</small></article>
    </section>
    <section class="grid-2">
      <article class="panel"><h2>Acción rápida</h2><div class="dropzone"><div><strong>${canUpload ? 'Inicia una carga masiva DJ1948' : 'Consulta declaraciones DJ1948'}</strong><p>${canUpload ? 'Accede al flujo de validación de archivos CSV o XLSX.' : 'Revisa declaraciones e informes sin modificar los datos.'}</p><button class="primary" id="goUpload" style="max-width:260px">${canUpload ? 'Ir a carga masiva' : 'Ir al mantenedor'}</button></div></div></article>
      <article class="panel"><h2>Estado operativo</h2><div class="recent">
        <div class="recent-row"><span>Conexión de base de datos<small>Persistencia de datos</small></span><b class="pill ok">● Operativa</b></div>
        <div class="recent-row"><span>Auditoría de eventos<small>Eventos persistidos</small></span><b class="pill ok">● Activa</b></div>
        <div class="recent-row"><span>Registros observados<small>Revisión pendiente</small></span><b class="pill warn">▲ ${metrics.warnings} casos</b></div>
      </div></article>
    </section>`);
  document.querySelector('#goUpload').onclick = () => setPage(canUpload ? 'carga' : 'mantenedor');
}

function parseDelimitedText(text) {
  const delimiter = text.indexOf(';') >= 0 && text.indexOf('\t') < 0 &&
    text.split('\n')[0].split(';').length > text.split('\n')[0].split(',').length ? ';' : ',';
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;

  for (let index = 0; index < text.length; index++) {
    const char = text[index];
    if (char === '"') {
      if (quoted && text[index + 1] === '"') {
        field += '"';
        index++;
      } else {
        quoted = !quoted;
      }
    } else if (char === delimiter && !quoted) {
      row.push(field.trim());
      field = '';
    } else if ((char === '\n' || char === '\r') && !quoted) {
      if (char === '\r' && text[index + 1] === '\n') index++;
      row.push(field.trim());
      if (row.some(value => value !== '')) rows.push(row);
      row = [];
      field = '';
    } else {
      field += char;
    }
  }
  if (quoted) return { error:'El archivo contiene una comilla sin cerrar.', rows:[] };
  row.push(field.trim());
  if (row.some(value => value !== '')) rows.push(row);
  return { rows };
}

function upload() {
  const validation = state.validation;
  shell('Carga masiva DJ1948','Carga, valida y registra declaraciones del archivo seleccionado.',`
    <section class="grid-2">
      <article class="panel"><h2>Nuevo lote de declaraciones</h2>
        <div class="dropzone" id="drop"><div><strong>${escapeHtml(state.file || 'Arrastra un archivo o selecciónalo')}</strong><p>Formatos admitidos: CSV y XLSX · máximo 50 MB</p><input type="file" id="file" accept=".csv,.xlsx" hidden><button class="outline" id="choose">Seleccionar archivo</button></div></div>
        <div class="progress-wrap"><div class="progress-label"><span>${state.progress ? 'Validando estructura y duplicidad…' : 'Sin carga iniciada'}</span><b>${state.progress}%</b></div><div class="progress"><div style="width:${state.progress}%"></div></div></div>
        <div class="upload-actions"><button class="primary" id="validateFile" ${state.file && !state.isReading && !state.validationRunning ? '' : 'disabled'}>${state.isReading ? 'Leyendo archivo…' : state.validationRunning ? 'Validando…' : 'Iniciar validación'}</button><button class="outline" id="template">Descargar plantilla CSV</button></div>
        ${validation ? `<div class="validation ${validation.valid ? 'success-validation':'error-validation'}"><b>${validation.valid ? 'Archivo procesado' : 'Archivo no compatible'}</b><p>${validation.valid ? `${validation.validRows} válidos · ${validation.warnedRows} observados · ${validation.rejectedRows} rechazados` : validation.errors.map(escapeHtml).join('. ')}</p></div>` : ''}
      </article>
      <article class="panel"><h2>Reglas aplicadas</h2><div class="recent">
        <div class="recent-row"><span>1. Estructura del archivo<small>Columnas obligatorias y tipos</small></span><b class="pill ok">Esquema</b></div>
        <div class="recent-row"><span>2. Identificación tributaria<small>Formato de RUT y período</small></span><b class="pill ok">Formato</b></div>
        <div class="recent-row"><span>3. Integridad del lote<small>Hash por RUT + período</small></span><b class="pill ok">Duplicados</b></div>
      </div></article>
    </section>`);

  document.querySelector('#choose').onclick = () => document.querySelector('#file').click();
  document.querySelector('#file').onchange = event => loadFile(event.target.files[0]);
  document.querySelector('#drop').ondragover = event => event.preventDefault();
  document.querySelector('#drop').ondrop = event => {
    event.preventDefault();
    if (event.dataTransfer.files[0]) loadFile(event.dataTransfer.files[0]);
  };
  document.querySelector('#validateFile').onclick = () => runValidation();
  document.querySelector('#template').onclick = async () => {
    downloadFile('plantilla_dj1948.csv','rut,periodo,monto\r\n12.345.670-K,2028,12450000\r\n','text/csv;charset=utf-8');
    try {
      await recordAudit('Plantilla descargada','plantilla_dj1948.csv');
      showToast('Plantilla CSV descargada.');
    } catch (error) {
      showToast(error.message);
    }
  };
}

function loadFile(file) {
  if (!file) return;
  const extension = file.name.split('.').pop().toLowerCase();
  if (!['csv','xlsx'].includes(extension)) {
    showToast('Formato no permitido. Seleccione CSV o XLSX.');
    return;
  }
  if (file.size > 50 * 1024 * 1024) {
    showToast('El archivo supera el límite de 50 MB.');
    return;
  }
  state.file = file.name;
  state.validation = null;
  state.progress = 0;
  state.isReading = true;
  state.validationRunning = false;
  state.fileText = '';
  state.fileRows = null;
  if (extension === 'csv') {
    const reader = new FileReader();
    reader.onload = async event => {
      state.fileText = String(event.target.result);
      state.isReading = false;
      render();
      try { await recordAudit('Archivo seleccionado', `${file.name} · ${(file.size/1024).toFixed(1)} KB`); }
      catch (error) { showToast(error.message); }
    };
    reader.onerror = () => { state.isReading = false; showToast('No fue posible leer el archivo.'); };
    reader.readAsText(file);
  } else {
    if (!window.XLSX) {
      state.isReading = false;
      showToast('No se pudo cargar el lector XLSX. Intente con CSV.');
      state.file = '';
      render();
      return;
    }
    const reader = new FileReader();
    reader.onload = async event => {
      try {
        const workbook = window.XLSX.read(event.target.result, { type:'array' });
        const firstSheet = workbook.Sheets[workbook.SheetNames[0]];
        const rows = window.XLSX.utils.sheet_to_json(firstSheet, { header:1, defval:'' });
        state.fileRows = rows;
      } catch {
        state.validation = { valid:false, validRows:0, warnedRows:0, rejectedRows:0, errors:['El archivo XLSX no pudo ser interpretado'] };
      }
      state.isReading = false;
      render();
      try { await recordAudit('Archivo seleccionado', `${file.name} · ${(file.size/1024).toFixed(1)} KB`); }
      catch (error) { showToast(error.message); }
    };
    reader.onerror = () => { state.isReading = false; showToast('No fue posible leer el archivo XLSX.'); };
    reader.readAsArrayBuffer(file);
  }
  render();
}

function runValidation() {
  if (state.isReading || state.validationRunning) return;
  state.validationRunning = true;
  state.progress = 25;
  render();
  window.setTimeout(async () => {
    try {
      let rows = state.fileRows;
      if (!rows && state.fileText) {
        const parsed = parseDelimitedText(state.fileText);
        if (parsed.error) throw new Error(parsed.error);
        rows = parsed.rows;
      }
      if (!rows) rows = [];
      state.progress = 65;
      render();
      state.validation = await api('/api/validate', {
        method:'POST',
        body:JSON.stringify({filename:state.file,rows})
      });
      await refreshAuthenticatedData();
      state.progress = 100;
      state.validationRunning = false;
      render();
      showToast('Validación y almacenamiento completados.');
    } catch (error) {
      state.validation = {valid:false,validRows:0,warnedRows:0,rejectedRows:0,errors:[error.message]};
      state.validationRunning = false;
      render();
      showToast(error.message);
    }
  }, 80);
}

function displayAmount(record) {
  if (String(record.monto).trim().startsWith('$')) return escapeHtml(record.monto);
  const amount = Number(record.montoNumero);
  return Number.isFinite(amount) ? `$ ${amount.toLocaleString('es-CL')}` : escapeHtml(record.monto);
}

function renderRecordRow(record) {
  return `<tr>
    <td><b>${escapeHtml(record.id)}</b><br><small>${escapeHtml(record.rut)}</small></td>
    <td>${escapeHtml(record.periodo)}</td><td>${displayAmount(record)}</td>
    <td><span class="pill ${statusClass(record.estado)}">${statusIcon(record.estado)} ${escapeHtml(record.estado)}</span></td>
    <td>${escapeHtml(record.codigo)}</td>
    <td><button class="linkbtn" data-detail="${escapeHtml(record.id)}">Ver detalle</button></td>
  </tr>`;
}

function maintainer() {
  const detail = state.selected ? state.records.find(record => record.id === state.selected) : null;
  const tableRows = state.records.length
    ? state.records.map(renderRecordRow).join('')
    : '<tr><td colspan="6" class="empty">No hay declaraciones almacenadas.</td></tr>';
  const periods = [...new Set(state.records.map(record => record.periodo).filter(Boolean))].sort().reverse();

  shell('Mantenedor de declaraciones','Consulta, filtra y revisa el resultado de validación de cada declaración DJ1948.',`
    <section class="panel">
      <div class="filters">
        <input id="rutFilter" placeholder="Buscar RUT o identificador" aria-label="Buscar RUT o identificador">
        <select id="periodFilter" aria-label="Período"><option value="">Todos los períodos</option>${periods.map(period => `<option value="${escapeHtml(period)}">${escapeHtml(period)}</option>`).join('')}</select>
        <select id="statusFilter" aria-label="Estado"><option value="">Todos los estados</option><option>Válido</option><option>Advertencia</option><option>Rechazado</option></select>
        <button class="secondary" id="export">Exportar CSV</button>
      </div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Declaración / RUT</th><th>Período</th><th>Monto</th><th>Estado</th><th>Código</th><th>Acción</th></tr></thead><tbody id="rows">${tableRows}</tbody></table></div>
    </section>
    ${detail ? `<section class="panel detail-panel"><div class="detail-heading"><h2>Detalle ${escapeHtml(detail.id)}</h2><button class="outline" id="closeDetail">Cerrar</button></div>
      <div class="detail">
        <div><small>Contribuyente</small><b>${escapeHtml(detail.rut)}</b></div><div><small>Archivo de origen</small><b>${escapeHtml(detail.lote)}</b></div>
        <div><small>Fecha de carga</small><b>${escapeHtml(detail.fecha)}</b></div><div><small>Resultado de validación</small><b class="pill ${statusClass(detail.estado)}">${statusIcon(detail.estado)} ${escapeHtml(detail.estado)}</b></div>
        <div><small>Código de calificación</small><b>${escapeHtml(detail.codigo)}</b></div><div><small>Observación</small><b>${escapeHtml(detail.error)}</b></div>
      </div><button class="secondary" id="exportPdf">Imprimir reporte</button></section>` : ''}`);

  const filteredRecords = () => {
    const query = document.querySelector('#rutFilter').value.toLowerCase();
    const period = document.querySelector('#periodFilter').value;
    const status = document.querySelector('#statusFilter').value;
    return state.records.filter(record => (record.rut + record.id).toLowerCase().includes(query) &&
      (!period || record.periodo === period) && (!status || record.estado === status));
  };
  const filter = () => {
    const found = filteredRecords();
    document.querySelector('#rows').innerHTML = found.length
      ? found.map(renderRecordRow).join('')
      : '<tr><td colspan="6" class="empty">No hay resultados para los filtros aplicados.</td></tr>';
    bindDetails();
  };

  ['rutFilter','periodFilter','statusFilter'].forEach(id => document.querySelector('#' + id).oninput = filter);
  function bindDetails() {
    document.querySelectorAll('[data-detail]').forEach(button => button.onclick = async () => {
      try {
        const detail = await api(`/api/declarations/${encodeURIComponent(button.dataset.detail)}`);
        state.selected = detail.id;
        render();
      } catch (error) {
        showToast(error.message);
      }
    });
  }
  bindDetails();

  document.querySelector('#export').onclick = async () => {
    const exportRecords = filteredRecords();
    const content = ['id,rut,periodo,monto,estado,codigo,lote,fecha,observacion',
      ...exportRecords.map(record => [record.id,record.rut,record.periodo,record.monto,record.estado,record.codigo,record.lote,record.fecha,record.error].map(escapeCsv).join(','))].join('\n');
    downloadFile('declaraciones_dj1948.csv', content, 'text/csv;charset=utf-8');
    try {
      await recordAudit('Exportación CSV', `${exportRecords.length} declaraciones exportadas`);
      showToast('Exportación CSV generada.');
    } catch (error) {
      showToast(error.message);
    }
  };

  if (detail) {
    document.querySelector('#closeDetail').onclick = () => { state.selected = null; render(); };
    document.querySelector('#exportPdf').onclick = async () => {
      try {
        await recordAudit('Reporte impreso', `Declaración ${detail.id}`);
      } catch (error) {
        showToast(error.message);
        return;
      }
      window.print();
    };
  }
}

function audit() {
  const auditItems = [
    ...(state.serverAudit || []).map(item => ({
      icon:'#2f75b5',
      action:item.action,
      detail:`${item.username || 'Sistema'} · ${item.profile || ''} · ${item.created_at} UTC · ${item.detail}`
    }))
  ];

  shell('Auditoría y trazabilidad','Revisión de acciones, eventos y resultados de controles.',`
    <section class="grid-2">
      <article class="panel"><h2>Eventos recientes</h2><div class="timeline">${auditItems.length ? auditItems.map(item => `
        <div class="event"><i style="background:${item.icon}"></i><div><b>${escapeHtml(item.action)}</b><br><small>${escapeHtml(item.detail)}</small></div></div>`).join('') : '<p class="empty">Todavía no hay eventos registrados.</p>'}</div></article>
      <article class="panel"><h2>Controles de trazabilidad</h2><div class="recent">
        <div class="recent-row"><span>Usuario y perfil registrado</span><b class="pill ok">Activo</b></div>
        <div class="recent-row"><span>Marca de tiempo del evento</span><b class="pill ok">UTC</b></div>
        <div class="recent-row"><span>Resultado y regla aplicada</span><b class="pill ok">Trazable</b></div>
        <div class="recent-row"><span>Origen de datos</span><b class="pill ok">Local</b></div>
      </div></article>
    </section>
    <button class="secondary audit-export" id="exportAudit">Exportar bitácora CSV</button>`);

  document.querySelector('#exportAudit').onclick = async () => {
    const content = ['accion,detalle',
      ...auditItems.map(item => [item.action,item.detail].map(escapeCsv).join(','))].join('\n');
    downloadFile('bitacora_nuam.csv', content, 'text/csv;charset=utf-8');
    try {
      await recordAudit('Bitácora exportada', `${auditItems.length} eventos exportados`);
      state.serverAudit = (await api('/api/audit')).items;
      render();
      showToast('Bitácora exportada.');
    } catch (error) {
      showToast(error.message);
    }
  };
}

function userManagement() {
  const userOptions = ['Administrador','Analista tributario','Auditor'];
  const profileOptions = selected => userOptions.map(profile =>
    `<option value="${profile}" ${profile === selected ? 'selected' : ''}>${profile}</option>`
  ).join('');
  const userRows = state.users.length
    ? state.users.map(user => {
      const isSelf = user.username === state.username;
      const active = Boolean(user.active);
      return `<tr>
        <td><b>${escapeHtml(user.username)}</b>${isSelf ? '<br><small>Sesión actual</small>' : ''}</td>
        <td><select data-profile ${isSelf ? 'disabled' : ''}>${profileOptions(user.profile)}</select></td>
        <td><select data-active ${isSelf ? 'disabled' : ''}>
          <option value="true" ${active ? 'selected' : ''}>Activa</option>
          <option value="false" ${!active ? 'selected' : ''}>Desactivada</option>
        </select></td>
        <td><input data-password type="password" autocomplete="new-password" minlength="12" maxlength="1024" placeholder="Opcional · 12+ caracteres" aria-label="Nueva contraseña para ${escapeHtml(user.username)}"></td>
        <td><button class="secondary" data-save-user="${escapeHtml(user.username)}">Guardar</button></td>
      </tr>`;
    }).join('')
    : '<tr><td colspan="5" class="empty">No hay cuentas de usuario.</td></tr>';

  shell('Gestión de usuarios','Administra cuentas y perfiles. Cada cambio queda registrado en auditoría.',`
    <section class="grid-2">
      <article class="panel">
        <h2>Crear usuario</h2>
        <form class="user-form" id="createUserForm">
          <label>Usuario<input id="newUsername" required minlength="3" maxlength="32" pattern="(?=.*[a-zA-Z0-9])[a-zA-Z0-9._-]{3,32}" autocomplete="off"></label>
          <label>Perfil<select id="newProfile">${profileOptions('Analista tributario')}</select></label>
          <label>Contraseña inicial<input id="newPassword" type="password" required minlength="12" maxlength="1024" autocomplete="new-password"></label>
          <button class="primary" type="submit">Crear cuenta</button>
        </form>
        <p class="muted">Comparte la contraseña inicial por un canal seguro. No se puede consultar después.</p>
      </article>
      <article class="panel">
        <h2>Permisos por perfil</h2>
        <div class="recent">
          <div class="recent-row"><span>Administrador<small>Usuarios, operación y auditoría</small></span><b class="pill ok">Completo</b></div>
          <div class="recent-row"><span>Analista<small>Carga, validación y consulta</small></span><b class="pill warn">Operación</b></div>
          <div class="recent-row"><span>Auditor<small>Consulta e informes, sin carga</small></span><b class="pill">Solo lectura</b></div>
        </div>
        <p class="muted">Desactivar una cuenta bloquea nuevas solicitudes sin borrar su historial.</p>
      </article>
    </section>
    <section class="panel user-list">
      <h2>Cuentas existentes</h2>
      <div class="table-wrap"><table class="data-table">
        <thead><tr><th>Usuario</th><th>Perfil</th><th>Estado</th><th>Restablecer contraseña</th><th></th></tr></thead>
        <tbody>${userRows}</tbody>
      </table></div>
    </section>`);

  document.querySelector('#createUserForm').onsubmit = async event => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await api('/api/users', {
        method:'POST',
        body:JSON.stringify({
          username:document.querySelector('#newUsername').value,
          profile:document.querySelector('#newProfile').value,
          password:document.querySelector('#newPassword').value
        })
      });
      state.users = (await api('/api/users')).items;
      form.reset();
      showToast('Cuenta creada.');
    } catch (error) {
      showToast(error.message);
    }
  };

  document.querySelectorAll('[data-save-user]').forEach(button => {
    button.onclick = async () => {
      const row = button.closest('tr');
      const current = state.users.find(item => item.username === button.dataset.saveUser);
      const password = row.querySelector('[data-password]').value;
      const payload = {};
      const profile = row.querySelector('[data-profile]').value;
      const active = row.querySelector('[data-active]').value === 'true';
      if (profile !== current.profile) payload.profile = profile;
      if (active !== Boolean(current.active)) payload.active = active;
      if (password) payload.password = password;
      if (!Object.keys(payload).length) {
        showToast('No hay cambios para guardar.');
        return;
      }
      try {
        await api(`/api/users/${encodeURIComponent(current.username)}`, {
          method:'PATCH',
          body:JSON.stringify(payload)
        });
        state.users = (await api('/api/users')).items;
        showToast(current.username === state.username
          ? 'Contraseña actualizada.'
          : 'Cambios guardados; el usuario debe iniciar sesión nuevamente.');
      } catch (error) {
        showToast(error.message);
      }
    };
  });
}

function render() {
  if (state.page === 'login') renderLogin();
  else if (state.page === 'dashboard') dashboard();
  else if (state.page === 'carga') upload();
  else if (state.page === 'mantenedor') maintainer();
  else if (state.page === 'auditoria') audit();
  else if (state.page === 'usuarios') userManagement();
}

bootstrap();
