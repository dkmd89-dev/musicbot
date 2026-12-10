// control_center/static/pages/library_artist_cover.js
// Cover-Tab im Artist-Metadaten-Editor. Die Zielauswahl stammt ausschließlich
// aus den bereits gerenderten Track-/Album-Pickern dieses Artists.
(() => {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

  const scopeEl = $("cover-edit-scope");
  if (!scopeEl) return;

  let previewUrl = null;
  let previewReady = false;

  function artistName() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    return decodeURIComponent(parts[parts.length - 1] || "");
  }

  function fillTargets() {
    const target = $("cover-edit-target");
    const scope = scopeEl.value;
    const old = target.value;
    let options = [];
    if (scope === "track") {
      options = [...document.querySelectorAll("#title-edit-list [data-title-path]")].map((el) => ({
        value: el.dataset.titlePath,
        label: el.textContent.trim(),
      }));
    } else {
      options = [...$("album-edit-album-select").options]
        .filter((o) => o.value)
        .map((o) => ({ value: o.value, label: o.textContent.trim() }));
    }
    target.innerHTML = '<option value="">Ziel wählen …</option>' + options.map((o) =>
      `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
    if (options.some((o) => o.value === old)) target.value = old;
    invalidatePreview();
  }

  function invalidatePreview() {
    previewReady = false;
    $("cover-edit-preview-btn").disabled = true;
    $("cover-edit-apply-btn").disabled = true;
    $("cover-edit-preview-content").innerHTML = "";
  }

  function fileAndTarget() {
    const file = $("cover-edit-file").files?.[0];
    const target = $("cover-edit-target").value;
    if (!file) throw new Error("Bitte zuerst ein Cover auswählen.");
    if (!["image/jpeg", "image/png"].includes(file.type)) throw new Error("Nur JPG und PNG sind erlaubt.");
    if (file.size > 15 * 1024 * 1024) throw new Error("Das Cover darf höchstens 15 MB groß sein.");
    if (!target) throw new Error("Bitte Track oder Album auswählen.");
    return { file, target };
  }

  async function send(mode) {
    const { file, target } = fileAndTarget();
    const params = new URLSearchParams({
      artist: artistName(), target, scope: scopeEl.value,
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
    btn.disabled = true;
    out.innerHTML = '<div class="text-secondary">Cover und Ziel werden geprüft …</div>';
    try {
      const body = await send("preview");
      previewReady = body.target_count > 0;
      out.innerHTML = `<div class="alert alert-info mb-0">` +
        `<strong>${body.target_count} Datei(en)</strong> werden vorbereitet. ` +
        `Es wurde nichts geschrieben.</div><ul class="small mt-2 mb-0">` +
        (body.targets || []).map((t) => `<li>${esc(t.file)}${t.has_cover ? " – vorhandenes Cover wird ersetzt" : " – bisher kein Cover"}</li>`).join("") +
        `</ul>`;
      $("cover-edit-apply-btn").disabled = !previewReady;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  }

  async function apply() {
    if (!previewReady) return;
    const { file, target } = fileAndTarget();
    const confirmed = window.confirm(
      `Cover wirklich für ${scopeEl.value === "track" ? "diesen Track" : "dieses Album"} einbetten?\n\n` +
      `Ziel: ${target}\nDatei: ${file.name}\n\n` +
      `Vor jeder Änderung wird ein Backup erstellt. Die Audio-Essenz wird geprüft.`
    );
    if (!confirmed) return;

    const btn = $("cover-edit-apply-btn");
    const out = $("cover-edit-result-content");
    btn.disabled = true;
    out.innerHTML = '<div class="text-secondary">Cover wird eingebettet …</div>';
    try {
      const body = await send("apply");
      const rows = (body.outcomes || []).map((o) =>
        `<li><strong>${esc(o.status)}</strong> – ${esc(o.file)}` +
        (o.backup ? `<div class="text-secondary small">Backup: ${esc(o.backup)}</div>` : "") +
        (o.reason ? `<div class="text-danger small">${esc(o.reason)}</div>` : "") + `</li>`
      ).join("");
      out.innerHTML = `<div class="alert alert-${body.failed_count ? "warning" : "success"} mb-2">` +
        `${body.success_count} erfolgreich, ${body.failed_count} fehlgeschlagen.</div><ul class="small">${rows}</ul>`;
      previewReady = false;
      $("cover-edit-apply-btn").disabled = true;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
      btn.disabled = false;
    }
  }

  $("cover-edit-file").addEventListener("change", () => {
    invalidatePreview();
    const file = $("cover-edit-file").files?.[0];
    const img = $("cover-edit-preview-image");
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = file ? URL.createObjectURL(file) : null;
    img.src = previewUrl || "";
    img.hidden = !previewUrl;
    $("cover-edit-preview-btn").disabled = !file;
  });
  scopeEl.addEventListener("change", fillTargets);
  $("cover-edit-target").addEventListener("change", invalidatePreview);
  $("cover-edit-preview-btn").addEventListener("click", preview);
  $("cover-edit-apply-btn").addEventListener("click", apply);

  // Artist-/Album-/Trackdaten werden asynchron geladen. Beim Öffnen des
  // Cover-Tabs deshalb die bereits befüllten Pickers erneut auslesen.
  $("md-tabs")?.addEventListener("click", (event) => {
    if (event.target.closest('[data-md-tab="cover"]')) {
      window.setTimeout(fillTargets, 0);
    }
  });
  fillTargets();
})();
