// Newton ATS — Lógica de interfaz web 100% en español

const state = {
  currentView: "dashboard",
  profile: null,
  currentAdapted: null,
  settings: null,
  historyItems: [],
};

// Utilidades DOM
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function uid() {
  return Math.random().toString(36).slice(2, 10);
}

function showLoading(title, sub = "Un momento por favor.") {
  $("#loadingTitle").textContent = title;
  $("#loadingSub").textContent = sub;
  $("#loadingOverlay").classList.add("active");
}

function hideLoading() {
  $("#loadingOverlay").classList.remove("active");
}

function toast(message, type = "ok") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  $("#toastContainer").appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s ease";
    setTimeout(() => el.remove(), 260);
  }, 3600);
}

async function api(url, options = {}) {
  const resp = await fetch(url, options);
  const contentType = resp.headers.get("content-type") || "";
  if (!resp.ok) {
    let detail = "Ocurrió un error al procesar la solicitud.";
    if (contentType.includes("application/json")) {
      const err = await resp.json();
      detail = err.detail || detail;
    }
    throw new Error(detail);
  }
  return contentType.includes("application/json") ? resp.json() : resp;
}

// Navegación
function switchView(viewName) {
  state.currentView = viewName;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
  if (viewName === "dashboard") loadDashboard();
  if (viewName === "profile") loadProfile();
  if (viewName === "history") loadHistory($("#globalSearch").value.trim());
  if (viewName === "settings") loadSettings();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function initNavigation() {
  $$(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  $$("[data-go]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.go));
  });
  $("#btnSidebarSettings").addEventListener("click", () => switchView("settings"));

  let searchTimer = null;
  $("#globalSearch").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      const q = e.target.value.trim();
      if (q && state.currentView !== "history") {
        switchView("history");
      } else if (state.currentView === "history") {
        loadHistory(q);
      }
    }, 260);
  });

  // Pestañas dentro de Adaptar Vacante
  $$(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === target));
      $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
      if (target === "preview" && state.currentAdapted) {
        renderPaperPreview(collectEditedAdaptedContent());
      }
      if (target === "compare" && state.currentAdapted) {
        renderCompareDiff(state.currentAdapted.antes, collectEditedAdaptedContent());
      }
    });
  });
}

// ---------- DASHBOARD ----------
async function loadDashboard() {
  try {
    const [stats, profileRes, settings] = await Promise.all([
      api("/api/dashboard"),
      api("/api/profile"),
      api("/api/settings"),
    ]);
    state.settings = settings;
    state.profile = profileRes.perfil;
    updateTopAndSidebarStatus(profileRes.perfil, settings);

    $("#kpiTotalCvs").textContent = stats.total_cvs;
    $("#kpiAvgAts").textContent = `${stats.promedio_ats}%`;
    $("#kpiBestAts").textContent = `${stats.mejor_ats}%`;
    $("#kpiSkills").textContent = stats.total_habilidades;
    $("#kpiExpHint").textContent = `${stats.total_experiencias} experiencia(s)`;

    const name = profileRes.perfil?.datos_personales?.nombre || "";
    $("#dashboardGreeting").textContent = name
      ? `Hola, ${name.split(" ")[0]} 👋`
      : "Bienvenido a tu centro ATS";

    renderTrendChart(stats.tendencia_ats);
    renderProfileChecklist(profileRes.perfil);
    renderRecentVersions(stats.recientes);

    // Flujo de trabajo
    const hasProfile = Boolean(profileRes.perfil);
    $("#step1State").textContent = hasProfile ? "Listo" : "Pendiente";
    $("#step1Bar").style.width = hasProfile ? "100%" : "12%";

    const hasGemini = Boolean(settings.api_key_configurada);
    $("#step2State").textContent = hasGemini ? "Gemini activo" : "Modo Local";
    $("#step2Bar").style.width = hasGemini ? "100%" : "50%";

    $("#step3State").textContent = `${stats.total_cvs} creado(s)`;
    $("#step3Bar").style.width = stats.total_cvs > 0 ? `${Math.min(100, stats.total_cvs * 25)}%` : "8%";
  } catch (err) {
    toast(err.message, "err");
  }
}

function updateTopAndSidebarStatus(profile, settings) {
  const hasGemini = Boolean(settings?.api_key_configurada);
  const dot = $("#sidebarDot");
  dot.classList.toggle("online", hasGemini);
  $("#sidebarEngineLabel").textContent = hasGemini ? "Gemini Conectado" : "Modo Local Activo";
  $("#sidebarEngineDesc").textContent = hasGemini
    ? `Usando ${settings.modelo_actual} con tu API Key independiente.`
    : "Conecta tu API Key de Gemini para reescritura avanzada sin afectar tu cuenta actual.";
  $("#btnSidebarSettings").textContent = hasGemini ? "Gestionar Gemini →" : "Configurar Gemini →";

  const pill = $("#topEnginePill");
  pill.classList.toggle("gemini", hasGemini);
  pill.textContent = hasGemini ? `Motor: ${settings.modelo_actual}` : "Motor: Local ATS";

  const nombre = (profile?.datos_personales?.nombre || "").trim();
  if (nombre) {
    const initials = nombre
      .split(/\s+/)
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() || "")
      .join("");
    $("#userAvatar").textContent = initials || "CV";
    $("#userChipName").textContent = nombre;
  } else {
    $("#userAvatar").textContent = "CV";
    $("#userChipName").textContent = "Sin perfil cargado";
  }
}

function renderTrendChart(points) {
  const box = $("#trendChartBox");
  if (!points || points.length === 0) {
    box.innerHTML = `
      <div class="empty-state">
        <h3>Aún no hay versiones adaptadas</h3>
        <p>Sube tu currículum y adapta tu primera vacante para visualizar la evolución de tu puntaje ATS aquí.</p>
        <button class="btn btn-primary btn-sm" onclick="switchView('adapt')">Crear primera versión</button>
      </div>`;
    return;
  }

  const w = 620;
  const h = 215;
  const padL = 40;
  const padR = 22;
  const padT = 20;
  const padB = 34;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const coords = points.map((p, i) => {
    const x = points.length === 1 ? padL + innerW / 2 : padL + (i / (points.length - 1)) * innerW;
    const y = padT + (1 - Math.max(0, Math.min(100, p.puntaje)) / 100) * innerH;
    return { ...p, x, y };
  });

  const linePath = coords.map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ");
  const areaPath =
    coords.length > 1
      ? `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(h - padB).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(h - padB).toFixed(1)} Z`
      : "";

  const gridLines = [0, 25, 50, 75, 100]
    .map((val) => {
      const y = padT + (1 - val / 100) * innerH;
      return `
        <line x1="${padL}" y1="${y}" x2="${w - padR}" y2="${y}" stroke="rgba(148,163,184,0.14)" stroke-dasharray="4 4"/>
        <text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#8aa2c8" font-size="10">${val}%</text>`;
    })
    .join("");

  const dots = coords
    .map(
      (c) => `
      <g>
        <circle cx="${c.x}" cy="${c.y}" r="5" fill="#22d3ee" stroke="#061024" stroke-width="2">
          <title>${esc(c.puesto)} (${esc(c.etiqueta)}): ${c.puntaje}%</title>
        </circle>
        <text x="${c.x}" y="${c.y - 10}" text-anchor="middle" fill="#e2e8f0" font-size="10" font-weight="600">${c.puntaje}%</text>
        <text x="${c.x}" y="${h - 10}" text-anchor="middle" fill="#8aa2c8" font-size="9.5">${esc(c.etiqueta.slice(0, 12))}</text>
      </g>`
    )
    .join("");

  box.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%; height:auto; max-height:245px;">
      <defs>
        <linearGradient id="atsLineGrad" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="#22d3ee"/>
          <stop offset="55%" stop-color="#3b82f6"/>
          <stop offset="100%" stop-color="#9b7bff"/>
        </linearGradient>
        <linearGradient id="atsAreaGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="rgba(34,211,238,0.34)"/>
          <stop offset="100%" stop-color="rgba(34,211,238,0.0)"/>
        </linearGradient>
      </defs>
      ${gridLines}
      ${areaPath ? `<path d="${areaPath}" fill="url(#atsAreaGrad)" />` : ""}
      ${coords.length > 1 ? `<path d="${linePath}" fill="none" stroke="url(#atsLineGrad)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>` : ""}
      ${dots}
    </svg>`;
}

function renderProfileChecklist(profile) {
  const dp = profile?.datos_personales || {};
  const totalTasks = (profile?.experiencias || []).reduce((acc, e) => acc + (e.tareas?.length || 0), 0);
  const rows = [
    ["Datos personales", Boolean(dp.nombre && dp.correo), dp.nombre ? "Completado" : "Falta cargar"],
    ["Resumen profesional", Boolean((profile?.resumen || "").trim()), (profile?.resumen || "").trim() ? "Listo" : "Vacío"],
    ["Habilidades técnicas", (profile?.habilidades || []).length > 0, `${(profile?.habilidades || []).length} habilidad(es)`],
    ["Experiencias laborales", (profile?.experiencias || []).length > 0, `${(profile?.experiencias || []).length} empleo(s)`],
    ["Proyectos destacados", (profile?.proyectos || []).length > 0, `${(profile?.proyectos || []).length} proyecto(s)`],
    ["Tareas / logros base", totalTasks > 0, `${totalTasks} línea(s)`],
    ["Educación", (profile?.educacion || []).length > 0, `${(profile?.educacion || []).length} registro(s)`],
  ];
  $("#dashboardProfileChecklist").innerHTML = rows
    .map(
      ([label, ok, text]) => `
      <div class="profile-check-row">
        <span>${label}</span>
        <span class="badge ${ok ? "badge-ok" : "badge-warn"}">${text}</span>
      </div>`
    )
    .join("");
}

function renderRecentVersions(items) {
  const box = $("#recentVersionsBox");
  if (!items || items.length === 0) {
    box.innerHTML = `<div class="empty-state" style="padding:22px 12px;"><p style="margin-bottom:0;">Tus currículums adaptados aparecerán aquí.</p></div>`;
    return;
  }
  box.innerHTML = `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>Puesto</th><th>Empresa</th><th>ATS</th><th>Acción</th></tr>
        </thead>
        <tbody>
          ${items
            .map(
              (v) => `
              <tr>
                <td style="color:#fff; font-weight:600;">${esc(v.titulo_puesto)}</td>
                <td>${esc(v.empresa || "—")}</td>
                <td><span class="badge ${v.puntaje_ats >= 75 ? "badge-ok" : v.puntaje_ats >= 50 ? "badge-info" : "badge-warn"}">${v.puntaje_ats}%</span></td>
                <td><button class="btn btn-ghost btn-sm" onclick="openHistoryRecord('${v.id}')">Abrir</button></td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

// ---------- PERFIL MAESTRO ----------
function initProfileEvents() {
  const dz = $("#cvDropzone");
  const fileInput = $("#cvFileInput");

  dz.addEventListener("click", () => fileInput.click());
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    if (e.dataTransfer.files?.length) handleProfileUpload(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.length) handleProfileUpload(fileInput.files[0]);
    fileInput.value = "";
  });

  $("#btnAddExperience").addEventListener("click", () => {
    addExperienceCard({ id: uid(), empresa: "", puesto: "", fecha_inicio: "", fecha_fin: "", ubicacion: "", tareas: [] });
  });
  $("#btnAddProject").addEventListener("click", () => {
    addProjectCard({ id: uid(), nombre: "", empresa: "", anio: "", logros: [] });
  });
  $("#btnAddSkillCategory").addEventListener("click", () => {
    addSkillCategoryCard({ categoria: "", habilidades: [] });
  });
  $("#btnApplySkillTemplate").addEventListener("click", () => {
    const existingNames = new Set(
      $$("#skillCategoriesContainer .skill-cat-name").map((i) => i.value.trim().toLowerCase())
    );
    const template = [
      "Bases de datos y lenguajes",
      "Herramientas y entornos",
      "Cloud e integración",
      "Competencias clave",
    ];
    let added = 0;
    template.forEach((name) => {
      if (!existingNames.has(name.toLowerCase())) {
        addSkillCategoryCard({ categoria: name, habilidades: [] });
        added++;
      }
    });
    toast(added ? `Se agregaron ${added} categorías técnicas listas para llenar.` : "Las categorías de la plantilla ya existen.");
  });
  $("#btnAddEducation").addEventListener("click", () => {
    addEducationCard({ id: uid(), institucion: "", titulo: "", fecha_inicio: "", fecha_fin: "", detalle: "" });
  });
  $("#btnAddLanguage").addEventListener("click", () => {
    addLanguageCard({ idioma: "", nivel: "" });
  });

  $("#btnSaveProfile").addEventListener("click", saveProfileFromForm);
  $("#btnSaveProfileBottom").addEventListener("click", saveProfileFromForm);
  $("#btnExportMasterPdf").addEventListener("click", () => downloadFile("/api/profile/export/pdf"));
  $("#btnExportMasterDocx").addEventListener("click", () => downloadFile("/api/profile/export/docx"));
}

async function handleProfileUpload(file) {
  const fd = new FormData();
  fd.append("file", file);
  showLoading("Leyendo tu currículum...", `Procesando "${file.name}" y estructurando tus datos`);
  try {
    const res = await api("/api/profile/upload", { method: "POST", body: fd });
    state.profile = res.perfil;
    populateProfileForm(res.perfil);
    const notice = $("#profileExtractNotice");
    notice.style.display = "block";
    notice.className = `notice ${res.usado_gemini ? "success" : "warn"}`;
    notice.textContent = res.nota;
    updateTopAndSidebarStatus(res.perfil, state.settings);
    toast("Currículum procesado correctamente. Ya puedes editar cualquier dato.");
  } catch (err) {
    toast(err.message, "err");
  } finally {
    hideLoading();
  }
}

async function loadProfile() {
  try {
    const res = await api("/api/profile");
    state.profile = res.perfil;
    populateProfileForm(res.perfil);
  } catch (err) {
    toast(err.message, "err");
  }
}

function populateProfileForm(profile) {
  const dp = profile?.datos_personales || {};
  $("#p_nombre").value = dp.nombre || "";
  $("#p_titulo").value = dp.titulo_profesional || "";
  $("#p_correo").value = dp.correo || "";
  $("#p_telefono").value = dp.telefono || "";
  $("#p_ubicacion").value = dp.ubicacion || "";
  $("#p_linkedin").value = dp.linkedin || "";
  $("#p_portafolio").value = dp.portafolio || "";
  $("#p_resumen").value = profile?.resumen || "";
  $("#p_certificaciones").value = (profile?.certificaciones || []).join("\n");

  const origin = profile?.nombre_archivo_origen
    ? `Último archivo procesado: ${profile.nombre_archivo_origen}${profile.updated_at ? ` · Guardado: ${profile.updated_at}` : ""}`
    : "Acepta archivos PDF (.pdf) y Word (.docx).";
  $("#profileOriginInfo").textContent = origin;

  // Habilidades técnicas categorizadas (con compatibilidad con perfiles planos anteriores)
  const catBox = $("#skillCategoriesContainer");
  catBox.innerHTML = "";
  const cats = profile?.habilidades_categorizadas || [];
  if (cats.length > 0) {
    cats.forEach((c) => addSkillCategoryCard(c));
  } else if ((profile?.habilidades || []).length > 0) {
    addSkillCategoryCard({ categoria: "Habilidades técnicas", habilidades: profile.habilidades });
  } else {
    addSkillCategoryCard({ categoria: "Bases de datos y lenguajes", habilidades: [] });
  }

  const expBox = $("#experiencesContainer");
  expBox.innerHTML = "";
  const exps = profile?.experiencias || [];
  if (exps.length === 0) {
    addExperienceCard({ id: uid(), empresa: "", puesto: "", fecha_inicio: "", fecha_fin: "", ubicacion: "", tareas: [] });
  } else {
    exps.forEach((e) => addExperienceCard(e));
  }

  const projBox = $("#projectsContainer");
  projBox.innerHTML = "";
  (profile?.proyectos || []).forEach((p) => addProjectCard(p));

  const eduBox = $("#educationContainer");
  eduBox.innerHTML = "";
  (profile?.educacion || []).forEach((e) => addEducationCard(e));

  const langBox = $("#languagesContainer");
  langBox.innerHTML = "";
  (profile?.idiomas || []).forEach((l) => addLanguageCard(l));
}

function addExperienceCard(exp) {
  const id = exp.id || uid();
  const el = document.createElement("div");
  el.className = "sub-card exp-item";
  el.dataset.id = id;
  el.innerHTML = `
    <div class="sub-card-head">
      <div class="sub-card-title">
        <span>Experiencia laboral</span>
        <span class="badge badge-lock">Puesto/Empresa/Fechas fijos</span>
      </div>
      <button type="button" class="btn btn-danger btn-sm btn-remove-item">Eliminar</button>
    </div>
    <div class="form-grid-3">
      <div class="field">
        <label>Puesto</label>
        <input type="text" class="exp-puesto" value="${esc(exp.puesto)}" placeholder="Ej. Coordinador de Ventas" />
      </div>
      <div class="field">
        <label>Empresa</label>
        <input type="text" class="exp-empresa" value="${esc(exp.empresa)}" placeholder="Ej. Empresa SA de CV" />
      </div>
      <div class="field">
        <label>Ubicación</label>
        <input type="text" class="exp-ubicacion" value="${esc(exp.ubicacion)}" placeholder="Ej. Ciudad de México" />
      </div>
      <div class="field">
        <label>Fecha de inicio</label>
        <input type="text" class="exp-inicio" value="${esc(exp.fecha_inicio)}" placeholder="Ej. Ene 2021" />
      </div>
      <div class="field">
        <label>Fecha de fin</label>
        <input type="text" class="exp-fin" value="${esc(exp.fecha_fin)}" placeholder="Ej. Actualidad" />
      </div>
      <div class="field full">
        <label>Tareas y logros (escribe una tarea por línea)</label>
        <textarea class="exp-tareas" rows="4" placeholder="Gestioné cartera de 120 clientes corporativos...&#10;Automaticé reportes semanales en Excel reduciendo 40% el tiempo...">${esc((exp.tareas || []).join("\n"))}</textarea>
      </div>
    </div>`;
  el.querySelector(".btn-remove-item").addEventListener("click", () => el.remove());
  $("#experiencesContainer").appendChild(el);
}

function addEducationCard(edu) {
  const id = edu.id || uid();
  const el = document.createElement("div");
  el.className = "sub-card edu-item";
  el.dataset.id = id;
  el.innerHTML = `
    <div class="sub-card-head">
      <div class="sub-card-title">Registro académico</div>
      <button type="button" class="btn btn-danger btn-sm btn-remove-item">Eliminar</button>
    </div>
    <div class="form-grid">
      <div class="field full">
        <label>Título o carrera</label>
        <input type="text" class="edu-titulo" value="${esc(edu.titulo)}" placeholder="Ej. Licenciatura en Administración" />
      </div>
      <div class="field full">
        <label>Institución</label>
        <input type="text" class="edu-institucion" value="${esc(edu.institucion)}" placeholder="Ej. UNAM" />
      </div>
      <div class="field">
        <label>Inicio</label>
        <input type="text" class="edu-inicio" value="${esc(edu.fecha_inicio)}" placeholder="2015" />
      </div>
      <div class="field">
        <label>Fin</label>
        <input type="text" class="edu-fin" value="${esc(edu.fecha_fin)}" placeholder="2019" />
      </div>
      <div class="field full">
        <label>Detalle adicional (opcional)</label>
        <input type="text" class="edu-detalle" value="${esc(edu.detalle)}" placeholder="Ej. Titulado / Promedio 9.2" />
      </div>
    </div>`;
  el.querySelector(".btn-remove-item").addEventListener("click", () => el.remove());
  $("#educationContainer").appendChild(el);
}

function addLanguageCard(lang) {
  const el = document.createElement("div");
  el.className = "sub-card lang-item";
  el.innerHTML = `
    <div class="form-grid" style="align-items:end;">
      <div class="field">
        <label>Idioma</label>
        <input type="text" class="lang-idioma" value="${esc(lang.idioma)}" placeholder="Ej. Inglés" />
      </div>
      <div class="field">
        <label>Nivel</label>
        <div style="display:flex; gap:8px;">
          <input type="text" class="lang-nivel" value="${esc(lang.nivel)}" placeholder="Ej. Avanzado C1" />
          <button type="button" class="btn btn-danger btn-sm btn-remove-item">×</button>
        </div>
      </div>
    </div>`;
  el.querySelector(".btn-remove-item").addEventListener("click", () => el.remove());
  $("#languagesContainer").appendChild(el);
}

function addSkillCategoryCard(cat, targetSelector = "#skillCategoriesContainer") {
  const el = document.createElement("div");
  el.className = "sub-card skill-cat-item";
  el.innerHTML = `
    <div class="form-grid" style="align-items:start;">
      <div class="field">
        <label>Categoría</label>
        <input type="text" class="skill-cat-name" value="${esc(cat.categoria)}" placeholder="Ej. Bases de datos y lenguajes" />
      </div>
      <div class="field">
        <label style="display:flex; justify-content:space-between; align-items:center;">
          <span>Habilidades (separadas por coma o ·)</span>
          <button type="button" class="btn btn-danger btn-sm btn-remove-item" style="padding:2px 8px;">Quitar</button>
        </label>
        <input type="text" class="skill-cat-items" value="${esc((cat.habilidades || []).join(" · "))}" placeholder="PL/SQL · SQL · Optimización de consultas · Python" />
      </div>
    </div>`;
  el.querySelector(".btn-remove-item").addEventListener("click", () => el.remove());
  $(targetSelector).appendChild(el);
}

function addProjectCard(proj) {
  const id = proj.id || uid();
  const el = document.createElement("div");
  el.className = "sub-card proj-item";
  el.dataset.id = id;
  el.innerHTML = `
    <div class="sub-card-head">
      <div class="sub-card-title">
        <span>Proyecto destacado</span>
        <span class="badge badge-lock">Nombre/Contexto/Año fijos</span>
      </div>
      <button type="button" class="btn btn-danger btn-sm btn-remove-item">Eliminar</button>
    </div>
    <div class="form-grid-3">
      <div class="field">
        <label>Nombre del proyecto</label>
        <input type="text" class="proj-nombre" value="${esc(proj.nombre)}" placeholder="Ej. Migración de base de datos a OCI" />
      </div>
      <div class="field">
        <label>Empresa o contexto</label>
        <input type="text" class="proj-empresa" value="${esc(proj.empresa)}" placeholder="Ej. Empresa SA" />
      </div>
      <div class="field">
        <label>Año</label>
        <input type="text" class="proj-anio" value="${esc(proj.anio)}" placeholder="Ej. 2025" />
      </div>
      <div class="field full">
        <label>Logros y resultados (uno por línea)</label>
        <textarea class="proj-logros" rows="3" placeholder="Migración de esquema OLTP de 4 TB a OCI con Data Pump...&#10;Resultado: corte de 30 minutos y cero pérdida de datos.">${esc((proj.logros || []).join("\n"))}</textarea>
      </div>
    </div>`;
  el.querySelector(".btn-remove-item").addEventListener("click", () => el.remove());
  $("#projectsContainer").appendChild(el);
}

function parseListField(text) {
  return text
    .split(/[\n,;·•]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function collectSkillCategories(selector) {
  return $$(`${selector} .skill-cat-item`)
    .map((el) => ({
      categoria: el.querySelector(".skill-cat-name").value.trim(),
      habilidades: parseListField(el.querySelector(".skill-cat-items").value),
    }))
    .filter((c) => c.categoria || c.habilidades.length);
}

function flattenSkillCategories(cats) {
  const seen = new Set();
  const out = [];
  (cats || []).forEach((c) => {
    (c.habilidades || []).forEach((s) => {
      const k = s.toLowerCase();
      if (!seen.has(k)) {
        seen.add(k);
        out.push(s);
      }
    });
  });
  return out;
}

function collectProfileForm() {
  const experiencias = $$("#experiencesContainer .exp-item")
    .map((el) => ({
      id: el.dataset.id || uid(),
      puesto: el.querySelector(".exp-puesto").value.trim(),
      empresa: el.querySelector(".exp-empresa").value.trim(),
      ubicacion: el.querySelector(".exp-ubicacion").value.trim(),
      fecha_inicio: el.querySelector(".exp-inicio").value.trim(),
      fecha_fin: el.querySelector(".exp-fin").value.trim(),
      tareas: el
        .querySelector(".exp-tareas")
        .value.split("\n")
        .map((t) => t.replace(/^[•\-*\s]+/, "").trim())
        .filter(Boolean),
    }))
    .filter((e) => e.puesto || e.empresa || e.tareas.length);

  const proyectos = $$("#projectsContainer .proj-item")
    .map((el) => ({
      id: el.dataset.id || uid(),
      nombre: el.querySelector(".proj-nombre").value.trim(),
      empresa: el.querySelector(".proj-empresa").value.trim(),
      anio: el.querySelector(".proj-anio").value.trim(),
      logros: el
        .querySelector(".proj-logros")
        .value.split("\n")
        .map((t) => t.replace(/^[•·\-*\s]+/, "").trim())
        .filter(Boolean),
    }))
    .filter((p) => p.nombre || p.logros.length);

  const habilidades_categorizadas = collectSkillCategories("#skillCategoriesContainer");
  const habilidades = flattenSkillCategories(habilidades_categorizadas);

  const educacion = $$("#educationContainer .edu-item")
    .map((el) => ({
      id: el.dataset.id || uid(),
      titulo: el.querySelector(".edu-titulo").value.trim(),
      institucion: el.querySelector(".edu-institucion").value.trim(),
      fecha_inicio: el.querySelector(".edu-inicio").value.trim(),
      fecha_fin: el.querySelector(".edu-fin").value.trim(),
      detalle: el.querySelector(".edu-detalle").value.trim(),
    }))
    .filter((e) => e.titulo || e.institucion);

  const idiomas = $$("#languagesContainer .lang-item")
    .map((el) => ({
      idioma: el.querySelector(".lang-idioma").value.trim(),
      nivel: el.querySelector(".lang-nivel").value.trim(),
    }))
    .filter((l) => l.idioma);

  return {
    datos_personales: {
      nombre: $("#p_nombre").value.trim(),
      titulo_profesional: $("#p_titulo").value.trim(),
      correo: $("#p_correo").value.trim(),
      telefono: $("#p_telefono").value.trim(),
      ubicacion: $("#p_ubicacion").value.trim(),
      linkedin: $("#p_linkedin").value.trim(),
      portafolio: $("#p_portafolio").value.trim(),
    },
    resumen: $("#p_resumen").value.trim(),
    experiencias,
    proyectos,
    educacion,
    habilidades,
    habilidades_categorizadas,
    certificaciones: $("#p_certificaciones")
      .value.split("\n")
      .map((s) => s.trim())
      .filter(Boolean),
    idiomas,
    texto_original: state.profile?.texto_original || "",
    nombre_archivo_origen: state.profile?.nombre_archivo_origen || "",
  };
}

async function saveProfileFromForm() {
  const payload = collectProfileForm();
  try {
    const res = await api("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.profile = res.perfil;
    updateTopAndSidebarStatus(res.perfil, state.settings);
    toast(res.mensaje);
  } catch (err) {
    toast(err.message, "err");
  }
}

// ---------- ADAPTAR VACANTE ----------
function initAdaptEvents() {
  $("#jobFileInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    showLoading("Leyendo archivo de vacante...", file.name);
    try {
      const res = await api("/api/job/extract-text", { method: "POST", body: fd });
      $("#j_descripcion").value = res.texto;
      toast(`Texto extraído de "${file.name}".`);
    } catch (err) {
      toast(err.message, "err");
    } finally {
      hideLoading();
      e.target.value = "";
    }
  });

  $("#btnRunAdapt").addEventListener("click", runAdaptCV);
  $("#btnSaveAdapted").addEventListener("click", saveAdaptedChanges);
  $("#btnDownloadPdf").addEventListener("click", () => {
    if (!state.currentAdapted) return;
    downloadFile(`/api/history/${state.currentAdapted.id}/export/pdf`);
  });
  $("#btnDownloadDocx").addEventListener("click", () => {
    if (!state.currentAdapted) return;
    downloadFile(`/api/history/${state.currentAdapted.id}/export/docx`);
  });
  $("#btnNewBlankAdapt").addEventListener("click", () => {
    state.currentAdapted = null;
    $("#j_titulo").value = "";
    $("#j_empresa").value = "";
    $("#j_descripcion").value = "";
    $("#adaptResultSection").style.display = "none";
    $("#btnNewBlankAdapt").style.display = "none";
  });
}

async function runAdaptCV() {
  const titulo_puesto = $("#j_titulo").value.trim();
  const empresa = $("#j_empresa").value.trim();
  const descripcion = $("#j_descripcion").value.trim();
  if (!titulo_puesto || !descripcion) {
    toast("Ingresa al menos el título del puesto y la descripción de la vacante.", "err");
    return;
  }

  showLoading(
    "Adaptando tu currículum en formato ATS...",
    "Alineando tareas, resumen y habilidades sin modificar tus datos fijos."
  );
  try {
    const res = await api("/api/adapt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titulo_puesto, empresa, descripcion }),
    });
    renderAdaptedRecord(res.registro);
    toast(res.mensaje);
  } catch (err) {
    toast(err.message, "err");
  } finally {
    hideLoading();
  }
}

function renderAdaptedRecord(record) {
  state.currentAdapted = record;
  $("#j_titulo").value = record.titulo_puesto || "";
  $("#j_empresa").value = record.empresa || "";
  $("#j_descripcion").value = record.descripcion_puesto || "";
  $("#adaptResultSection").style.display = "block";
  $("#btnNewBlankAdapt").style.display = "inline-flex";

  const an = record.analisis || {};
  const motorNotice = $("#resultMotorNotice");
  motorNotice.className = `notice ${an.usado_gemini ? "success" : "warn"}`;
  motorNotice.textContent = an.nota_motor || "Versión ATS generada y guardada en tu historial.";

  $("#resultJobLabel").textContent = record.empresa
    ? `${record.titulo_puesto} · ${record.empresa}`
    : record.titulo_puesto;
  const engBadge = $("#resultEngineBadge");
  engBadge.className = `badge ${an.usado_gemini ? "badge-ok" : "badge-info"}`;
  engBadge.textContent = an.usado_gemini ? "Adaptado con Gemini" : "Optimización Local";

  renderDonutAndBreakdown(an);

  // Palabras clave
  const found = an.palabras_encontradas || [];
  const missing = an.palabras_faltantes || [];
  $("#foundCount").textContent = found.length;
  $("#missingCount").textContent = missing.length;
  $("#foundKeywords").innerHTML = found.length
    ? found.map((k) => `<span class="chip chip-ok">✓ ${esc(k)}</span>`).join("")
    : `<span class="hint-line">No se detectaron coincidencias todavía.</span>`;
  $("#missingKeywords").innerHTML = missing.length
    ? missing.map((k) => `<span class="chip chip-miss">+ ${esc(k)}</span>`).join("")
    : `<span class="chip chip-ok">Excelente: cubriste todas las palabras clave principales.</span>`;

  // Cambios y sugerencias
  $("#changesList").innerHTML = (an.resumen_cambios || [])
    .map((c) => `<li>${esc(c)}</li>`)
    .join("");
  $("#tipsList").innerHTML = (an.sugerencias || [])
    .map((s) => `<li>${esc(s)}</li>`)
    .join("");

  // Editor editable
  const content = record.contenido || {};
  $("#ed_resumen").value = content.resumen || "";

  // Habilidades categorizadas en editor
  const edCatBox = $("#ed_skill_categories");
  edCatBox.innerHTML = "";
  const edCats = content.habilidades_categorizadas || [];
  if (edCats.length > 0) {
    edCats.forEach((c) => addSkillCategoryCard(c, "#ed_skill_categories"));
  } else {
    addSkillCategoryCard({ categoria: "Habilidades técnicas", habilidades: content.habilidades || [] }, "#ed_skill_categories");
  }

  const expBox = $("#ed_experiences");
  expBox.innerHTML = "";
  (content.experiencias || []).forEach((exp) => {
    const el = document.createElement("div");
    el.className = "sub-card ed-exp-item";
    el.dataset.id = exp.id || uid();
    const dates = [exp.fecha_inicio, exp.fecha_fin].filter(Boolean).join(" – ");
    el.innerHTML = `
      <div class="sub-card-head">
        <div class="sub-card-title">
          <span>${esc(exp.puesto || "Puesto")} — ${esc(exp.empresa || "Empresa")}</span>
          <span class="badge badge-lock">🔒 ${esc(dates || "Fecha fija")}</span>
        </div>
      </div>
      <div class="field">
        <label>Tareas y logros adaptados (una línea por viñeta)</label>
        <textarea class="ed-exp-tareas" rows="4">${esc((exp.tareas || []).join("\n"))}</textarea>
      </div>`;
    expBox.appendChild(el);
  });

  // Proyectos destacados en editor
  const projWrap = $("#ed_projects_wrap");
  const projBox = $("#ed_projects");
  projBox.innerHTML = "";
  const projs = content.proyectos || [];
  if (projs.length > 0) {
    projWrap.style.display = "block";
    projs.forEach((p) => {
      const el = document.createElement("div");
      el.className = "sub-card ed-proj-item";
      el.dataset.id = p.id || uid();
      const meta = [p.empresa, p.anio].filter(Boolean).join(" · ");
      el.innerHTML = `
        <div class="sub-card-head">
          <div class="sub-card-title">
            <span>${esc(p.nombre || "Proyecto")}</span>
            <span class="badge badge-lock">🔒 ${esc(meta || "Datos fijos")}</span>
          </div>
        </div>
        <div class="field">
          <label>Logros y resultados (uno por línea)</label>
          <textarea class="ed-proj-logros" rows="3">${esc((p.logros || []).join("\n"))}</textarea>
        </div>`;
      projBox.appendChild(el);
    });
  } else {
    projWrap.style.display = "none";
  }

  renderCompareDiff(record.antes, content);
  renderPaperPreview(content);

  // Activar pestaña editar
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "edit"));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-edit"));
  $("#adaptResultSection").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderDonutAndBreakdown(an) {
  const total = Math.max(0, Math.min(100, an.puntaje_total || 0));
  const r = 56;
  const c = 2 * Math.PI * r;
  const dash = (total / 100) * c;

  $("#atsDonutBox").innerHTML = `
    <svg width="146" height="146" viewBox="0 0 146 146">
      <defs>
        <linearGradient id="donutGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#22d3ee"/>
          <stop offset="55%" stop-color="#3b82f6"/>
          <stop offset="100%" stop-color="#a78bfa"/>
        </linearGradient>
      </defs>
      <circle cx="73" cy="73" r="${r}" fill="none" stroke="rgba(30,58,120,0.45)" stroke-width="14"/>
      <circle cx="73" cy="73" r="${r}" fill="none" stroke="url(#donutGrad)" stroke-width="14"
        stroke-linecap="round" stroke-dasharray="${dash.toFixed(1)} ${c.toFixed(1)}"
        transform="rotate(-90 73 73)"/>
      <text x="73" y="70" text-anchor="middle" fill="#fff" font-size="28" font-weight="700">${total}%</text>
      <text x="73" y="90" text-anchor="middle" fill="#8aa2c8" font-size="11">Puntaje ATS</text>
    </svg>`;

  const legend = [
    ["Palabras Clave", an.puntaje_palabras_clave || 0, "#22d3ee"],
    ["Resumen", an.puntaje_resumen || 0, "#3b82f6"],
    ["Experiencia", an.puntaje_experiencia || 0, "#a78bfa"],
    ["Formato ATS", an.puntaje_formato || 0, "#34d399"],
  ];

  $("#atsLegendBox").innerHTML = legend
    .map(
      ([label, val, color]) => `
      <div class="legend-item">
        <span class="legend-left"><span class="legend-dot" style="background:${color};"></span>${label}</span>
        <strong style="color:#fff;">${val}%</strong>
      </div>`
    )
    .join("");

  $("#atsBarsBox").innerHTML = [
    ["Cobertura de palabras clave", an.puntaje_palabras_clave || 0, "fill-cyan"],
    ["Alineación del resumen profesional", an.puntaje_resumen || 0, "fill-blue"],
    ["Impacto y relevancia de experiencia", an.puntaje_experiencia || 0, "fill-purple"],
    ["Estructura compatible con ATS", an.puntaje_formato || 0, "fill-emerald"],
  ]
    .map(
      ([label, val, cls]) => `
      <div>
        <div class="progress-row-head"><span>${label}</span><span>${val}%</span></div>
        <div class="progress-track"><div class="progress-fill ${cls}" style="width:${val}%"></div></div>
      </div>`
    )
    .join("");
}

function collectEditedAdaptedContent() {
  const base = JSON.parse(JSON.stringify(state.currentAdapted.contenido || {}));
  base.resumen = $("#ed_resumen").value.trim();
  const cats = collectSkillCategories("#ed_skill_categories");
  base.habilidades_categorizadas = cats;
  base.habilidades = flattenSkillCategories(cats);

  const mapTasks = {};
  $$("#ed_experiences .ed-exp-item").forEach((el) => {
    mapTasks[el.dataset.id] = el
      .querySelector(".ed-exp-tareas")
      .value.split("\n")
      .map((t) => t.replace(/^[•·\-*\s]+/, "").trim())
      .filter(Boolean);
  });

  (base.experiencias || []).forEach((exp) => {
    if (mapTasks[exp.id] !== undefined) {
      exp.tareas = mapTasks[exp.id];
    }
  });

  const mapLogros = {};
  $$("#ed_projects .ed-proj-item").forEach((el) => {
    mapLogros[el.dataset.id] = el
      .querySelector(".ed-proj-logros")
      .value.split("\n")
      .map((t) => t.replace(/^[•·\-*\s]+/, "").trim())
      .filter(Boolean);
  });

  (base.proyectos || []).forEach((proj) => {
    if (mapLogros[proj.id] !== undefined) {
      proj.logros = mapLogros[proj.id];
    }
  });
  return base;
}

async function saveAdaptedChanges() {
  if (!state.currentAdapted) return;
  const payload = {
    titulo_puesto: $("#j_titulo").value.trim() || state.currentAdapted.titulo_puesto,
    empresa: $("#j_empresa").value.trim(),
    descripcion_puesto: $("#j_descripcion").value.trim() || state.currentAdapted.descripcion_puesto,
    contenido: collectEditedAdaptedContent(),
  };
  try {
    const res = await api(`/api/history/${state.currentAdapted.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    renderAdaptedRecord(res.registro);
    toast(res.mensaje);
  } catch (err) {
    toast(err.message, "err");
  }
}

function renderCompareDiff(before, after) {
  const b = before || {};
  const a = after || {};
  let html = `
    <div class="diff-grid mb-16">
      <div class="diff-box">
        <h4>Resumen Anterior (Perfil Maestro)</h4>
        <p>${esc(b.resumen || "Sin resumen previo.")}</p>
      </div>
      <div class="diff-box after">
        <h4>Resumen Adaptado (ATS)</h4>
        <p>${esc(a.resumen || "Sin resumen.")}</p>
      </div>
    </div>`;

  const afterExps = a.experiencias || [];
  const beforeMap = {};
  (b.experiencias || []).forEach((e) => { beforeMap[e.id] = e; });

  afterExps.forEach((exp) => {
    const bExp = beforeMap[exp.id] || { tareas: [] };
    html += `
      <div class="card-title mb-12" style="font-size:0.94rem;">${esc(exp.puesto)} — ${esc(exp.empresa)}</div>
      <div class="diff-grid mb-16">
        <div class="diff-box">
          <h4>Tareas Anteriores</h4>
          <ul>${(bExp.tareas || []).map((t) => `<li>${esc(t)}</li>`).join("") || "<li>Sin tareas.</li>"}</ul>
        </div>
        <div class="diff-box after">
          <h4>Tareas Adaptadas</h4>
          <ul>${(exp.tareas || []).map((t) => `<li>${esc(t)}</li>`).join("") || "<li>Sin tareas.</li>"}</ul>
        </div>
      </div>`;
  });

  const formatSkillsBlock = (obj) => {
    const cats = obj?.habilidades_categorizadas || [];
    if (cats.length) {
      return cats
        .map((c) => `<div><strong>${esc(c.categoria)}:</strong> ${esc((c.habilidades || []).join(" · "))}</div>`)
        .join("");
    }
    return `<p>${esc((obj?.habilidades || []).join(" · ") || "—")}</p>`;
  };

  if ((a.proyectos || []).length || (b.proyectos || []).length) {
    const bProjMap = {};
    (b.proyectos || []).forEach((p) => { bProjMap[p.id] = p; });
    (a.proyectos || []).forEach((p) => {
      const bp = bProjMap[p.id] || { logros: [] };
      html += `
        <div class="card-title mb-12" style="font-size:0.94rem;">Proyecto: ${esc(p.nombre)}</div>
        <div class="diff-grid mb-16">
          <div class="diff-box">
            <h4>Logros Anteriores</h4>
            <ul>${(bp.logros || []).map((l) => `<li>${esc(l)}</li>`).join("") || "<li>Sin logros previos.</li>"}</ul>
          </div>
          <div class="diff-box after">
            <h4>Logros Adaptados</h4>
            <ul>${(p.logros || []).map((l) => `<li>${esc(l)}</li>`).join("") || "<li>Sin logros.</li>"}</ul>
          </div>
        </div>`;
    });
  }

  html += `
    <div class="diff-grid">
      <div class="diff-box">
        <h4>Habilidades Técnicas Anteriores</h4>
        ${formatSkillsBlock(b)}
      </div>
      <div class="diff-box after">
        <h4>Habilidades Técnicas Priorizadas</h4>
        ${formatSkillsBlock(a)}
      </div>
    </div>`;

  $("#compareContent").innerHTML = html;
}

function renderPaperPreview(content) {
  const dp = content?.datos_personales || {};
  const contact = [dp.ubicacion, dp.telefono, dp.correo, dp.linkedin, dp.portafolio].filter(Boolean).join("  |  ");
  let html = `
    <h1>${esc((dp.nombre || "CURRÍCULUM VITAE").toUpperCase())}</h1>
    ${dp.titulo_profesional ? `<div class="paper-role">${esc(dp.titulo_profesional)}</div>` : ""}
    <div class="paper-contact">${esc(contact)}</div>`;

  if (content.resumen) {
    html += `<h2>Resumen Profesional</h2><p style="font-size:0.91rem;">${esc(content.resumen)}</p>`;
  }

  const cats = content.habilidades_categorizadas || [];
  if (cats.length) {
    html += `<h2>Habilidades Técnicas</h2>`;
    cats.forEach((c) => {
      if ((c.habilidades || []).length) {
        html += `<div class="paper-skill-row"><strong>${esc(c.categoria)}:</strong> ${esc(c.habilidades.join(" · "))}</div>`;
      }
    });
  } else if ((content.habilidades || []).length) {
    html += `<h2>Habilidades Técnicas</h2><p style="font-size:0.91rem;">${esc(content.habilidades.join(" · "))}</p>`;
  }

  if ((content.experiencias || []).length) {
    html += `<h2>Experiencia Profesional</h2>`;
    content.experiencias.forEach((e) => {
      const dates = [e.fecha_inicio, e.fecha_fin].filter(Boolean).join(" – ");
      const empLoc = [e.empresa, e.ubicacion].filter(Boolean).join(" — ");
      const meta = [empLoc, dates].filter(Boolean).join("  |  ");
      html += `<div class="exp-head">${esc(e.puesto || e.empresa || "")}</div>`;
      if (meta) html += `<div class="exp-meta">${esc(meta)}</div>`;
      if ((e.tareas || []).length) {
        html += `<ul>${e.tareas.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`;
      }
    });
  }

  if ((content.proyectos || []).length) {
    html += `<h2>Proyectos Destacados</h2>`;
    content.proyectos.forEach((p) => {
      const head = [p.nombre, p.empresa, p.anio].filter(Boolean).join("  |  ");
      html += `<div class="exp-head">${esc(head)}</div>`;
      if ((p.logros || []).length) {
        html += `<ul>${p.logros.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`;
      }
    });
  }

  if ((content.educacion || []).length) {
    html += `<h2>Educación</h2>`;
    content.educacion.forEach((ed) => {
      const dates = [ed.fecha_inicio, ed.fecha_fin].filter(Boolean).join(" – ");
      const meta = [ed.institucion, dates, ed.detalle].filter(Boolean).join("  |  ");
      html += `<div class="exp-head">${esc(ed.titulo || ed.institucion || "")}</div>`;
      if (meta) html += `<div class="exp-meta">${esc(meta)}</div>`;
    });
  }
  if ((content.certificaciones || []).length) {
    html += `<h2>Certificaciones</h2><ul>${content.certificaciones.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`;
  }
  if ((content.idiomas || []).length) {
    html += `<h2>Idiomas</h2><ul>${content.idiomas
      .map((i) => (i.nivel ? `<li><strong>${esc(i.idioma)}:</strong> ${esc(i.nivel)}</li>` : `<li>${esc(i.idioma)}</li>`))
      .join("")}</ul>`;
  }
  $("#atsPaperPreview").innerHTML = html;
}

// ---------- HISTORIAL ----------
async function loadHistory(query = "") {
  try {
    const url = query ? `/api/history?q=${encodeURIComponent(query)}` : "/api/history";
    const res = await api(url);
    state.historyItems = res.items || [];
    const box = $("#historyTableBox");
    if (!state.historyItems.length) {
      box.innerHTML = `
        <div class="empty-state">
          <h3>No hay currículums en el historial</h3>
          <p>${query ? "Ninguna versión coincide con tu búsqueda." : "Cuando adaptes tu currículum a una vacante, quedará guardado aquí para revisarlo o volver a descargarlo."}</p>
          <button class="btn btn-primary btn-sm" onclick="switchView('adapt')">Adaptar una vacante</button>
        </div>`;
      return;
    }

    box.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Puesto</th>
            <th>Empresa</th>
            <th>Puntaje ATS</th>
            <th>Palabras Clave</th>
            <th>Motor</th>
            <th>Fecha</th>
            <th>Acciones</th>
          </tr>
        </thead>
        <tbody>
          ${state.historyItems
            .map(
              (v) => `
              <tr>
                <td style="color:#fff; font-weight:600;">${esc(v.titulo_puesto)}</td>
                <td>${esc(v.empresa || "—")}</td>
                <td><span class="badge ${v.puntaje_ats >= 75 ? "badge-ok" : v.puntaje_ats >= 50 ? "badge-info" : "badge-warn"}">${v.puntaje_ats}%</span></td>
                <td>${v.palabras_encontradas_total} / ${v.palabras_objetivo_total}</td>
                <td><span class="badge ${v.usado_gemini ? "badge-purple" : "badge-info"}">${v.usado_gemini ? "Gemini" : "Local"}</span></td>
                <td>${esc(v.updated_at.slice(0, 16))}</td>
                <td>
                  <div class="td-actions">
                    <button class="btn btn-primary btn-sm" onclick="openHistoryRecord('${v.id}')">Ver / Editar</button>
                    <button class="btn btn-emerald btn-sm" onclick="downloadFile('/api/history/${v.id}/export/pdf')">PDF</button>
                    <button class="btn btn-violet btn-sm" onclick="downloadFile('/api/history/${v.id}/export/docx')">Word</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteHistoryRecord('${v.id}')">Borrar</button>
                  </div>
                </td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  } catch (err) {
    toast(err.message, "err");
  }
}

window.openHistoryRecord = async function (recordId) {
  showLoading("Abriendo versión guardada...");
  try {
    const res = await api(`/api/history/${recordId}`);
    switchView("adapt");
    renderAdaptedRecord(res.registro);
  } catch (err) {
    toast(err.message, "err");
  } finally {
    hideLoading();
  }
};

window.deleteHistoryRecord = async function (recordId) {
  if (!confirm("¿Deseas eliminar esta versión del historial? Esta acción no se puede deshacer.")) return;
  try {
    await api(`/api/history/${recordId}`, { method: "DELETE" });
    if (state.currentAdapted?.id === recordId) {
      state.currentAdapted = null;
      $("#adaptResultSection").style.display = "none";
    }
    toast("Versión eliminada del historial.");
    loadHistory($("#globalSearch").value.trim());
  } catch (err) {
    toast(err.message, "err");
  }
};

window.downloadFile = function (url) {
  const link = document.createElement("a");
  link.href = url;
  link.download = "";
  document.body.appendChild(link);
  link.click();
  link.remove();
};

// ---------- CONFIGURACIÓN ----------
function initSettingsEvents() {
  $("#btnSaveSettings").addEventListener("click", async () => {
    const keyInput = $("#cfg_api_key").value.trim();
    const model = $("#cfg_model").value;
    try {
      const res = await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          gemini_api_key: keyInput || null,
          gemini_model: model,
        }),
      });
      state.settings = res.configuracion;
      $("#cfg_api_key").value = "";
      renderSettings(res.configuracion);
      updateTopAndSidebarStatus(state.profile, res.configuracion);
      toast(res.mensaje);
    } catch (err) {
      toast(err.message, "err");
    }
  });

  $("#btnClearKey").addEventListener("click", async () => {
    if (!confirm("¿Seguro que deseas borrar la API Key guardada en tu computadora?")) return;
    try {
      const res = await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clear_api_key: true }),
      });
      state.settings = res.configuracion;
      renderSettings(res.configuracion);
      updateTopAndSidebarStatus(state.profile, res.configuracion);
      $("#testGeminiResult").style.display = "none";
      toast("API Key eliminada. La app funcionará en modo local.");
    } catch (err) {
      toast(err.message, "err");
    }
  });

  $("#btnDetectModels").addEventListener("click", async () => {
    const box = $("#testGeminiResult");
    box.style.display = "block";
    box.className = "notice mt-16";
    box.textContent = "Consultando modelos compatibles para tu API Key...";
    try {
      const res = await api("/api/settings/models");
      const sel = $("#cfg_model");
      const prev = sel.value;
      sel.innerHTML = (res.modelos || [])
        .map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`)
        .join("");
      if (prev && res.modelos.some((m) => m.id === prev)) {
        sel.value = prev;
      }
      box.className = "notice success mt-16";
      box.textContent = `Se detectaron ${res.total} modelos de texto habilitados para tu clave. Elige uno y presiona "Guardar Configuración" y luego "Probar Conexión".`;
    } catch (err) {
      box.className = "notice warn mt-16";
      box.textContent = err.message;
    }
  });

  $("#btnTestGemini").addEventListener("click", async () => {
    const box = $("#testGeminiResult");
    box.style.display = "block";
    box.className = "notice mt-16";
    box.textContent = "Probando conexión con Google Gemini API...";
    try {
      const res = await api("/api/settings/test-gemini", { method: "POST" });
      box.className = "notice success mt-16";
      box.textContent = res.mensaje;
    } catch (err) {
      box.className = "notice warn mt-16";
      box.textContent = err.message;
    }
  });
}

async function loadSettings() {
  try {
    const [res, db] = await Promise.all([api("/api/settings"), api("/api/db-status")]);
    state.settings = res;
    renderSettings(res);
    renderDbStatus(db);
  } catch (err) {
    toast(err.message, "err");
  }
}

function renderDbStatus(db) {
  const badge = $("#dbStatusBadge");
  const details = $("#dbStatusDetails");
  if (!badge || !details) return;
  const ok = Boolean(db?.conectado);
  badge.className = `badge ${ok ? "badge-ok" : "badge-warn"}`;
  badge.textContent = ok ? "Conectado" : "Sin conexión";
  details.innerHTML = [
    ["Motor", db?.motor || "Oracle Database 19c"],
    ["Host / Puerto", `${db?.host || "localhost"}:${db?.puerto || 1521}`],
    ["Instancia (PDB)", db?.instancia || "ORCLPDB1"],
    ["Usuario", db?.usuario || "NEWTON_ATS"],
    ["Perfiles / Versiones CV", ok ? `${db.perfiles} perfil · ${db.versiones_cv} versión(es)` : (db?.error || "Error")],
  ]
    .map(
      ([k, v]) => `<div class="profile-check-row"><span>${esc(k)}</span><strong style="color:#fff;">${esc(v)}</strong></div>`
    )
    .join("");
}

function renderSettings(cfg) {
  const sel = $("#cfg_model");
  sel.innerHTML = (cfg.modelos_disponibles || [])
    .map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`)
    .join("");
  if (cfg.modelo_actual) sel.value = cfg.modelo_actual;

  const badge = $("#settingsKeyStatus");
  badge.className = `badge ${cfg.api_key_configurada ? "badge-ok" : "badge-warn"}`;
  badge.textContent = cfg.api_key_configurada ? "API Key configurada" : "Sin configurar";
  $("#cfg_key_masked").textContent = cfg.api_key_configurada
    ? `Clave guardada localmente: ${cfg.api_key_enmascarada} (deja el campo vacío si no deseas cambiarla).`
    : "No hay ninguna clave guardada todavía. Mientras tanto la app funciona en modo local.";
}

// Inicio
document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initProfileEvents();
  initAdaptEvents();
  initSettingsEvents();
  loadDashboard();
});
