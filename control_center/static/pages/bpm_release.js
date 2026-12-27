// Music Intelligence › BPM Analyzer › Freigabe-Panel
//
// Gemeinsamer Weg vor jedem Schreiben von BPM-Werten:
//   1. Vorschau im Seitenpanel: jeder Track mit bisherigem und neuem Wert
//   2. eigene Bestätigung (ccConfirm) unmittelbar vor dem Absenden
// Diese Datei sendet selbst nichts. Welche Tracks und Werte gezeigt werden und welcher
// Endpunkt sie erhält, legt der Aufrufer fest; geprüft wird jeder Auftrag auf dem Server.

// goOn: „Danach den nächsten Track öffnen“, gemerkt bis zum Neuladen der Seite.
const _brel = { current: null, returnTo: null, asking: false, goOn: false };

function _brelEl(id) { return document.getElementById(id); }
function _brelPanel() {
  const Offcanvas = window.tabler && window.tabler.Offcanvas;
  return Offcanvas ? Offcanvas.getOrCreateInstance(_brelEl("bpm-apply-panel")) : null;
}
function _brelName(row) { return `${row.artist || "–"} – ${row.title || "–"}`; }
function _brelBefore(v) { return v == null ? "kein gültiger Wert" : `${v} BPM`; }
function _brelAfter(v) { return v == null ? "ohne BPM-Tag" : v === "–" ? v : `${v} BPM`; }

// Ein Aufrufer, der selbst ein Panel war (Track-Details), kommt nach „Zurück“ wieder (reopen);
// nach dem Absenden geht der Fokus an dessen Auslöser (back) oder, wenn gewünscht, weiter zum
// nächsten Track (next). Gilt nur für die nächste Freigabe.
function _brelReturnTo(reopen, back, next) { _brel.returnTo = reopen ? { reopen, back, next } : null; }

/**
 * Öffnet Schritt 1.
 * o.title    Überschrift des Panels
 * o.notice   HTML über der Liste (vom Aufrufer escaped)
 * o.items    [{ row, before, after, info }]; row braucht track_id, artist, title, album, rel
 * o.pick     true: einzelne Tracks lassen sich abwählen
 * o.check    Text eines Pflicht-Häkchens; ohne Angabe gibt es keines
 * o.confirmText  zusätzlicher Satz für Schritt 2
 * o.wording(items)  optional { title, text, label } für Schritt 2, wenn kein neuer Wert entsteht
 * o.note     optional { heads, foot }: reiner Vermerk, es wird keine Musikdatei geschrieben (braucht wording)
 * o.send(items)  sendet die bestätigten Tracks; Ergebnis false: nicht gestartet
 */
function _brelOpen(o) {
  const returnTo = _brel.returnTo;
  _brel.returnTo = null;
  if (!o.items.length) return;
  _brel.current = { ...o, skip: new Set(), reopen: returnTo?.reopen, next: returnTo?.next, back: returnTo?.back || ccRememberFocus() };
  _brelEl("bpm-apply-title").textContent = o.title;
  const rows = o.items.map(({ row, before, after, info }) => `<tr>
      ${o.pick ? `<td><input type="checkbox" class="form-check-input brel-pick" data-id="${_escapeHtml(row.track_id)}"
        aria-label="${_escapeHtml(_brelName(row))} auswählen" checked></td>` : ""}
      <td><div>${_escapeHtml(_brelName(row))}</div><div class="text-secondary small text-break">${_escapeHtml(row.album || "–")} · ${_escapeHtml(row.rel)}</div></td>
      <td class="text-nowrap">${_escapeHtml(_brelBefore(before))}</td>
      <td class="text-nowrap"><strong>${_escapeHtml(_brelAfter(after))}</strong></td>
      <td class="d-none d-sm-table-cell text-secondary small">${_escapeHtml(info || "")}</td></tr>`).join("");
  _brelEl("bpm-apply-body").innerHTML = `<div class="subheader mb-2">Schritt 1 von 2 · Vorschau, noch nichts ${o.note ? "gespeichert" : "geschrieben"}</div>
    ${o.notice || ""}
    <div class="table-responsive"><table class="table table-vcenter"><thead><tr>${o.pick ? "<th></th>" : ""}<th>Track</th><th>${_escapeHtml(o.note ? o.note.heads[0] : "Bisher")}</th><th>${_escapeHtml(o.note ? o.note.heads[1] : "Neu")}</th>
      <th class="d-none d-sm-table-cell">Grundlage</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${o.check ? `<label class="form-check mt-3"><input type="checkbox" id="bpm-apply-check" class="form-check-input"><span class="form-check-label">${_escapeHtml(o.check)}</span></label>` : ""}
    ${returnTo?.next ? `<label class="form-check mt-3"><input type="checkbox" id="bpm-apply-next" class="form-check-input"${_brel.goOn ? " checked" : ""}><span class="form-check-label">Danach den nächsten Track öffnen</span></label>` : ""}
    <p class="text-secondary small mt-3 mb-0">${_escapeHtml(o.note ? o.note.foot : "Vor jeder Änderung wird ein Backup außerhalb der Bibliothek angelegt. Es wird nur das Tempo-Atom geschrieben, das Audio bleibt unverändert.")}</p>`;
  _brelSync();
  _brelPanel()?.show();
}

function _brelChosen() {
  const c = _brel.current;
  return c ? c.items.filter(({ row }) => !c.skip.has(row.track_id)) : [];
}

function _brelSync() {
  const c = _brel.current;
  const btn = _brelEl("bpm-apply-confirm");
  const n = _brelChosen().length;
  btn.textContent = c && c.pick ? `Weiter mit ${n} Track${n === 1 ? "" : "s"}` : "Weiter zur Bestätigung";
  btn.disabled = !c || !n || Boolean(c.check && !_brelEl("bpm-apply-check").checked);
}

// Blendet das Panel aus, ohne die Freigabe zu verwerfen, und wartet auf das Ende der Animation.
function _brelPause(c) {
  const panel = _brelPanel();
  if (!panel) return Promise.resolve();
  return new Promise((resolve) => { c.paused = resolve; panel.hide(); });
}

// Schritt 2: Frage und Folge nennen, dann erst senden. Das Panel macht dem Dialog Platz,
// weil sich beide sonst den Fokus streitig machen und Escape nicht mehr wirkt.
async function _brelConfirm() {
  const c = _brel.current;
  const items = _brelChosen();
  if (!c || !items.length || _brel.asking || _bpm.busy) return;
  if (c.check && !_brelEl("bpm-apply-check").checked) return;
  const [first] = items;
  const replaced = items.filter(({ before }) => before != null).length;
  const text = items.length === 1
    ? `${_brelName(first.row)}: ${_brelBefore(first.before)} → ${_brelAfter(first.after)}.`
    : `${items.length} Musikdateien erhalten einen neuen BPM-Wert${replaced ? `, ${replaced} vorhandene Werte werden ersetzt` : ""}.`;
  const words = c.wording ? c.wording(items) : {
    title: items.length === 1 ? `${first.after} BPM in die Musikdatei schreiben?` : `${items.length} BPM-Werte in die Musikdateien schreiben?`,
    text, label: items.length === 1 ? `${first.after} BPM schreiben` : `${items.length} Werte schreiben`,
  };
  _brel.asking = true;
  await _brelPause(c);
  const sure = await ccConfirm({
    title: words.title,
    text: `${words.text}${c.confirmText ? ` ${c.confirmText}` : ""}${c.note ? "" : " Backup und Journal werden angelegt."}`,
    confirmLabel: words.label, danger: !c.note,
  });
  _brel.asking = false;
  // Während der Frage kann ein anderer Job gestartet worden sein.
  if (!sure || _bpm.busy) { _brelPanel()?.show(); return; }
  _brel.current = null;
  c.back();
  const started = await c.send(items);
  if (started && c.next && _brel.goOn) { c.next(); return; }
  // Lädt send() die Liste neu, ist der Auslöser neu gezeichnet und der Fokus sonst verloren.
  if (document.activeElement === document.body) c.back();
}

function _brelBind() {
  _brelEl("bpm-apply-confirm").addEventListener("click", _brelConfirm);
  _brelEl("bpm-apply-body").addEventListener("change", (ev) => {
    const c = _brel.current;
    if (!c) return;
    if (ev.target.id === "bpm-apply-next") _brel.goOn = ev.target.checked;
    if (ev.target.classList.contains("brel-pick")) {
      ev.target.checked ? c.skip.delete(ev.target.dataset.id) : c.skip.add(ev.target.dataset.id);
    }
    _brelSync();
  });
  // Geschlossen ohne Senden: zurück zu den Track-Details oder zum auslösenden Knopf.
  _brelEl("bpm-apply-panel").addEventListener("hidden.bs.offcanvas", () => {
    const c = _brel.current;
    if (!c) return;
    if (c.paused) { const resume = c.paused; c.paused = null; resume(); return; }
    _brel.current = null;
    if (c.reopen) c.reopen(); else c.back();
  });
}

_brelBind();
