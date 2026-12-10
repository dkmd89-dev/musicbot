
// control_center/static/pages/library_artist_cover.js
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

  // --- DEBUG LOGGER (sendet an Python-Backend) ---
  async function debugLog(msg, data = null) {
    console.log("[JS-DEBUG]", msg, data || "");
    try {
      await fetch(apiUrl("/api/v1/admin/maintenance/cover-edit/debug-log"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ msg: msg, data: data })
      });
    } catch(e) { /* Fehler beim Loggen ignorieren */ }
  }

  window.onerror = function(message, source, lineno, colno, error) {
    debugLog("Unhandled JS Error", { message, source, lineno, colno });
  };

  debugLog("library_artist_cover.js geladen und initialisiert.");

  function artistName() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    return decodeURIComponent(parts[parts.length - 1] || "");
  }

  function fillTargets() {
    debugLog("fillTargets() gestartet");
    const scopeEl = $("cover-edit-scope");
    const target = $("cover-edit-target");
    if (!scopeEl || !target) {
      debugLog("FEHLER: scopeEl oder target nicht im DOM gefunden", { scopeEl: clearscopeEl, target: cleartarget });
      return;
    }

    const scope = scopeEl.value;
    let options = [];
    
    if (scope === "track") {
      const trackNodes = document.querySelectorAll("#title-edit-list [data-title-path]");
      debugLog("Tracks im DOM gefunden:", trackNodes.length);
      options = [...trackNodes].map((el) => ({
        value: el.dataset.titlePath,
        label: el.textContent.trim(),
      }));
    } else {
      const sel = $("album-edit-album-select");
      if (sel) {
        debugLog("Album-Optionen im DOM gefunden:", sel.options.length);
        options = [...sel.options]
          .filter((o) => o.value)
          .map((o) => ({ value: o.value, label: o.textContent.trim() }));
      } else {
        debugLog("FEHLER: album-edit-album-select nicht gefunden");
      }
    }

    target.innerHTML = '<option value="">Ziel wählen …</option>' + options.map((o) =>
      `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
    
    debugLog("Dropdown befüllt mit Anzahl Optionen:", options.length);
  }

  function invalidatePreview() {
    if ($("cover-edit-preview-btn")) $("cover-edit-preview-btn").disabled = true;
    if ($("cover-edit-apply-btn")) $("cover-edit-apply-btn").disabled = true;
    if ($("cover-edit-preview-content")) $("cover-edit-preview-content").innerHTML = "";
  }

  function fileAndTarget() {
    const file = $("cover-edit-file")?.files?.[0];
    const target = $("cover-edit-target")?.value;
    if (!file) throw new Error("Bitte zuerst ein Cover auswählen.");
    if (!target) throw new Error("Bitte Track oder Album auswählen.");
    return { file, target };
  }

  async function send(mode) {
    const { file, target } = fileAndTarget();
    const params = new URLSearchParams({
      artist: artistName(), target, scope: $("cover-edit-scope").value,
    });
    const url = mode === "apply"
      ? `/api/v1/admin/maintenance/cover-edit/execute?${params}`
      : `/api/v1/admin/maintenance/cover-edit/preview?${params}`;
    const res = await fetch(apiUrl(url), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": file.type },
      body: file,
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 401) { showOnly("login-view"); throw new Error("Sitzung abgelaufen."); }
    if (!res.ok) throw new Error(body.error?.message || body.detail || `HTTP ${res.status}`);
    return body;
  }

  async function preview() {
    const out = $("cover-edit-preview-content");
    const btn = $("cover-edit-preview-btn");
    if(!btn || !out) return;
    btn.disabled = true;
    out.innerHTML = '<div class="text-secondary">Cover und Ziel werden geprüft …</div>';
    try {
      const body = await send("preview");
      out.innerHTML = `<div class="alert alert-info mb-0">` +
        `<strong>${body.target_count} Datei(en)</strong> werden vorbereitet. ` +
        `Es wurde nichts geschrieben.</div><ul class="small mt-2 mb-0">` +
        (body.targets || []).map((t) => `<li>${esc(t.file)}${t.has_cover ? " – vorhandenes Cover wird ersetzt" : " – bisher kein Cover"}</li>`).join("") +
        `</ul>`;
      if ($("cover-edit-apply-btn")) $("cover-edit-apply-btn").disabled = body.target_count === 0;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  }

  async function apply() {
    const { file, target } = fileAndTarget();
    if (!window.confirm(`Cover wirklich einbetten?\n\nZiel: ${target}\nDatei: ${file.name}`)) return;
    const btn = $("cover-edit-apply-btn");
    const out = $("cover-edit-result-content");
    if(!btn || !out) return;
    btn.disabled = true;
    out.innerHTML = '<div class="text-secondary">Cover wird eingebettet …</div>';
    try {
      const body = await send("apply");
      const rows = (body.outcomes || []).map((o) =>
        `<li><strong>${esc(o.status)}</strong> – ${esc(o.file)}` +
        (o.reason ? `<div class="text-danger small">${esc(o.reason)}</div>` : "") + `</li>`
      ).join("");
      out.innerHTML = `<div class="alert alert-${body.failed_count ? "warning" : "success"} mb-2">` +
        `${body.success_count} erfolgreich, ${body.failed_count} fehlgeschlagen.</div><ul class="small">${rows}</ul>`;
      invalidatePreview();
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
      btn.disabled = false;
    }
  }

  // Setup UI (Button einfügen) & Events
  function setupUI() {
    debugLog("setupUI() gestartet. Suche Elemente...");
    const fileInputEl = $("cover-edit-file");
    if (!fileInputEl) {
      debugLog("FEHLER: cover-edit-file nicht gefunden. Modal nicht offen?");
      return;
    }
    if ($("btn-auto-cover")) {
      debugLog("Button existiert bereits, breche ab.");
      return;
    }

    debugLog("Füge Button ein...");
    const autoBtn = document.createElement("button");
    autoBtn.id = "btn-auto-cover";
    autoBtn.type = "button";
    autoBtn.className = "btn btn-teal w-100 mb-3";
    autoBtn.innerHTML = ccIcon("search", "me-1") + " Cover automatisch über Bot-Engine suchen";

    autoBtn.addEventListener("click", async () => {
      const scopeEl = $("cover-edit-scope");
      const target = $("cover-edit-target")?.value;
      if (!scopeEl || !target) {
        ccToast("error", "Bitte zuerst ein Ziel (Track oder Album) auswählen.");
        return;
      }
      debugLog("Auto-Cover Suche gestartet für:", target);

      autoBtn.disabled = true;
      autoBtn.innerHTML = "Suche läuft …";
      try {
        const res = await ccApi("POST", "/api/v1/admin/maintenance/cover-edit/fetch-auto", {
          artist: artistName(), target: target, scope: scopeEl.value
        });
        debugLog("API Antwort erhalten:", res);
        ccToast("ok", "Cover erfolgreich eingebettet", "Quelle: " + (res.source || "Unbekannt"));
        invalidatePreview();
      } catch (e) {
        debugLog("API Fehler:", e.message);
        ccToast("error", "Fehler bei Cover-Suche", e.message);
      } finally {
        autoBtn.disabled = false;
        autoBtn.innerHTML = ccIcon("search", "me-1") + " Cover automatisch über Bot-Engine suchen";
      }
    });

    const wrapper = fileInputEl.closest(".mb-3") || fileInputEl.parentElement.parentElement;
    if (wrapper && wrapper.parentElement) {
      wrapper.parentElement.insertBefore(autoBtn, wrapper);
      debugLog("Button erfolgreich ins DOM eingefügt.");
    } else {
      debugLog("FEHLER: Wrapper für Button nicht gefunden.");
    }

    const scopeEl = $("cover-edit-scope");
    if (scopeEl) scopeEl.addEventListener("change", fillTargets);
    if ($("cover-edit-target")) $("cover-edit-target").addEventListener("change", invalidatePreview);
    if ($("cover-edit-preview-btn")) $("cover-edit-preview-btn").addEventListener("click", preview);
    if ($("cover-edit-apply-btn")) $("cover-edit-apply-btn").addEventListener("click", apply);
    
    const tabBtn = document.querySelector('[data-av-md-tab="cover"]');
    if (tabBtn) tabBtn.addEventListener("click", () => setTimeout(fillTargets, 100));
    
    fillTargets();
  }

  // 1. Event abfangen, wenn Artist-Daten geladen sind
  document.addEventListener("artist-overview-loaded", () => {
    debugLog("Event 'artist-overview-loaded' empfangen.");
    setTimeout(setupUI, 200); // Kurz warten, bis das Modal gerendert wurde
  });

  // 2. Event abfangen, wenn direkt auf den Cover-Tab geklickt wird
  document.addEventListener("click", (e) => {
    if (e.target.closest('[data-md-tab="cover"]') || e.target.closest('[data-av-md-tab="cover"]')) {
      debugLog("Klick auf Cover-Tab erkannt.");
      setTimeout(setupUI, 100);
    }
  });
})();
