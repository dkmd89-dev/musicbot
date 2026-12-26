// control_center/static/pages/mappings_alias_delete.js
// Genre-Aliase: einen einzelnen Alias entfernen. Vorher zeigt das Backend, wohin die
// Schreibweise danach auflöst und wer betroffen ist; diese Datei fasst das zusammen,
// holt die Bestätigung und lädt Liste und Runtime-Status neu.
(function () {
  "use strict";

  const API = "/api/v1/admin/mappings/genre-aliases";
  const root = document.getElementById("mappings-root");
  if (!root) return;
  let busy = false;

  const OUTCOMES = {
    same: (i) => `„${i.key}“ löst danach weiterhin zu „${i.after}“ auf.`,
    case_only: (i) => `„${i.key}“ löst danach zu „${i.after}“ auf (nur andere Groß-/Kleinschreibung).`,
    other_genre: (i) => `Achtung: „${i.key}“ löst danach zu „${i.after}“ statt „${i.canonical}“ auf.`,
    unresolved: (i) => `Achtung: „${i.key}“ bleibt danach unaufgelöst („${i.after}“).`,
  };

  function describe(impact) {
    const lines = [`Entfernt wird nur dieser Alias; das Zielgenre „${impact.canonical}“ bleibt.`, OUTCOMES[impact.outcome](impact)];
    if (impact.pipeline_before !== impact.pipeline_after) {
      lines.push(`Neue Downloads mit diesem Tag: bisher „${impact.pipeline_before}“, danach „${impact.pipeline_after}“.`);
    }
    if (impact.tracks === null) lines.push("Navidrome ist nicht lesbar: betroffene Tracks sind unbekannt.");
    else if (impact.tracks) {
      lines.push(`${impact.tracks.toLocaleString("de-DE")} Tracks in Navidrome tragen diesen Tag (${impact.artists.slice(0, 5).join(", ")}). Ihre Tags werden nicht geändert.`);
    } else lines.push("Kein Track in Navidrome trägt diesen Tag.");
    const refs = [...impact.manual_artists, ...impact.learned_artists, ...impact.channels];
    if (refs.length) lines.push(`Als Genre verwendet bei: ${refs.slice(0, 5).join(", ")}${refs.length > 5 ? ` (+${refs.length - 5})` : ""}.`);
    if (impact.filtered) lines.push("Der Name steht außerdem im Genre-Filter.");
    lines.push("Wirkt erst nach einem Bot-Neustart.", impact.comment_warning);
    return lines.join(" ");
  }

  const reload = () => window.ccMappingsPage.reloadType("genre-aliases");

  async function remove(key) {
    if (busy) return;
    busy = true;
    try {
      const impact = await ccApi("GET", `${API}/removal-preview?key=${encodeURIComponent(key)}`);
      const reason = await ccPrompt({
        title: `Alias „${impact.key}“ entfernen?`, text: describe(impact), label: "Begründung", required: true,
        confirmLabel: impact.requires_acknowledgement ? "Trotzdem entfernen" : "Entfernen", danger: true,
      });
      if (reason === null) return;
      const query = new URLSearchParams({ key, etag: impact.etag, acknowledged: String(impact.requires_acknowledgement) });
      const result = await ccApi("DELETE", `${API}?${query}`, { reason });
      ccToast("ok", "Alias entfernt – Neustart erforderlich", result.message);
      await reload();
    } catch (err) {
      if (err.status === 401) return;
      if (err.status === 409 || err.status === 404) {
        ccToast("warning", "Änderungskonflikt", "Die Daten wurden zwischenzeitlich geändert. Es wurde nichts entfernt; der aktuelle Stand wird geladen.");
        await reload();
      } else {
        ccToast("error", "Entfernen fehlgeschlagen", err.message || "Unbekannter Fehler");
      }
    } finally {
      busy = false;
    }
  }

  root.addEventListener("click", (event) => {
    const button = event.target.closest('[data-action="alias-delete"]');
    if (button) remove(button.dataset.key);
  });
})();
