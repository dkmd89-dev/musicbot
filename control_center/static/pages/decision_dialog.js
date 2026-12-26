// control_center/static/pages/decision_dialog.js
// Gemeinsamer Entscheidungsdialog aller Mapping-Befunde im Seitenpanel (mapping_list.js).
// Empfehlung, Optionen, Vorher/Nachher und Begründungspflicht kommen fertig aus dem Backend
// (`decision_dialog` am Befund); hier wird nichts bewertet. Die empfohlene Option ist
// vorausgewählt, ausgeführt wird immer erst auf Knopfdruck.
(function () {
  "use strict";

  const CHECKS_API = "/api/v1/admin/mapping-checks";
  const GENRE_API = "/api/v1/admin/genre-analysis";
  const { panel, esc } = ccList;

  const SEVERITY = { error: ["error", "Fehler"], warning: ["warn", "Warnung"], info: ["neutral", "Hinweis"] };
  const CONFIDENCE = {
    rule: ["ok", "Regelbasiert"], heuristic: ["warn", "Anhaltspunkt, keine feste Regel"],
    fallback: ["neutral", "Fallback – keine Regel trifft zu"], none: ["neutral", "Keine Empfehlung aus den Daten"],
  };
  const BADGES = {
    "★ Empfohlen": ["teal", "check"], Neutral: ["secondary", "info"], Temporär: ["blue", "history"],
    Vorsicht: ["yellow", "alert"], Destruktiv: ["red", "trash"],
  };
  // Nur diese Wege speichern eine Begründung; Editoren und Links fragen selbst danach.
  const WITH_REASON = ["execute", "genre-decision", "solution"];

  let ctx = null;  // { finding, dialog, selected, back, reload, done, edit, solve, undo }

  const badge = (text) => {
    const [color, icon] = BADGES[text] || BADGES.Neutral;
    return `<span class="badge bg-${color}-lt">${ccIcon(icon, "icon-sm me-1")}${esc(text)}</span>`;
  };
  const selected = () => ctx.dialog.options.find((option) => option.id === ctx.selected);
  const recommended = () => ctx.dialog.options.find((option) => option.id === ctx.dialog.recommended_option_id);

  // ── Darstellung ────────────────────────────────────────────────────────

  function headHtml({ severity, finding_type: type, sources, etag }) {
    return `<div class="d-flex flex-wrap gap-2 align-items-center mb-2">${ccStatusBadge(...(SEVERITY[severity] || SEVERITY.warning))}
        <span class="text-break">${esc(type)}</span></div>
      ${ctx.finding.message ? `<p class="text-break mb-2">${esc(ctx.finding.message)}</p>` : ""}
      <div class="text-secondary small text-break mb-3">Quellen: ${esc(sources.join(", ") || "–")} · Stand (ETag): <code>${esc(etag.slice(0, 12))}</code></div>`;
  }

  function recommendationHtml({ confidence, reason, rule_trace: trace }) {
    return `<section class="cc-genre-solution cc-genre-solution-best mb-3" aria-labelledby="decision-recommended">
      <div class="d-flex flex-wrap gap-2 align-items-center mb-1"><h4 class="mb-0" id="decision-recommended">★ Empfohlene Option</h4>
        ${ccStatusBadge(...(CONFIDENCE[confidence] || CONFIDENCE.none))}</div>
      <div class="fw-bold text-break">${esc(recommended().label)}</div><p class="mb-2 text-break">${esc(reason)}</p>
      <details class="small"><summary>Geprüft wurde (${trace.length})</summary>
        <ol class="mb-0 mt-1 ps-3">${trace.map((step) => `<li class="text-break">${esc(step)}</li>`).join("")}</ol></details>
      <div class="text-secondary small mt-2">Nur ein Vorschlag: Ohne deine Bestätigung wird nichts ausgeführt.</div></section>`;
  }

  function optionHtml(option, index) {
    const active = option.id === ctx.selected;
    return `<label class="cc-genre-solution cc-decision-option d-flex gap-2${option.blocked ? " cc-decision-blocked" : ""}">
      <input type="radio" class="form-check-input flex-shrink-0 mt-1" name="decision-option" id="decision-option-${index}" value="${esc(option.id)}"${active ? " checked" : ""}${option.blocked ? " disabled" : ""}>
      <span class="min-w-0 flex-fill"><span class="d-flex flex-wrap gap-2 align-items-center"><strong class="text-break">${esc(option.label)}</strong>${badge(option.badge)}</span>
        <span class="d-block text-secondary small text-break mt-1">${esc(option.effect)}</span>
        ${option.blocked ? `<span class="d-block small text-warning text-break mt-1">${ccIcon("lock", "icon-sm me-1")}Derzeit nicht möglich: ${esc(option.blocked)}</span>` : ""}</span></label>`;
  }

  function diffHtml({ diff }) {
    const side = (title, text, cls) => `<div class="col-sm-6"><div class="cc-genre-solution h-100"><div class="subheader mb-1">${title}</div>
      <div class="text-break${cls}">${esc(text || "–")}</div></div></div>`;
    return `<div class="row g-2">${side("Vorher", diff.before, "")}${side("Nachher", diff.after, " fw-bold")}</div>`;
  }

  const saveLabel = () => (ctx.selected === ctx.dialog.recommended_option_id ? "Empfohlene Option übernehmen" : "Ausgewählte Option ausführen");
  const $ = (id) => document.getElementById(id);

  // Teile, die von der gewählten Option abhängen. Die Optionen selbst bleiben stehen, damit der Fokus erhalten bleibt.
  function sync() {
    const option = selected();
    $("decision-diff").innerHTML = diffHtml(option);
    $("decision-reason-block").hidden = !WITH_REASON.includes(option.run.via);
    $("decision-reason-label").textContent = `Begründung (${option.requires_reason ? "Pflichtfeld" : "optional"})`;
    $("decision-reason").required = option.requires_reason;
    markReason(false);
    $("list-panel-save-label").textContent = saveLabel();
  }

  function markReason(missing) {
    $("decision-reason").classList.toggle("is-invalid", missing);
    $("decision-reason").setAttribute("aria-invalid", String(missing));
    $("decision-reason-error").textContent = missing ? "Diese Option verlangt eine Begründung." : "";
  }

  // opts: { finding (mit decision_dialog), select, reason, notice, back(),
  //         reload() → aktueller Befund oder undefined, done(result) nach dem Schreiben,
  //         edit(editor) eigener Editor statt der Artist-Details, solve(option, reason) Vorschau der Genre-Analyse, undo() Rücknahme einer Genre-Entscheidung }
  function open(opts) {
    const dialog = opts.finding.decision_dialog;
    if (!dialog) return;
    ctx = { ...opts, dialog, selected: dialog.recommended_option_id };
    if (dialog.options.some((option) => option.id === opts.select && !option.blocked)) ctx.selected = opts.select;
    const mine = ctx;
    // Als „Feld“ gemeldet, damit das Panel eine geänderte Auswahl als ungespeicherte Eingabe erkennt.
    const choice = { id: "decision", get items() { return [mine.selected]; }, addPending: () => true };
    panel.open({
      sub: "Entscheidung", title: dialog.subject, notice: opts.notice, fields: [choice],
      saveLabel: saveLabel(), closeLabel: "Zurück", back: opts.back, save: submit,
      html: `${headHtml(dialog)}${recommendationHtml(dialog)}
        <fieldset class="mb-3"><legend class="h4 mb-2">Optionen</legend>${dialog.options.map(optionHtml).join("")}</fieldset>
        <h4 class="mb-2">Vorher und Nachher</h4><div class="mb-3" id="decision-diff" aria-live="polite"></div>
        <div class="mb-3" id="decision-reason-block"><label class="form-label" for="decision-reason" id="decision-reason-label"></label>
          <textarea class="form-control" id="decision-reason" rows="2" maxlength="500" aria-describedby="decision-reason-error">${esc(opts.reason || "")}</textarea>
          <div class="cc-field-error" id="decision-reason-error" role="alert"></div></div>
        <div class="text-secondary small">${ccIcon("lock", "icon-sm me-1")}Haben sich die Quelldateien seit der Anzeige geändert, wird nichts geschrieben und der aktuelle Stand gezeigt.</div>`,
    });
    sync();
  }

  // ── Ausführen ──────────────────────────────────────────────────────────

  function submit() {
    const option = selected();
    const reason = WITH_REASON.includes(option.run.via) ? panel.value("decision-reason") : "";
    if (option.requires_reason && !reason) {
      markReason(true);
      $("decision-reason").focus();
      return undefined;
    }
    const { run } = option;
    if (run.via === "none") { panel.close(); return undefined; }
    if (run.via === "link") { panel.force = true; panel.current.save = null; window.location.href = apiUrl(run.link); return undefined; }
    if (run.via === "artist-editor" && ctx.edit) { ctx.edit(run.editor); return undefined; }
    if (run.via === "artist-editor") { window.ccArtistDetail?.open(ctx.dialog.subject, { onChange: ctx.done, edit: run.editor }); return undefined; }
    if (run.via === "solution") return ctx.solve(option, reason);
    const { finding, dialog } = ctx;
    return write(run.via === "genre-decision"
      ? () => ccApi("POST", `${GENRE_API}/decision`, { check: finding.check, key: finding.key, reason: run.reason, note: reason, etag: dialog.etag })
      : () => ccApi("POST", `${CHECKS_API}/decision`, { check: finding.check, key: finding.key, option_id: option.id, etag: dialog.etag, reason }),
    reason);
  }

  // Erfolg meldet erst die Antwort. Bei einem Änderungskonflikt erscheint der aktuelle Befund mit
  // erhaltener Eingabe; geschrieben wird erst nach erneuter Bestätigung.
  async function write(request, reason) {
    if (panel.busy) return;
    const mine = ctx;
    panel.setBusy(true);
    let result;
    try {
      result = await request();
    } catch (err) {
      panel.setBusy(false);
      if (err.status === 401) return;
      if (err.status !== 409) { ccToast("error", "Entscheidung nicht ausgeführt", err.message || "Unbekannter Fehler"); return; }
      ccToast("warning", "Änderungskonflikt", "Die Daten wurden zwischenzeitlich geändert. Es wurde nichts überschrieben.");
      const fresh = await mine.reload?.();
      if (fresh?.decision_dialog) {
        open({ ...mine, finding: fresh, select: mine.selected, reason,
          notice: "Die Daten wurden zwischenzeitlich geändert. Hier steht der aktuelle Stand; bitte prüfen und erneut bestätigen." });
      } else {
        panel.close();
      }
      return;
    }
    panel.setBusy(false);
    const undo = mine.undo && result?.changed ? { label: "Rückgängig", run: () => void mine.undo() } : undefined;
    ccToast("ok", result?.changed === false ? "Nichts zu ändern" : result?.restart_required ? "Option ausgeführt" : "Entscheidung gespeichert",
      [result?.restart_required || result?.changed === false ? result.message : "Keine Mapping-Datei wurde geändert.",
        result?.restart_required && result.backup ? `Backup: ${result.backup}.` : "",
        result?.restart_required ? "Wirkt erst nach einem Bot-Neustart." : ""].filter(Boolean).join(" "), undo);
    if (!mine.back) panel.close();
    await mine.done?.(result);
  }

  $("list-panel-body")?.addEventListener("change", (event) => {
    if (event.target.name !== "decision-option" || !ctx) return;
    ctx.selected = event.target.value;
    sync();
  });
  $("list-panel-body")?.addEventListener("input", (event) => { if (event.target.id === "decision-reason") markReason(false); });

  // ── Offene Befunde in den Verwaltungslisten ────────────────────────────

  // Lädt die Befunde der Konsistenzprüfung und ordnet sie den Zeilen einer Liste über den Betreff zu.
  // `checks` begrenzt auf die Regeln der Seite. Die Seite bietet dafür die Zeilenaktion an und zeichnet neu.
  //   const findings = ccDecisionDialog.watch({ checks: /^auto_learned_/, list: () => list });
  //   actions: (item) => [...findings.actions([item.artist]), …]
  function watch({ checks, list }) {
    const fold = (value) => String(value ?? "").toLocaleLowerCase("de-DE");
    let bySubject = new Map();

    async function load() {
      try {
        const data = await ccApi("GET", `${CHECKS_API}/consistency`);
        bySubject = new Map();
        data.findings.filter((f) => checks.test(f.check) && !f.whitelisted && f.decision_dialog).forEach((finding) => {
          const key = fold(finding.subject || finding.key);
          bySubject.set(key, [...(bySubject.get(key) || []), finding]);
        });
      } catch (err) {
        // Ohne Admin-Rolle gibt es keine Befunde; die Liste selbst bleibt nutzbar.
        if (err.status !== 401 && err.status !== 403) ccToast("warning", "Offene Befunde nicht ladbar", err.message);
        return;
      }
      list().render();
    }

    const of = (names) => [...new Set(names.map(fold))].flatMap((name) => bySubject.get(name) || []);
    const same = (finding) => of([finding.subject || finding.key]).find((f) => f.check === finding.check && f.key === finding.key);
    checkAuth().then((who) => { if (who) load(); });
    // Jede Änderung, auch über die vorhandenen Editoren, kann einen Befund auflösen.
    document.addEventListener("cc:written", load);
    return {
      actions: (names) => (of(names).length ? [{ id: "decide", icon: "alert", label: "Befund entscheiden", tone: "warning", text: "Entscheiden" }] : []),
      open(names) {
        const [finding] = of(names);
        if (!finding) return;
        const reload = async () => { await Promise.all([load(), list().load()]); return same(finding); };
        open({ finding, reload, done: () => list().load() });
      },
    };
  }

  window.ccDecisionDialog = { open, watch };
})();
