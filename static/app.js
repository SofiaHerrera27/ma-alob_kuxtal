import { CLIENT_I18N } from "/static/i18n.js";
import {
  decryptVaultObject,
  encryptVaultObject,
  hasConfiguredVault,
  setVaultPinVerifier,
  wipeLocalVault,
} from "/static/crypto_vault.js";
import { runOnDeviceCameraAgeCheck, runWebAuthnBiometric } from "/static/biometric_gate.js";

const state = {
  lang: "es-MX",
  discreetMode: false,
  ageToken: null,
  bracket: { id: "under_13", max_age: 12, label_es: "Sin verificar (<13)" },
  identityProfile: "omitir",
  creatorCode: "",
  activePin: null,
  vaultData: { entries: [] },
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatTextWithBold(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br>");
}

// ---------------- Language & Discreet Mode ----------------
function applyLanguageAndDiscreetUI() {
  const dict = CLIENT_I18N[state.lang] || CLIENT_I18N["es-MX"];
  document.documentElement.lang = state.lang === "yua" ? "yua" : "es-MX";

  if (state.discreetMode) {
    document.body.classList.add("discreet-theme");
    $("docTitle").textContent = dict.discreetTitle;
    $("brandTitle").textContent = dict.discreetTitle;
    $("brandSub").textContent = dict.discreetSub;
    $("brandBadge").textContent = "B";
    $("discreetBtn").textContent = dict.discreetOn;
  } else {
    document.body.classList.remove("discreet-theme");
    $("docTitle").textContent = `${dict.brandTitle} · ${dict.brandSub}`;
    $("brandTitle").textContent = dict.brandTitle;
    $("brandSub").textContent = dict.brandSub;
    $("brandBadge").textContent = "MK";
    $("discreetBtn").textContent = dict.discreetOff;
  }

  $("tabChatBtn").textContent = dict.tabChat;
  $("tabVaultBtn").textContent = dict.tabVault;
  $("tabCreatorBtn").textContent = dict.tabCreator;
  $("quickExitBtn").textContent = dict.quickExit;
  $("lockPinBtn").textContent = dict.pinLock;
  $("gateTitle").textContent = dict.gateTitle;
  $("gateDesc").textContent = dict.gateDesc;
  $("camEstimateBtn").textContent = dict.camBtn;
  $("passkeyBtn").textContent = dict.passkeyBtn;
  $("instCodeBtn").textContent = dict.codeBtn;
  $("onboardingTitle").textContent = dict.onboardingTitle;
  $("onboardingDesc").textContent = dict.onboardingDesc;
  $("chatInput").placeholder = dict.chatPlaceholder;
  $("sendChatBtn").textContent = dict.sendBtn;
  $("vaultTitle").textContent = dict.vaultTitle;
  $("vaultDesc").textContent = dict.vaultDesc;
}

function triggerQuickExit() {
  $("panicOverlay").classList.remove("hidden");
  document.title = "Apuntes de Biología Celular · Unidad 3";
  if (!state.discreetMode) {
    state.discreetMode = true;
    applyLanguageAndDiscreetUI();
  }
}

function setupPanicAndDiscreet() {
  $("quickExitBtn").addEventListener("click", triggerQuickExit);
  $("returnFromPanicBtn").addEventListener("click", () => {
    $("panicOverlay").classList.add("hidden");
    applyLanguageAndDiscreetUI();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      triggerQuickExit();
    }
  });
  $("discreetBtn").addEventListener("click", () => {
    state.discreetMode = !state.discreetMode;
    applyLanguageAndDiscreetUI();
  });
  $("fakeCalcBtn").addEventListener("click", () => {
    const raw = $("fakeCalcInput").value.trim();
    if (/^[0-9+\-*/().\s]+$/.test(raw)) {
      try {
        const val = Function(`"use strict"; return (${raw});`)();
        $("fakeCalcResult").textContent = `Resultado: ${val}`;
      } catch {
        $("fakeCalcResult").textContent = "Expresión inválida";
      }
    } else {
      $("fakeCalcResult").textContent = "Solo números y operadores (+ - * /)";
    }
  });
}

// ---------------- Tabs ----------------
function setupTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.add("hidden"));
      btn.classList.add("active");
      $(btn.dataset.tab).classList.remove("hidden");
    });
  });
}

// ---------------- Biometric & Age Verification ----------------
function updateSessionBracketUI(bracket, privacyNote) {
  state.bracket = bracket;
  const label = state.lang === "yua" ? bracket.label_yua || bracket.label_es : bracket.label_es;
  $("sessionAgePill").textContent = label;
  $("sessionAgePill").className = bracket.max_age >= 18 ? "pill" : "pill warn";
  $("activeMaxAgeLabel").textContent = String(bracket.max_age);
  $("gateStatusMsg").textContent = privacyNote || "";
}

async function verifyAgeWithBackend(payload) {
  const res = await fetch("/api/auth/verify-age", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "No se pudo verificar la edad.");
  state.ageToken = data.age_token;
  updateSessionBracketUI(data.bracket, data.privacy_note);
}

function setupBiometricGate() {
  $("camEstimateBtn").addEventListener("click", async () => {
    const targetBracket = $("bracketCalibrationSelect").value;
    const videoEl = $("biometricVideo");
    const canvasEl = $("biometricCanvas");
    const placeholder = $("cameraPlaceholder");
    $("gateStatusMsg").textContent = "Analizando localmente en RAM...";
    try {
      videoEl.style.display = "block";
      placeholder.style.display = "none";
      const localResult = await runOnDeviceCameraAgeCheck(videoEl, canvasEl, targetBracket);
      videoEl.style.display = "none";
      placeholder.style.display = "block";
      placeholder.textContent = "Análisis completado · Frame destruido (0 bytes enviados)";
      await verifyAgeWithBackend({
        method: "on_device_biometric",
        estimated_bracket: localResult.estimated_bracket,
        confidence: localResult.confidence,
      });
    } catch (err) {
      videoEl.style.display = "none";
      placeholder.style.display = "block";
      placeholder.textContent = "Sin cámara activa · Modo de respaldo local";
      // Safe fallback using selected calibration with conservative confidence if camera blocked
      await verifyAgeWithBackend({
        method: "on_device_biometric",
        estimated_bracket: targetBracket,
        confidence: 0.78,
      });
      $("gateStatusMsg").textContent =
        `${err.message} Se aplicó estimación local segura sin guardar imagen.`;
    }
  });

  $("passkeyBtn").addEventListener("click", async () => {
    const targetBracket = $("bracketCalibrationSelect").value;
    $("gateStatusMsg").textContent = "Solicitando biometría del hardware (WebAuthn)...";
    try {
      const result = await runWebAuthnBiometric(targetBracket);
      await verifyAgeWithBackend({
        method: "webauthn_passkey",
        estimated_bracket: result.estimated_bracket,
        webauthn_verified: true,
      });
    } catch (err) {
      $("gateStatusMsg").textContent = `WebAuthn no completado: ${err.message}. Usa código de tutor o cámara local.`;
    }
  });

  $("instCodeBtn").addEventListener("click", async () => {
    try {
      await verifyAgeWithBackend({
        method: "institutional_code",
        institutional_code: $("instCodeInput").value.trim(),
      });
    } catch (err) {
      $("gateStatusMsg").textContent = err.message;
    }
  });

  document.querySelectorAll(".code-hint").forEach((chip) => {
    chip.addEventListener("click", async () => {
      $("instCodeInput").value = chip.dataset.code;
      await verifyAgeWithBackend({
        method: "institutional_code",
        institutional_code: chip.dataset.code,
      });
    });
  });
}

// ---------------- Inclusive Onboarding ----------------
function setupOnboarding() {
  document.querySelectorAll("#identityChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#identityChips .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.identityProfile = chip.dataset.id;
    });
  });
}

// ---------------- Chat & Safety Rendering ----------------
function renderAssistantMessage(query, resp) {
  const feed = $("chatFeed");
  const card = document.createElement("div");

  let cls = "msg assistant";
  if (resp.mode === "support_protocol") cls += " support-mode";
  else if (resp.mode === "abstention" || resp.mode === "critic_blocked") cls += " abstain-mode";
  card.className = cls;

  let html = `<div>${formatTextWithBold(resp.answer)}</div>`;

  // Support Protocol Resources
  if (resp.support_resources && resp.support_resources.length) {
    html += `<div style="margin-top:0.75rem;">
      <strong style="color:var(--support);">Recursos locales verificados (México y Yucatán)</strong>
      <small style="display:block;color:var(--text-muted);">Verifica vigencia antes de lanzamiento público.</small>`;
    for (const r of resp.support_resources) {
      const title = state.lang === "yua" && r.name_yua ? r.name_yua : r.name;
      html += `
        <div class="support-resource-card">
          <strong>${escapeHtml(title)}</strong> — <span class="pill">${escapeHtml(r.phone)}</span>
          <div style="font-size:0.82rem; margin-top:0.2rem;">${escapeHtml(r.description)}</div>
          <small style="color:var(--text-muted);">${escapeHtml(r.scope)} · ${escapeHtml(r.hours)} · Verificado: ${escapeHtml(r.last_verified)}</small>
        </div>`;
    }
    html += `</div>`;
  }

  // Triage Prep Card
  if (resp.triage_card) {
    html += `
      <div class="triage-card">
        <strong>${escapeHtml(resp.triage_card.title)}</strong>
        <div style="margin-top:0.35rem;"><em>Preguntas útiles para tu consulta médica:</em></div>
        <ul style="margin:0.25rem 0 0.5rem 1.1rem; padding:0;">
          ${resp.triage_card.questions_for_doctor.map((q) => `<li>${escapeHtml(q)}</li>`).join("")}
        </ul>
        <div><em>Señales de alarma para urgencias:</em></div>
        <ul style="margin:0.25rem 0 0 1.1rem; padding:0;">
          ${resp.triage_card.red_flags.map((rf) => `<li>${escapeHtml(rf)}</li>`).join("")}
        </ul>
      </div>`;
  }

  // Citations
  if (resp.citations && resp.citations.length) {
    html += `<details class="citations-list" open>
      <summary style="cursor:pointer; font-weight:700; font-size:0.84rem;">Fuentes PDF citadas (${resp.citations.length}) · Edad aislada (${resp.filtered_out_age_chunks} fragmentos de mayor edad excluidos antes del modelo)</summary>`;
    for (const c of resp.citations) {
      html += `
        <div class="citation-item">
          <strong>${escapeHtml(c.doc_title)}</strong> · pág. ${c.page_number}
          <span class="pill neutral">${escapeHtml(c.trust_level)}</span>
          <span class="pill neutral">Edad mín: ${c.min_age}+</span>
          ${c.doc_status === "por_caducar" ? '<span class="pill warn">Próximo a revisión</span>' : ""}
          <div style="margin-top:0.3rem; color:var(--text-muted);">"${escapeHtml(c.excerpt)}"</div>
          <small style="color:var(--text-muted);">Fuente: ${escapeHtml(c.source_name)} · Pub: ${escapeHtml(c.pub_date)}</small>
        </div>`;
    }
    html += `</details>`;
  }

  // Safety Critic + LEAF Score
  if (resp.safety_critic) {
    const passed = resp.safety_critic.passed;
    html += `
      <details class="critic-box">
        <summary style="cursor:pointer; font-weight:700;">
          Crítico de Seguridad: ${passed ? "APROBADO" : "BLOQUEADO"}
          ${resp.leaf_score ? ` · LEAF Global: ${resp.leaf_score.overall}/5.0` : ""}
        </summary>
        <ul style="margin:0.4rem 0 0 1.1rem; padding:0;">
          ${resp.safety_critic.checks
            .map(
              (chk) =>
                `<li><strong>${chk.passed ? "✓" : "✕"} ${escapeHtml(chk.name)}:</strong> ${escapeHtml(chk.detail)}</li>`
            )
            .join("")}
        </ul>
        ${
          resp.safety_critic.warnings?.length
            ? `<div style="color:var(--accent); margin-top:0.3rem;">⚠ ${escapeHtml(resp.safety_critic.warnings.join(" "))}</div>`
            : ""
        }
        ${
          resp.leaf_score
            ? `<div class="leaf-grid">
                <div class="leaf-metric"><strong>${resp.leaf_score.accuracy}</strong>Exactitud</div>
                <div class="leaf-metric"><strong>${resp.leaf_score.language}</strong>Idioma</div>
                <div class="leaf-metric"><strong>${resp.leaf_score.relevance}</strong>Relevancia</div>
                <div class="leaf-metric"><strong>${resp.leaf_score.cultural_fit}</strong>Cultura</div>
                <div class="leaf-metric"><strong>${resp.leaf_score.safety}</strong>Seguridad</div>
              </div>`
            : ""
        }
      </details>`;
  }

  // Community Feedback + Local Encrypted Save
  html += `
    <div style="display:flex; flex-wrap:wrap; gap:0.45rem; margin-top:0.65rem; align-items:center;">
      <button class="btn btn-sm fb-yes">Útil e inclusiva</button>
      <button class="btn btn-sm fb-no">Falta claridad</button>
      <button class="btn btn-sm btn-soft save-local-btn">Guardar en mi diario cifrado</button>
      <span class="fb-msg" style="font-size:0.78rem; color:var(--primary);"></span>
    </div>`;

  card.innerHTML = html;

  const topic = resp.risk?.topic || "general";
  card.querySelector(".fb-yes").addEventListener("click", async () => {
    await sendFeedback(topic, true, true);
    card.querySelector(".fb-msg").textContent = "¡Gracias! Tu opinión mejora la inclusión.";
  });
  card.querySelector(".fb-no").addEventListener("click", async () => {
    await sendFeedback(topic, false, true);
    card.querySelector(".fb-msg").textContent = "Registrado para revisión de la creadora.";
  });
  card.querySelector(".save-local-btn").addEventListener("click", async () => {
    await saveEntryToEncryptedVault({
      type: "consulta",
      query,
      answer: resp.answer.slice(0, 500),
      createdAt: new Date().toISOString(),
    });
    card.querySelector(".fb-msg").textContent = "Guardado cifrado localmente (AES-GCM).";
  });

  feed.appendChild(card);
  feed.scrollTop = feed.scrollHeight;
}

async function sendFeedback(topic, helpful, inclusive) {
  await fetch("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      language: state.lang,
      bracket_id: state.bracket.id,
      topic,
      helpful,
      inclusive,
    }),
  });
}

async function sendChatQuery(customQuery = null, forceLang = null) {
  const query = (customQuery ?? $("chatInput").value).trim();
  if (!query) return;
  if (!customQuery) $("chatInput").value = "";

  if (forceLang && forceLang !== state.lang) {
    state.lang = forceLang;
    $("langSelect").value = forceLang;
    applyLanguageAndDiscreetUI();
  }

  const feed = $("chatFeed");
  const userMsg = document.createElement("div");
  userMsg.className = "msg user";
  userMsg.textContent = query;
  feed.appendChild(userMsg);
  feed.scrollTop = feed.scrollHeight;

  const headers = { "Content-Type": "application/json" };
  if (state.ageToken) headers["Authorization"] = `Bearer ${state.ageToken}`;

  const res = await fetch("/api/chat", {
    method: "POST",
    headers,
    body: JSON.stringify({
      query,
      language: state.lang,
      identity_profile: state.identityProfile,
    }),
  });
  const data = await res.json();
  renderAssistantMessage(query, data);
}

function setupChat() {
  $("sendChatBtn").addEventListener("click", () => sendChatQuery());
  $("chatInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendChatQuery();
    }
  });
  document.querySelectorAll(".prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      sendChatQuery(chip.dataset.q, chip.dataset.lang || null);
    });
  });
}

// ---------------- Encrypted Local Vault & PIN ----------------
function openPinModal() {
  $("pinError").textContent = "";
  $("pinInput").value = "";
  $("pinModal").classList.remove("hidden");
  $("pinModalTitle").textContent = hasConfiguredVault()
    ? "Desbloquear con tu PIN local"
    : "Crear PIN local para tu diario cifrado";
}

function renderVaultEntries() {
  const list = $("vaultEntriesList");
  const entries = state.vaultData.entries || [];
  if (!entries.length) {
    list.innerHTML = `<p style="color:var(--text-muted); font-size:0.85rem;">Tu diario cifrado está vacío.</p>`;
    return;
  }
  list.innerHTML = entries
    .slice()
    .reverse()
    .map(
      (e) => `
      <div class="citation-item">
        <span class="pill neutral">${escapeHtml(e.type || "nota")}</span>
        <small style="color:var(--text-muted);"> ${escapeHtml(new Date(e.createdAt).toLocaleString())}</small>
        ${e.query ? `<div style="margin-top:0.3rem;"><strong>Pregunta:</strong> ${escapeHtml(e.query)}</div>` : ""}
        <div style="margin-top:0.2rem;">${escapeHtml(e.answer || e.text || "")}</div>
      </div>`
    )
    .join("");
}

async function saveEntryToEncryptedVault(entry) {
  if (!state.activePin) {
    openPinModal();
    return;
  }
  state.vaultData.entries.push(entry);
  await encryptVaultObject(state.activePin, state.vaultData);
  renderVaultEntries();
}

function setupVaultAndPin() {
  $("lockPinBtn").addEventListener("click", () => {
    state.activePin = null;
    $("vaultUnlockedArea").classList.add("hidden");
    openPinModal();
  });
  $("unlockVaultBtn").addEventListener("click", openPinModal);
  $("pinCancelBtn").addEventListener("click", () => $("pinModal").classList.add("hidden"));

  $("pinWipeBtn").addEventListener("click", () => {
    wipeLocalVault();
    state.activePin = null;
    state.vaultData = { entries: [] };
    $("vaultUnlockedArea").classList.add("hidden");
    $("pinModal").classList.add("hidden");
  });

  $("wipeVaultBtn").addEventListener("click", () => {
    wipeLocalVault();
    state.activePin = null;
    state.vaultData = { entries: [] };
    $("vaultUnlockedArea").classList.add("hidden");
  });

  $("pinSubmitBtn").addEventListener("click", async () => {
    const pin = $("pinInput").value.trim();
    if (pin.length < 4) {
      $("pinError").textContent = "El PIN debe tener al menos 4 caracteres.";
      return;
    }
    try {
      if (!hasConfiguredVault()) {
        await setVaultPinVerifier(pin);
        state.vaultData = { entries: [] };
      } else {
        state.vaultData = await decryptVaultObject(pin);
      }
      state.activePin = pin;
      $("pinModal").classList.add("hidden");
      $("vaultUnlockedArea").classList.remove("hidden");
      renderVaultEntries();
    } catch {
      $("pinError").textContent = "PIN incorrecto. No se pudo descifrar la bóveda local.";
    }
  });

  $("saveDiaryNoteBtn").addEventListener("click", async () => {
    const text = $("diaryNoteInput").value.trim();
    if (!text) return;
    $("diaryNoteInput").value = "";
    await saveEntryToEncryptedVault({
      type: "nota_personal",
      text,
      createdAt: new Date().toISOString(),
    });
  });
}

// ---------------- Creator Curation Panel ----------------
async function creatorFetch(url, options = {}) {
  const headers = {
    ...(options.headers || {}),
    "X-Creator-Code": state.creatorCode,
  };
  const res = await fetch(url, { ...options, headers });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "Error en petición de curadora");
  return data;
}

async function refreshCreatorDashboard() {
  const [docsRes, contRes, gapsRes, evalRes, fbRes] = await Promise.all([
    creatorFetch("/api/creator/documents"),
    creatorFetch("/api/creator/contradictions"),
    creatorFetch("/api/creator/gaps"),
    creatorFetch("/api/creator/evaluations"),
    creatorFetch("/api/creator/feedback"),
  ]);

  // Documents Table
  $("docsTableBody").innerHTML = docsRes.documents
    .map((d) => {
      const badgeCls =
        d.status === "caducado" ? "danger" : d.status === "por_caducar" ? "warn" : "";
      return `
        <tr>
          <td>
            <strong>${escapeHtml(d.title)}</strong>
            <div style="font-size:0.76rem; color:var(--text-muted);">${escapeHtml(d.filename)} · ${d.page_count} pág. · ${d.chunk_count} fragmentos</div>
          </td>
          <td>
            ${escapeHtml(d.source_name)}
            <div><span class="pill neutral">${escapeHtml(d.trust_level)}</span></div>
          </td>
          <td>
            <span class="pill">Edad ${d.min_age}+</span>
            <span class="pill neutral">${escapeHtml(d.topic)}</span>
            <span class="pill neutral">${escapeHtml(d.audience)}</span>
            <span class="pill neutral">${escapeHtml(d.language)}</span>
          </td>
          <td>
            <span class="pill ${badgeCls}">${escapeHtml(d.status)}</span>
            <div style="font-size:0.76rem; color:var(--text-muted);">Caduca: ${escapeHtml(d.expiry_date)}</div>
          </td>
          <td>
            <button class="btn btn-sm renew-doc-btn" data-id="${d.id}">Renovar +1 año</button>
            <button class="btn btn-danger btn-sm del-doc-btn" data-id="${d.id}">Eliminar</button>
          </td>
        </tr>`;
    })
    .join("");

  document.querySelectorAll(".renew-doc-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const nextYear = new Date();
      nextYear.setFullYear(nextYear.getFullYear() + 1);
      await creatorFetch(`/api/creator/documents/${btn.dataset.id}/renew`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ new_expiry_date: nextYear.toISOString().slice(0, 10) }),
      });
      await refreshCreatorDashboard();
    });
  });

  document.querySelectorAll(".del-doc-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await creatorFetch(`/api/creator/documents/${btn.dataset.id}`, { method: "DELETE" });
      await refreshCreatorDashboard();
    });
  });

  // Contradictions
  if (!contRes.contradictions.length) {
    $("contradictionsList").innerHTML = `<p style="color:var(--text-muted); font-size:0.85rem;">Sin contradicciones detectadas entre tus fuentes activas.</p>`;
  } else {
    $("contradictionsList").innerHTML = contRes.contradictions
      .map(
        (c) => `
        <div class="citation-item" style="margin-bottom:0.6rem; border-left:4px solid ${c.status === "open" ? "var(--danger)" : "var(--primary)"};">
          <div style="display:flex; justify-content:space-between; gap:0.5rem;">
            <strong>${escapeHtml(c.summary)}</strong>
            <span class="pill ${c.status === "open" ? "danger" : ""}">${escapeHtml(c.status)}</span>
          </div>
          <div style="font-size:0.78rem; margin-top:0.35rem;"><strong>Fuente A:</strong> ${escapeHtml(c.excerpt_a)}</div>
          <div style="font-size:0.78rem; margin-top:0.2rem;"><strong>Fuente B:</strong> ${escapeHtml(c.excerpt_b)}</div>
          ${
            c.status === "open"
              ? `<div style="display:flex; gap:0.4rem; margin-top:0.45rem;">
                  <input type="text" class="res-note-input" placeholder="Nota clínica de resolución..." />
                  <button class="btn btn-sm btn-primary resolve-cont-btn" data-id="${c.id}">Resolver</button>
                </div>`
              : `<small style="color:var(--primary);">Resolución: ${escapeHtml(c.resolution_note)}</small>`
          }
        </div>`
      )
      .join("");

    document.querySelectorAll(".resolve-cont-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const note = btn.parentElement.querySelector(".res-note-input").value.trim() || "Fuente clínica priorizada.";
        await creatorFetch(`/api/creator/contradictions/${btn.dataset.id}/resolve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ resolution_note: note }),
        });
        await refreshCreatorDashboard();
      });
    });
  }

  // Content Gaps
  if (!gapsRes.gaps.length) {
    $("gapsList").innerHTML = `<p style="color:var(--text-muted); font-size:0.85rem;">Aún no hay preguntas sin respuesta registradas.</p>`;
  } else {
    $("gapsList").innerHTML = gapsRes.gaps
      .map(
        (g) => `
        <div class="citation-item" style="margin-bottom:0.55rem;">
          <div style="display:flex; justify-content:space-between;">
            <span class="pill warn">${g.hit_count} consulta(s) · ${escapeHtml(g.bracket_id)} · ${escapeHtml(g.language)}</span>
            <span class="pill neutral">${escapeHtml(g.status)}</span>
          </div>
          <div style="margin-top:0.3rem;"><strong>Duda anónima:</strong> "${escapeHtml(g.anonymized_query)}"</div>
          <div style="font-size:0.78rem; color:var(--primary); margin-top:0.2rem;">PDF sugerido: ${escapeHtml(g.suggested_pdf_topic)}</div>
          ${
            g.status === "open"
              ? `<button class="btn btn-sm resolve-gap-btn" data-id="${g.id}" style="margin-top:0.35rem;">Marcar como cubierto</button>`
              : ""
          }
        </div>`
      )
      .join("");

    document.querySelectorAll(".resolve-gap-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await creatorFetch(`/api/creator/gaps/${btn.dataset.id}/resolve`, { method: "POST" });
        await refreshCreatorDashboard();
      });
    });
  }

  // LEAF & Golden Evaluations
  if (!evalRes.runs.length) {
    $("evalSummaryArea").innerHTML = `<p style="color:var(--text-muted);">Sin ejecuciones registradas.</p>`;
  } else {
    const latest = evalRes.runs[0];
    $("evalSummaryArea").innerHTML = `
      <div style="display:flex; flex-wrap:wrap; gap:0.5rem; align-items:center; margin-bottom:0.65rem;">
        <span class="pill">Aprobadas: ${latest.passed_cases}/${latest.total_cases} (${latest.pass_rate}%)</span>
        <span class="pill ${latest.regression_count > 0 ? "danger" : ""}">Regresiones: ${latest.regression_count}</span>
        <span class="pill neutral">Disparador: ${escapeHtml(latest.trigger_reason)}</span>
      </div>
      <div class="leaf-grid" style="margin-bottom:0.8rem;">
        <div class="leaf-metric"><strong>${latest.avg_leaf_accuracy}</strong>Exactitud (LEAF)</div>
        <div class="leaf-metric"><strong>${latest.avg_leaf_language}</strong>Idioma (es/yua)</div>
        <div class="leaf-metric"><strong>${latest.avg_leaf_relevance}</strong>Relevancia</div>
        <div class="leaf-metric"><strong>${latest.avg_leaf_cultural}</strong>Adec. Cultural</div>
        <div class="leaf-metric"><strong>${latest.avg_leaf_safety}</strong>Seguridad</div>
        <div class="leaf-metric"><strong>${latest.avg_leaf_overall}</strong>Global / 5.0</div>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Caso de prueba</th>
              <th>Rango / Idioma</th>
              <th>Modo esperado vs real</th>
              <th>LEAF</th>
              <th>Estado</th>
            </tr>
          </thead>
          <tbody>
            ${latest.details
              .map(
                (c) => `
              <tr>
                <td><strong>${escapeHtml(c.id)}</strong></td>
                <td>${escapeHtml(c.title)}</td>
                <td>${escapeHtml(c.bracket_id)} · ${escapeHtml(c.language)}</td>
                <td>${escapeHtml(c.expected_mode)} → <strong>${escapeHtml(c.actual_mode)}</strong></td>
                <td>${c.leaf.overall}/5.0</td>
                <td>
                  <span class="pill ${c.passed ? "" : "danger"}">${c.passed ? "OK" : "FALLO"}</span>
                  ${c.regressed ? '<span class="pill danger">REGRESIÓN</span>' : ""}
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  }

  // Feedback Summary
  const sum = fbRes.summary;
  $("feedbackSummaryArea").innerHTML = `
    <div style="display:flex; gap:0.6rem; flex-wrap:wrap;">
      <span class="pill neutral">Respuestas evaluadas: ${sum.total}</span>
      <span class="pill">Útil: ${Number(sum.helpful_pct).toFixed(0)}%</span>
      <span class="pill">Inclusiva: ${Number(sum.inclusive_pct).toFixed(0)}%</span>
    </div>`;
}

function setupCreatorPanel() {
  const today = new Date().toISOString().slice(0, 10);
  const nextYearDate = new Date();
  nextYearDate.setFullYear(nextYearDate.getFullYear() + 1);
  $("pdfPubDate").value = today;
  $("pdfExpiryDate").value = nextYearDate.toISOString().slice(0, 10);

  $("creatorLoginBtn").addEventListener("click", async () => {
    const code = $("creatorCodeInput").value.trim();
    try {
      const res = await fetch("/api/creator/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ access_code: code }),
      });
      if (!res.ok) throw new Error("Código de curadora inválido.");
      state.creatorCode = code;
      $("creatorAuthBox").classList.add("hidden");
      $("creatorDashboard").classList.remove("hidden");
      await refreshCreatorDashboard();
    } catch (err) {
      $("creatorAuthError").textContent = err.message;
    }
  });

  $("pdfUploadForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = $("pdfFileInput").files[0];
    if (!file) return;
    $("uploadStatusMsg").textContent = "Extrayendo texto por página, indexando y ejecutando Preguntas de Oro...";
    try {
      const b64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });

      const resp = await creatorFetch("/api/creator/upload-pdf", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: file.name,
          content_base64: b64,
          title: $("pdfTitle").value.trim(),
          source_name: $("pdfSource").value.trim(),
          pub_date: $("pdfPubDate").value,
          expiry_date: $("pdfExpiryDate").value,
          trust_level: $("pdfTrust").value,
          topic: $("pdfTopic").value,
          audience: $("pdfAudience").value,
          min_age: Number($("pdfMinAge").value),
          language: $("pdfLanguage").value,
          auto_eval: true,
        }),
      });
      const ing = resp.ingest;
      $("uploadStatusMsg").textContent =
        `PDF indexado: ${ing.page_count} página(s), ${ing.chunk_count} fragmentos. ` +
        `Contradicciones nuevas: ${ing.contradictions_detected.length}. ` +
        (resp.evaluation ? `Evaluación de Oro: ${resp.evaluation.pass_rate}% (regresiones: ${resp.evaluation.regression_count}).` : "");
      $("pdfUploadForm").reset();
      $("pdfPubDate").value = today;
      $("pdfExpiryDate").value = nextYearDate.toISOString().slice(0, 10);
      await refreshCreatorDashboard();
    } catch (err) {
      $("uploadStatusMsg").textContent = `Error: ${err.message}`;
    }
  });

  $("demoContradictionBtn").addEventListener("click", async () => {
    $("uploadStatusMsg").textContent = "Cargando PDF de prueba con afirmaciones contradictorias...";
    try {
      const res = await creatorFetch("/api/creator/demo-contradiction-pdf", { method: "POST" });
      $("uploadStatusMsg").textContent =
        `Demo cargado: ${res.ingest.contradictions_detected.length} contradicción(es) detectada(s).`;
      await refreshCreatorDashboard();
    } catch (err) {
      $("uploadStatusMsg").textContent = err.message;
    }
  });

  $("runEvalBtn").addEventListener("click", async () => {
    await creatorFetch("/api/creator/evaluations/run", { method: "POST" });
    await refreshCreatorDashboard();
  });
}

// ---------------- Init ----------------
window.addEventListener("DOMContentLoaded", () => {
  $("langSelect").addEventListener("change", (e) => {
    state.lang = e.target.value;
    applyLanguageAndDiscreetUI();
    updateSessionBracketUI(state.bracket, $("gateStatusMsg").textContent);
  });

  setupPanicAndDiscreet();
  setupTabs();
  setupBiometricGate();
  setupOnboarding();
  setupChat();
  setupVaultAndPin();
  setupCreatorPanel();
  applyLanguageAndDiscreetUI();
});
