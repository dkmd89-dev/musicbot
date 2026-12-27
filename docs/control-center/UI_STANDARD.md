# Control Center — UI-Standard

**Status:** CURRENT (gemeinsam festgelegt 2026-09-28, abgeleitet aus Entwurf D)
**Referenz-Mockup:** `docs/designs/control-center-ui/layout-d-mischung.html`
**Ausgangslage:** `docs/audits/CONTROL_CENTER_UI_INVENTORY_2026-09-28.md` (Befunde U1–U18)

Verbindlich für jede Änderung an `control_center/templates/` und
`control_center/static/`. Ziel: alle Seiten auf einen gemeinsamen
Production-Stand bringen — **keine neue Architektur**.

---

## 1. Grundregeln

1. **Tabler 1.5.1 (lokal vendored) + Vanilla JS + Jinja2.** Keine neuen
   Frameworks, keine Build-Schritte, keine zusätzlichen CDNs.
2. **Nur bestehende API.** Die UI zeigt nur, was ein vorhandener Endpunkt
   liefert. Neue Anzeigen, die neue Backend-Felder brauchen, sind eigene
   Feature-Entscheidungen, kein Polieren.
3. **Tabler-Klassen zuerst.** Eigenes CSS nur, wenn Tabler es nicht kann;
   dann in `static/common.css` mit Präfix `cc-` und Kommentar warum.
4. **Kein Inline-`style="…"`** in neuem Code. Ausnahme: dynamische Breite
   von Fortschrittsbalken (`style="width: 62%"`).
5. **Rückwärtskompatibel migrieren.** Alte `common.css`-Klassen und
   `common.js`-Funktionen bleiben, bis keine Seite sie mehr nutzt; Entfernen
   erst nach Aufrufer-Prüfung (CLAUDE.md §20).
6. **Sicherheit bleibt:** jeder freie Text durch `_escapeHtml()`, jede
   URL durch `apiUrl()` (Subpath-Betrieb), keine Secrets in der UI oder
   im Browser-Log.

## 2. Theme & Farben

| Punkt | Festlegung |
|---|---|
| Standard-Theme | **dunkel** (`<html data-bs-theme="dark">`) |
| Umschalter | Header rechts, Icon Sonne/Mond; Wahl pro Browser in `localStorage["cc-theme"]` (`"light"`/`"dark"`), Zugriff immer in `try/catch`; wird vor dem ersten Rendern im `<head>` gesetzt (kein Aufblitzen) |
| Akzentfarbe | **Türkis** `#0ca678` — einmalig als `--tblr-primary` in `common.css` gesetzt; im Code nur `btn-primary`, `bg-teal`, `bg-teal-lt`, `text-teal` |
| Sidebar | immer dunkel (`data-bs-theme="dark"` auf `<aside>`), unabhängig vom Seiten-Theme |

### Status-Farben (ersetzt U9 — einziges Mapping)

| Bedeutung | Tabler-Farbe | Badge | Punkt |
|---|---|---|---|
| ok / fertig / erfolgreich | `green` | `bg-green-lt` | `status-dot status-green` |
| läuft / aktiv | `teal` | `bg-teal-lt` | `status-dot status-dot-animated status-teal` |
| Warnung / prüfen / unvollständig | `yellow` | `bg-yellow-lt` | `status-dot status-yellow` |
| Fehler / fehlgeschlagen / kritisch | `red` | `bg-red-lt` | `status-dot status-red` |
| Metadaten-/Verarbeitungsschritt | `purple` | `bg-purple-lt` | – |
| durch manuelle Priorität übersteuert (`override`) | `blue` | `bg-blue-lt` | – |
| neutral / Duplikat / abgebrochen / wartend | `secondary` | `bg-secondary-lt` | `status-dot status-secondary` |

Zuordnung vorhandener Werte:

| Quelle | Werte → Farbe |
|---|---|
| `JobStatus` | `PENDING`→secondary, `RUNNING`→teal, `SUCCEEDED`→green, `FAILED`→red, `CANCELLED`→secondary |
| Download-Verlauf `status` | `success`→green, `failed`→red, `cancelled`→secondary; Duplikat→secondary |
| Finding-Schwere | `CRITICAL`/`ERROR`→red, `WARNING`/`SUSPECTED`→yellow, `INFO`→secondary |
| Health-Score | `EXCELLENT`/`GOOD`→green, `FAIR`→yellow, `POOR`/`CRITICAL`→red |
| Repair-Ergebnis | `SUCCESS`→green, `UNRESOLVED`/`SKIPPED`→yellow, `FAILED`→red |

Badges enthalten immer **Icon + Text** — Farbe allein trägt nie die Information.

## 3. Icons (ersetzt Emojis, U11)

- **Tabler Icons (outline)** als Inline-SVG-Sprite in `_base.html`
  (`<symbol id="i-…">`), Verwendung `<svg class="icon"><use href="#i-download"/></svg>`.
- Keine Emojis in Navigation, Seiten-/Kartentiteln, Buttons oder Badges.
  Emojis, die aus **Daten** kommen (z. B. Log-Zeilen `🧩 [JOB …]`), bleiben unverändert.
- Icon-Buttons ohne Text brauchen `title` **und** `aria-label`.

Feste Zuordnung (Auszug, erweiterbar im Sprite):

| Zweck | Icon-ID | | Zweck | Icon-ID |
|---|---|---|---|---|
| Overview | `i-home` | | Abbrechen/Schließen | `i-x` |
| Downloads | `i-download` | | Erneut versuchen | `i-refresh` |
| Library | `i-books` | | Erfolg | `i-check` |
| Statistics | `i-chart` | | Fehler/Warnung | `i-alert` |
| Navidrome | `i-headphones` | | Suche | `i-search` |
| Health | `i-health` | | URL | `i-link` |
| Logs/Logger | `i-logs` | | Metadaten | `i-tag` |
| Administration | `i-settings` | | Duplikat | `i-copy` |
| Abmelden | `i-logout` | | Verlauf | `i-history` |
| Leerzustand | `i-inbox` | | Theme | `i-sun` / `i-moon` |

## 4. Shell (`_base.html`)

- `navbar-vertical` links, dunkel, Marke „MusicBot“ mit `i-music`-Avatar.
- Navigationspunkte mit Icon + Titel. **Zähler** (`badge badge-sm position-static ms-auto`)
  sind vorerst **nicht** Teil der Shell (Entscheidung CC-UI-1, 2026-09-28): sie
  bräuchten auf jeder Seite zusätzliche API-Abfragen. Eine Seite darf sie später
  nur ergänzen, wenn der Wert bereits aus einer vorhandenen API kommt.
- **Verwaltungsbereiche** (Gruppe *Maintenance*, nach Health): **Genre-Verwaltung** (`/mappings`, `i-tag`), **Artist-Identität** (`/artist-identity`, `i-users`), **Auto Learn** (`/auto-learn`, `i-dna`), **Mapping Checks** (`/mapping-checks`, `i-check`). Je Bereich ein Eintrag **ohne Unterpunkte**; die Unterseiten sind Reiter im Seitenkopf (`_area_header.html`: kompakter Kopf **ohne** Pretitle, Titel mit Beschreibung, daneben „Neu laden“, dann Reiter als Links mit `aria-current="page"`; unter `md` entfallen Beschreibung, Knopftext und Reitersymbole). Neue Unterseiten kommen als Reiter dazu, nicht in die Sidebar.
- **Music Intelligence** ist eine eigene Gruppe (Überschrift wie *Maintenance*) mit **BPM Analyzer** (`/bpm-analyzer`, Icon `i-metronome`, Pretitle „Music Intelligence“), **Discover** (`/discover`, `i-compass`; Reiter Entdecken, Playlists, Sammlung; Künstlerprofile über den Knopf im Seitenkopf). BPM ist kein Health-Reiter.
- Administration unten abgesetzt (`mt-3`).
- Header (auf dem Handy einzeilig: Menü, Theme, Abmelden; Titel und Benutzer erst ab `md`/`sm`): links Kontext „Control Center“, rechts Theme-Umschalter,
  Benutzer (Avatar + Name + Rollen-Badge `bg-purple-lt`), Abmelden
  (`btn-ghost-secondary` + `i-logout`).
- Views `loading-view` / `login-view` / `error-view` bleiben (Verhalten unverändert).

## 5. Seitenaufbau

```html
<div class="page-header d-print-none">
  <div class="container-xl"><div class="row g-2 align-items-center">
    <div class="col-12 col-md">
      <div class="page-pretitle">Bereich</div>
      <h2 class="page-title"><svg class="icon me-2 text-teal"><use href="#i-…"/></svg>Titel</h2>
    </div>
    <div class="col-12 col-md-auto ms-md-auto"><div class="btn-list"><!-- Seitenaktionen --></div></div>
  </div></div>
</div>
<div class="page-body"><div class="container-xl"> … </div></div>
```

- `page-pretitle` = Gruppe (Musik, System, Verwaltung); Titel = Name im Menü. Ausnahme: Die Verwaltungsbereiche (§4) haben keinen Pretitle.
- Abschnittsüberschriften außerhalb von Karten:
  `<h3 class="text-uppercase text-secondary fs-5 mb-2">`.
- Raster: `row row-cards`; Karten-Gruppen stapeln auf dem Handy.

## 6. Komponenten

| Zweck | Standard | Ersetzt |
|---|---|---|
| Kennzahlen | `card card-sm` mit `subheader` + Wert, optional `avatar` mit Icon | `kpi-card`, `tile`, `card-compact` (U10) |
| Listen / Verläufe / Übersichten | `table card-table table-vcenter` in `table-responsive`; Titel + Unterzeile (`text-secondary small`) in einer Zelle | `row-list`/`row-item`/`row-count` (U2) |
| Kurze Listen ohne Spalten | `list-group list-group-flush` | `row-list` |
| Schlüssel/Wert-Details | `datagrid` | eigene Grids |
| Mehrere Ansichten einer Karte | `nav nav-tabs card-header-tabs` | – |
| Detailansicht / Formular am Rand | `offcanvas offcanvas-end` | `track-drawer`/`drawer-overlay` (U12) |
| Filter/Suche über Tabellen | `input-icon` + `form-select form-select-sm` im `card-actions`, clientseitig | – |
| Primäraktion je Karte/Seite | genau **ein** `btn btn-primary` | – |
| Zeilenaktionen | `btn btn-sm btn-icon btn-ghost-*` mit Icon | Text-Buttons `small` (U14) |
| Destruktive Aktionen | `btn-ghost-danger` / `btn-danger` + Bestätigungsdialog | – |

Tabellen auf dem Handy: weniger wichtige Spalten mit `d-none d-md-table-cell` ausblenden statt horizontal zu scrollen.

## 7. Zustände (U3/U4/U5)

Jeder Datenbereich hat genau diese drei Zustände:

| Zustand | Markup |
|---|---|
| Laden | `placeholder-glow` mit 2–3 `placeholder`-Zeilen; kurzer Inline-Fall: `spinner-border spinner-border-sm` + „Lädt …“ |
| Leer | `<div class="empty">` mit `empty-icon` (`i-inbox` o. passend), `empty-title`, `empty-subtitle`, optional `empty-action` |
| Fehler | Karte mit `card-status-start bg-danger`, Titel mit `i-alert`, Detail (`HTTP 503` / Meldung aus `{"error":{"message"}}`), Button „Erneut versuchen“ (`i-refresh`) — nur bei 5xx/Netzwerk |
| Keine Berechtigung (403) | `alert alert-warning` „Keine Berechtigung (Rolle reicht nicht).“, kein Retry |
| Nicht angemeldet (401) | wie heute: Wechsel auf `login-view` |

Texte einheitlich: „Lädt …“, „Noch keine …“, „… nicht erreichbar“, „Erneut versuchen“.
Die Status-Semantik von `_loadInto()` (401/403/404/5xx) bleibt; nur die Darstellung wird angeglichen.

## 8. Rückmeldung & Bestätigung (U7/U8)

- **Bestätigung:** kein `confirm()`/`prompt()` in neuem Code (Eingaben über `ccPrompt`). Gemeinsamer Tabler-Dialog
  (`modal modal-blur`, `modal-sm`, `modal-status bg-danger` bei destruktiv):
  Frage als Titel, Folge in einem Satz, Buttons „Zurück“ + Aktion. Betrifft eine Änderung mehrere
  Regeln, zeigt `ccPrompt` mit `html` eine gegliederte Vorschau (`modal-lg`). Nach dem Schließen kehrt
  der Fokus zum Auslöser zurück (`ccRememberFocus`).
- **Rückmeldung nach Aktionen:** Tabler-Toast unten rechts
  (`toast-container position-fixed bottom-0 end-0 p-3`), Icon + Kurztitel +
  optional ein Satz; Erfolg `i-check` teal, Warnung `i-alert` gelb (z. B.
  Änderungskonflikt), Fehler `i-alert` red; Fehler-Toasts bleiben stehen, Warnungen
  verschwinden nach ~8 s, Erfolg nach ~4 s. „Rückgängig“ im Toast (dann ~10 s) nur, wenn das Backend
  den Vorgang wirklich zurücknehmen kann und etwas geschrieben hat; Konflikte meldet es wie jede Schreibaktion.
- Fehler, die einen **Bereich** betreffen, zeigt der Bereich selbst (Abschnitt 7), nicht ein Toast.

**Bekannte Abweichungen im Bestand** (Teilweise implementiert, Finding DOC-12):

| Stelle | Abweichung |
|---|---|
| `static/pages/library_artist_cover.js` | Cover-Einbetten fragt mit `window.confirm()` |
| `static/pages/library_artist_lyrics.js` | Lyrics-Einbetten fragt mit `window.confirm()` |
| `static/common.js` (`ccConfirm`, `ccPrompt`), `static/pages/library_artist.js` | `window.confirm()`/`window.prompt()` nur als Rückfall ohne `window.tabler.Modal` |

## 9. Jobs & Pipeline

Gilt für alle Job-Anzeigen (Downloads, Health/Repair, Library-Aktionen, Logger-Apply).

- **Aktive Jobs als Karte:** Titel + Unterzeile (Typ · Job-ID kurz · Startzeit),
  Status-Badge rechts (Farbe nach Abschnitt 2), Fortschrittsbalken
  `progress progress-sm` + `progress-bar bg-teal`, darüber `message` links und Prozent rechts.
- **Pipeline-Schritte** nur, wenn die Schritte aus vorhandenen Daten
  ableitbar sind (Download: D.12c-Schritte in `message`/`events`):
  `steps steps-counter steps-teal d-none d-md-flex`; auf dem Handy stattdessen
  „Schritt n von m · Name“.
- **Verlauf eines Jobs** (`Job.events`) im Offcanvas als `timeline timeline-simple`.
- Karten-Fuß: links „Verlauf“ (`i-history`), rechts „Abbrechen“ (`btn-ghost-danger`, mit Bestätigung) — nur solange der Job läuft.
- Abgeschlossene Jobs wandern in die Verlaufstabelle der Seite.
- Polling-Intervall und -Logik der Seiten bleiben unverändert.

## 10. Logs im Terminal-Stil

Nur für Logs/Logger: Karte mit Kopf (Dateiname, `i-logs`, optional
Live-Status), Körper `cc-terminal` (Monospace, dunkler Hintergrund auch im
hellen Theme), Zeit grau, Level farbig (INFO teal, OK/SUCCESS green,
WARNING yellow, ERROR/CRITICAL red). Inhalt weiterhin redigiert
(`services/logs/reader.py::redact_secrets()`), frei escaped.

## 11. Responsiv & Barrierefreiheit

- Muss bei **420 px** ohne horizontales Seiten-Scrollen funktionieren (nur Tabellen dürfen intern scrollen).
- Formulare: Eingabe + Button stapeln auf dem Handy (`col-12 col-sm-auto`).
- Jede Eingabe hat `label` oder `aria-label`; Toasts `role="status"`.
- Fokus bleibt in Dialogen/Offcanvas (Tabler/Bootstrap-Standard).

## 12. JavaScript-Konventionen

**Umgesetzt in CC-UI-1 (2026-09-28):** Sprite `templates/_icons.html`, Theme
(dunkel + Umschalter + Türkis), Shell in `_base.html`, Helfer unten in
`static/common.js`, `.cc-terminal` in `static/common.css`. Tests:
`tests/test_control_center_ui_shell.py`.

- Seiten-JS **nur** in `static/pages/<seite>.js` — kein Inline-`<script>`-Block mit Logik im Template (U1).
- Gemeinsame Helfer in `static/common.js`. Die folgenden Helfer
  sind vorhanden (Namen verbindlich); Seiten von Music Intelligence nutzen
  zusätzlich `ccKpi()` und `ccTags()` (§15):

  | Helfer | Zweck |
  |---|---|
  | `ccState.loading(el)`, `ccState.empty(el, title, subtitle, actionHtml?)`, `ccState.error(el, message, retryFn?)` | Zustände nach Abschnitt 7 |
  | `ccApi(method, path, body?)` | `fetch` über `apiUrl()`, `credentials: "same-origin"`, JSON, bei schreibenden Requests `X-Requested-With: XMLHttpRequest`, wirft bei Fehler mit Meldung aus `{"error":{"message"}}`; 401 → `login-view` |
  | `ccConfirm({title, text, confirmLabel, danger}) → Promise<boolean>` | Bestätigungsdialog nach Abschnitt 8 |
  | `ccPrompt({title, text, label, required, confirmLabel, danger}) → Promise<string\|null>` | Bestätigung mit Eingabefeld statt `prompt()` + `confirm()` (ergänzt CC-UI Health); `null` bei Abbruch |
  | `ccToast(kind, title, text?, action?)` | Rückmeldung nach Abschnitt 8; `action` = `{label, run}` für einen Knopf |
  | `ccStatusBadge(kind, label)` | Badge nach Abschnitt 2 (Icon + Text, escaped) |
  | `ccIcon(id, extraClass?)` | SVG-`<use>` für den Sprite |
  | `ccStatusKind(value)` | vorhandener API-Wert → Status-Art nach Abschnitt 2 |
  | `ccState.denied(el)` | Zustand „Keine Berechtigung“ |
  | `ccSetTheme("dark"\|"light")` | Theme setzen + speichern |

  `_loadInto()`, `_escapeHtml()`, `apiUrl()`, `showOnly()`, `showError()` bleiben unverändert; `_loadInto()` darf intern auf `ccState` umgestellt werden, ohne die Signatur zu ändern.
- Keine globalen `onclick="…"` für neuen Code; Event-Listener in der Seiten-JS.

## 13. Zuordnung der Inventur-Befunde

| Befund | Regel |
|---|---|
| U1 Inline-JS | §12 |
| U2 Listen | §6 |
| U3/U4/U5 Zustände | §7 |
| U6 API-Zugriff | §12 `ccApi` |
| U7 `confirm()` | §8 |
| U8 Rückmeldung | §8 |
| U9 Status-Farben | §2 |
| U10 KPI-Kacheln | §6 |
| U11 Seitentitel/Emojis | §3, §5 |
| U12 Drawer | §6 Offcanvas |
| U13 Inline-Styles | §1 Regel 4 |
| U14 Buttons | §6 |
| U15 Logs/Logger | entschieden 2026-09-28: zwei Seiten, gemeinsamer Kopf `_logs_header.html` mit Reitern, ein Sidebar-Eintrag „Logs“ (§10 gilt für beide) |
| U16 `/metadata` | entschieden 2026-09-28: 307-Weiterleitung auf `/library`, Stub-Template entfernt (Library L1) |
| U17 `.row-count` | §6 Tabellen + §11 |
| U18 Dark Mode | §2 |

## 14. Definition of Done je Seiten-PR

```text
[ ] Seite nutzt Shell, Seitenkopf, Komponenten, Zustände, Farben, Icons nach diesem Standard
[ ] kein neues Inline-JS / Inline-Style / confirm() / Emoji im UI-Rahmen
[ ] nur bestehende Endpunkte, API-Verhalten unverändert
[ ] hell + dunkel geprüft, 1400 px + 420 px ohne horizontales Seiten-Scrollen
[ ] Subpath-Betrieb: alle URLs über apiUrl() / base_path
[ ] Tests: tests/test_control_center_ui.py, tests/test_control_center_subpath_ui.py
    + seitenbezogene UI-Tests grün (angepasst nur, wo Markup-Erwartungen sich bewusst ändern)
[ ] nicht mehr genutzte Alt-Klassen notiert (Entfernen erst, wenn keine Seite sie nutzt)
[ ] FINDINGS_INDEX-Zeile „Control Center: uneinheitliche UI“ fortgeschrieben
[ ] Dokumentation nach CLAUDE.md §30 („Welche Dokumente nach einer Änderung“) geprüft
```

## 15. Reihenfolge

„Erledigt“ bezeichnet den Seitenumbau; offene Abweichungen stehen in Abschnitt 8.

1. **CC-UI-1:** Sprite, Theme (dunkel + Umschalter + Türkis), Shell in `_base.html`, Helfer aus §12 in `common.js`/`common.css` — additiv.
2. Seiten: ~~Overview~~ (erledigt 2026-09-28) → ~~Downloads~~ (erledigt 2026-09-28) → ~~Administration~~ (erledigt 2026-09-28) → ~~Health~~ (erledigt 2026-09-28) → ~~Logs/Logger~~ (erledigt 2026-09-28) → ~~Statistics~~ (erledigt 2026-09-28, Music DNA als Blickfang) → Library + Artist-Detail (L1 JS verschoben + `/metadata`-Weiterleitung erledigt 2026-09-28; L2 Übersicht als Metadaten-Werkstatt erledigt 2026-09-28; L3a Artist-Detail-Seitengerüst + Offcanvas erledigt 2026-09-28; L3b Dialoge + Wartung erledigt 2026-09-28; L4 Metadaten-Editor als Seitenpanel erledigt 2026-09-29; L5 Artist-Detail-Übersicht nach Nutzer-Mockup erledigt 2026-09-30 — Kopf mit Health-Ring, Reiter Übersicht/Alben/Tracks/Genre/Duplikate, Album-Karten, Track-Tabelle mit Suche/Paging in `static/pages/library_artist_overview.js`; Artist-Bild/Album-Cover/Navidrome-Sprung optional über die bestehende Navidrome-Suche; Sort-Name, MBID, Typ und Health-Trend des Mockups fehlen bewusst, weil die API sie nicht liefert (Regel 2) — ~~Library + Artist-Detail~~ abgeschlossen) → Navidrome (Nutzerentscheidung 2026-09-28; N1–N5 abgeschlossen 2026-09-29).

   **Navidrome = eigener Musik-Bereich** (Nutzerentscheidung 2026-09-28): Die Seite wird der
   Musik-Bereich des Nutzers mit eigenem Layout in Anlehnung an Symfonium (Cover-Raster, runde
   Artist-Bilder, Album-Ansichten, Player-Leiste) und folgt dem Standard nur in Shell, Theme,
   Icons, Zuständen und Helfern. Die bereits begonnene Artist-Darstellung (Cover, rund) ist
   Ausgangspunkt, nicht Neubau. **Abspielen im Browser ist seit N3–N5 umgesetzt:** Stream-Endpunkt `GET /api/v1/navidrome/stream/{song_id}` (N3, Range-fähig), Player-Leiste + Warteschlange (`static/pages/navidrome_player.js`, N4), Favoriten/Scrobble/Zur Playlist (N5). Credentials bleiben serverseitig (CLAUDE.md §12) — der Browser kennt nur das Session-Cookie.

   **Stufenplan (Nutzerfreigabe 2026-09-29):** N1 Gerüst + Startseite mit Regalen + Raster +
   Suche (erledigt 2026-09-29) → N2 Detailseiten mit Hash-Routing statt Modal (erledigt 2026-09-29) → N3 Stream-API (erledigt 2026-09-29, Endpunkt ohne Player-UI)
   → N4 Player-Leiste (auf der Navidrome-Seite, seit 2026-12-26 auch auf Discover, keine globale Shell-Leiste; erledigt 2026-09-29) → N5 Favoriten
   setzen, Scrobble (damit Browser-Wiedergaben in Statistics zählen), Zur-Playlist-hinzufügen
   (erledigt 2026-09-29; **Navidrome-Ausbau N1–N5 abgeschlossen**).
   Browse/Stream/Favoriten/Scrobble laufen über das in der Bot-Konfiguration hinterlegte
   Navidrome-Konto; Scan bleibt Admin.
3. **Mappings** (Nutzerentscheidung 2026-09-30, Plan `docs/audits/MAPPING_COMPLETION_PLAN_2026-09-30.md`): 5.0 Seitengerüst erledigt 2026-09-30 (Route, Sidebar-Eintrag, `i-arrow-up`/`i-arrow-down`); 5.1 Karten mit Live-Anzahl erledigt 2026-09-30 (`static/pages/mappings.js`, Tests `tests/test_control_center_mappings_page.py`); 5.1b Mockup abgenommen; 5.1c Übersicht mit Tabs, Tabellen, Suche und Paging erledigt 2026-09-30; B2 Schreib-Härtung und B1 Backup/Restore (Backend) erledigt 2026-09-30; 5.2 Editor für Channel-Genre/Aliase/Overrides mit Versionen (`static/pages/mappings_editor.js`, Tests `tests/test_control_center_mappings_editor.py`) erledigt 2026-09-30; 5.3 Editoren Filter (Chip-Liste) und Spezialkanäle (Kategorien mit ↑/↓, Kanäle) erledigt 2026-09-30; B3 Runtime-Status („Angewendet“ / „Neustart nötig“ / „Runtime unbekannt“ / „Bot läuft nicht“, Statusfarben nach §2) erledigt 2026-09-30; B4 YAML-Editor (Rohtext im Offcanvas, `i-code`) erledigt 2026-09-30; Mapping Phase 2 (M6) erledigt 2026-09-30: Tab „Genre-Hierarchie“ (Baumansicht, `i-hierarchy`, `static/pages/mappings_editor_tree.js`, kein YAML-Knopf); 5.4 Abschluss erledigt 2026-09-30 (`mappings_editor.js` in Kern + drei Modus-Dateien aufgeteilt, Rollen-Test für alle 17 Routen, Doku, DRAFT-v13) — **Mappings damit bis auf die Nutzer-Gates G3/G4/G6 abgeschlossen.**
   **Genre-Analyse** (2026-12-24): Reiter in Mapping Checks mit `ccList` und `_list_panel.html`; Direktlinks aus Genre-Aliase/-Hierarchie. Genre-Aliase haben als einzige Mapping-Tabelle eine Entfernen-Aktion in der Zeile (Bestätigungsdialog mit Wirkungsvorschau).
   **Lange Prüflisten in `ccList`** (2026-12-24; Genre-Analyse, Konsistenzprüfung, Auto Learn): optional einklappbare Abschnitte (`groups`), zweite Filterebene (`chips`), Sortierung (`sorts`), Seitengröße (`pageSizes`) und „/“ für die Suche (`slashSearch`). Ein voreingestellt eingeklappter Abschnitt darf keine offenen Befunde enthalten und öffnet sich bei jeder Eingrenzung, damit kein Treffer verborgen bleibt; seine Überschrift bleibt immer sichtbar.
   **Nächster Schritt** (2026-12-25; in Konsistenzprüfung und Auto Learn als Hinweisbox über `ccList.nextStep`/`allClear`): Karte über der Liste mit dem wichtigsten offenen Befund, Grund und einem Knopf; entfällt, wenn nichts offen ist. Eigene leere Listen („alles erledigt“, „Quelle nicht lesbar“) liefert die Seite über `empty` in `ccList`. Beschriftete Zeilenknöpfe nur für die eine vorgeschlagene Aktion, Details bleiben ein Symbolknopf.
   **Lösungskarten** (2026-12-25, bisher nur Genre-Analyse): Hat ein Befund mehrere Auswege, steht im Seitenpanel je Lösung eine Karte `.cc-genre-solution` mit Schritten, Folge und eigenem Knopf statt eines gemeinsamen „Speichern“. „Empfohlen“ und „Entfernt eine Regel“ sind Badges mit Text; eine gesperrte Lösung bleibt lesbar und nennt den Grund.
   **Neustart-Hinweis** (2026-12-24, `mapping_restart_banner.js`, auf allen Mapping-Schreibseiten; `data-files` nennt die Dateien der Seite): Zustand nur aus `…/mappings/status`, nie aus dem Browser. „Angefordert“ und „erfolgt“ sind getrennt; Erfolg meldet erst die neue Startzeit des Bots.
   **Gesammelt löschen** (2026-12-24, Genre-Analyse): Einstiegsleiste über der Liste, Auswahl mit Checkboxen in der Zeile und im `#list-panel` (eine gemeinsame Auswahl), nichts vorausgewählt, eine Bestätigung mit allen Namen und Pflicht-Begründung, ein Schreibvorgang. Nach einem Konflikt beginnt die Auswahl leer.
4. Abschluss: manueller Browser-/Subpath-Durchlauf, Alt-Klassen aufräumen.
5. **Music Intelligence** (2026-12-21, `docs/MUSIC_INTELLIGENCE.md`): Discovery, Smart Playlists, Artist-Karte (seit 2026-12-24 zusammen unter `/discover`), Rückblick, Library-Block auf der Overview. Gemeinsame Helfer `ccKpi()` (Kennzahl-Karte) und `ccTags()` (Schlagworte als Text — Badges bleiben Status vorbehalten). Mehrfachauswahl als „Hinzufügen …“-Liste mit entfernbaren Chips statt `select multiple`; seltene Filter hinter „Weitere Filter“.

   | Seite / Block | Route | Skript | Besonderheit |
   |---|---|---|---|
   | Discover (Rahmen) | `/discover?tab=…` | `discover.js` | Reiter als Links, Zustand in der Adresse (Zurück, Neu laden, Kopieren); gemeinsame Fehleranzeige `_dsError()`, Künstler-Galerie; Bausteine und `.cc-stats`-Karten aus Statistics. Galerien und Vorlagen auf dem Handy seitlich wischbar |
   | Discover → Entdecken | `?tab=recommendations` | `discovery.js`, `discovery_state.js`, `discover_player.js`, `discover_search.js`, `discover_moods.js`, `discover_releases.js` | Schlanke Startseite (Suche, Tagesvorschlag, vier große Einstiege `.cc-dc-tile`, „Für dich“ als eine Reihe mit „Alle anzeigen“); alles Weitere in Ansichten `&view=fuer-dich`, `ungehoert`, `neu`, `kuenstler`, `stoebern` (`_DC_VIEWS`, Zurück-Link `#dc-back`, der Reiter „Entdecken“ führt auf die Startseite). „Neue Musik“ und Stimmungen laden erst beim Öffnen ihrer Ansicht; Verborgenes zählt nicht als gezeigt. Suchfeld auf der Startseite: Treffer als Zeilen, Antippen öffnet das Panel mit ähnlichen Titeln. Offene Abschnitte `.cc-dc-section` ohne Kartenrahmen, Erklärung als Info-Knopf `data-dc-info` mit Tooltip. Karten und Zeilen: höchstens zwei Textzeilen, zwei Badges, eine Hauptaktion und ein Menü (⋮, `strategy: fixed` wegen der scrollenden Reihen); Künstler rund und mit höchstens einem Badge. Badges sind nur der Status und liegen auf dem Bild; keine Hinweise und Symbole je Kachel. Menü (⋮) auf dem Cover, mit Maus beim Überfahren und bei Fokus, sonst immer sichtbar. Künstler ohne Foto zeigen ihren Anfangsbuchstaben (`_dsArtistImg()`). Ein erreichter Zustand („Bereits entdeckt“) ist im Panel ein neutrales Badge (`bg-secondary-lt cc-dx-neutral`), nie ein Knopf und nie türkis oder grün; Panel-Aktionen `.cc-dx-actions` in einer Zeile, unter 576 px die Hauptaktion über den beiden anderen. Aktive Marken getönt mit kräftigem Rand statt weißem Text auf Türkis (Kontrast). Texte sind kurz, nicht abgeschnitten; Gründe und Details stehen im Offcanvas. Zahlen kommen als Feld vom Server, nie aus einem Satz. Play-Knopf mit Maus beim Überfahren und bei Fokus, ohne Maus immer sichtbar, mindestens 44 px. Zeitraum in den Ansichten als `nav-segmented` mit Links (`&days=`). Banner mit der einzigen Primäraktion der Seite Titel spielt der vorhandene Player (`_player.html`); der laufende Titel trägt einen türkisen Rahmen und das Pause-Symbol. Ähnliche Titel im Panel: Auswahlfeld „Auswahl nach“ mit einer erklärenden Zeile (`form-hint`), nur wenn der Server mehr als eine Strategie nennt; Herkunft als Wort „Klang“ in der Detailzeile, kein Badge; ein Rückfall steht als eine Zeile über der Liste. Mehrere gewählte Künstler stehen als Marken mit Entfernen-Symbol unter dem Auswahlfeld. „Nach Stimmung“: Stimmungen als Pillen mit `aria-pressed`, eingeklappt darunter Begriffe zum Kombinieren (je Gruppe einer), BPM-Bereich und freie Beschreibung; eine Zeile nennt den Suchtext und weggelassene Wörter; ohne AudioMuse ist der Abschnitt verborgen, ohne Genres und AudioMuse erklärt „Stöbern“ das, bei einer Störung steht der Grund statt einer Liste. „Neue Musik“: höchstens zwei Auswahlfelder, Quelle, Stand und Lücken als eine Zeile unter der Liste; Links nach außen in neuem Tab (`noopener noreferrer`), kein Download-Knopf. |
   | Discover → Playlists | `?tab=smart-playlists` | `smart_playlists.js` | Vorlagen als Kacheln (`aria-pressed`), Chips, „Weitere Filter“ mit Anzahl aktiver Filter, Vorschau mit Cover, „Deine Playlists“, Ziel „Neu“, „Ergänzen“ oder „Ersetzen“ mit Vergleich vor dem Speichern, Sammelort für Titel aus Discover (`discover_selection.js`), Deep-Links `&similar_to=` / `&artist=` / `&genre=` |
   | Statistics (Übersicht und Rückblick) | `/statistics` (Reiter „Rückblick“ lädt beim ersten Öffnen) | `statistics_widgets.js`, `statistics.js`, `statistics_recap.js`, `statistics_recap_details.js` | Sub-Tabs als `nav-pills` (mobil gleich breit, Icon über Text); Ranglisten mit Bild und „Mehr anzeigen“; eigene SVG-Diagramme `_stChart()` (eine Farbe, Tooltip, Lücken bleiben Lücken); Karten mit Türkis-Verlauf nur unter `.cc-stats`. Bento-Raster mit einzeiligem Kartenkopf (`.cc-st-sub` für den Bezug), Diagramme füllen die Zeilenhöhe, Sprungmarken `.cc-st-jump` unterhalb von `xl`. Regeln: [Statistics](STATISTICS.md) |
   | Discover → Sammlung | `?tab=collection&status=` | `discovery_state.js` | Filter als Pillen `.cc-dc-chips` mit Anzahl, jeder mit eigener Adresse (`later`, `discovered`, `in_playlist`, `not_interested`, `history`); Titel, Künstler und Veröffentlichungen als Zeilen mit einer Hauptaktion und „Zurücksetzen“; danach Hinweis mit „Rückgängig“; beschädigte Statusdatei als Warnung auf jedem Filter |
   | Discover → Artist Intelligence | `?tab=artist-intelligence&artist=` (kein Reiter) | `artist_intelligence.js` | reine Analyse: Kopfkarte, Kennzahlen, Genre-/BPM-/Jahresverteilung, gemeinsame Tracks; `/library/<name>` verlinkt hierher |
   | Verwaltungslisten (Artist-Genres, Artist-Identität, Auto Learn, Konsistenzprüfung) | `/artist-genres`, `/artist-identity/…`, `/auto-learn/…`, `/mapping-checks` | `mapping_list.js` (`ccList`) + Seitenskript | Statt Kennzahl-Karten Filterknöpfe mit Anzahl (`pills`), in einer Leiste mit Suche (`?q=` füllt sie vor) und Anlegen, die beim Scrollen stehen bleibt. 25 je Seite (Artist-Genres und Artist-Identität: alle bis 500, `showAll`). Artist-Genres und Artist-Identität: eine Zeile je Artist (Tabelle `cc-ag-table`, unter `lg` ein Block) mit Sprungleiste A–Z (`letter`), Status und Hinweis in der Zeile. Zu klärende Einträge sind gelb markiert. Verwaltungsliste: `sorts` mit Artist als erster Option; nur sie hat die Sprungleiste, und dort stehen Konflikte über `pinned` als „Zu klären“ oben (Artist-Identität auch Warnungen). `slashSearch`; die Edit-Panels zeigen „Verwendung“. Ohne Treffer: „Filter zurücksetzen“. Aktionen als Symbol-Knöpfe mit `aria-label`, die Hauptaktion mit Text; Bearbeiten im Offcanvas `#list-panel`, **Löschen nur dort** (`remove`), nie in der Zeile. Unter `lg` stehen Nebenspalten unter dem Namen. Konflikt: neu laden, aktuellen Stand im Panel zeigen; scheitert das Neuladen, bleibt das Panel mit dem Entwurf offen. Zeilen mit langen Hinweisen klappen sie über `detail(item)` und `data-list-action="details"` unter der Zeile auf (Artist-Genres). Prüfliste (Pilot Konsistenzprüfung): „Nächster Schritt“ über der Liste, Offen/Bestätigt als `pills`, Schweregrad als `chips` und `groups`, `sorts`, `slashSearch`; Zahlen stehen nur an Filtern und Gruppen. Auto Learn folgt demselben Muster (Gruppen je Unterseite: [Auto Learn](AUTO_LEARN.md)); die Edit-Panels zeigen „Verwendung“ (`ccArtistDetail.showUsage`, Platzhalter `[data-usage]`). Die Aktion `details` klappt nur mit `detail(item)` eine Zeile auf, sonst gehört sie der Seite |
| Artist-Details (Panel) | Artist-Genres, Artist-Identität, Auto Learn, Konsistenzprüfung | `artist_detail.js` | ein Panel im `#list-panel` für alle Bereiche; Entscheidung, Bearbeiten und Löschen bleiben getrennte Knöpfe; Löschen nur mit Vorschau und Pflicht-Begründung (`ccPrompt`) |
| Entscheidungsdialog (Panel) | alle Mapping Checks, Auto Learn, Artist-Identität, Artist-Genres, Artist-Details | `decision_dialog.js` (`ccDecisionDialog`) | einziger Dialog für Befunde; Inhalt kommt als `decision_dialog` aus dem Backend, die Oberfläche bewertet nichts. Empfehlung vorausgewählt, Optionen als Radio-Karten, Pflichtfeld-Meldung am Feld, unter 700 px volle Breite. Keine eigenen Entscheidungsdialoge je Reiter |
| Genre-Mappings | `/mappings` | `mappings.js` + `mappings_editor*.js` | Typen als Tab-Leiste `.cc-mapping-tabs` mit Anzahl statt Kennzahl-Karten (Tablet umbrochen, Handy wischbar); Editor im Offcanvas mit Verwerfen-Schutz. Genre-Filter: Regel-Manager (`mappings_filters.js`) mit Kategorienliste, Prüfstatus je Zeile und gesammelten Änderungen in einer haftenden Leiste; geschrieben wird erst nach Vorschau im Offcanvas. Im Seitenkopf die Suche über alle Typen mit „Verwendet in“ (`mappings_search.js`, „/“; unter `lg` in eigener Zeile); während der Suche ersetzen die Treffer Tabs und Karte. Die Kartenzeile trägt Suche des Typs, Sortierung und Aktionen; Titel und Anzahl stehen im Tab und in der Karte nur für Vorlesegeräte. „Verwendung“ im Editor-Panel (Alias, Kanal) und je Genre im Baum. Speichern, das Einträge entfernt, fragt die Pflicht-Begründung ab (`ccPrompt`) |
| Mapping-Protokoll | Genre-Verwaltung, Artist-Identität, Auto Learn, Konsistenzprüfung | `mapping_audit.js` + `_audit_panel.html` | Knopf „Protokoll“ im Seitenkopf, nur Anzeige im Offcanvas, neueste zuerst, „Ältere laden“; jedes Löschen eines Mapping-Eintrags fragt per `ccPrompt` eine Pflicht-Begründung ab |
| Artist-Genres: Alias-Hinweise | `/artist-genres` | `artist_genres_bulk.js` | Einstiegsleiste über der Liste, Offcanvas mit Gruppierung nach Regel oder Artist, nur unkritische Vorauswahl, Ergebnis aus der Backend-Vorschau, eine Bestätigung |
   | BPM Analyzer: Übersicht mit nächstem Schritt | `/bpm-analyzer` | `bpm_overview.js` | Der Server liefert Aufgaben in Reihenfolge, die Seite nur Text und Ziel. Erste Aufgabe groß mit einem Hauptknopf, übrige als Liste „Danach“; anklickbare Kennzahlen sind echte Knöpfe. Zähler am Reiter nur für offene Arbeit, mit verborgenem Klartext. Offener Reiter steht als `#…` in der Adresse |
   | BPM Analyzer: Genauigkeit der Tags | `/bpm-analyzer` | `bpm_precision.js` | Karte nennt Anzahl und nächsten Schritt; Sammelkorrektur nur über das Freigabe-Panel, größte Abweichung zuerst, einzeln abwählbar |
   | BPM Analyzer: Automatisch vorbereiten | `/bpm-analyzer` | `bpm_autopilot.js` | Ein Knopf für mehrere vorhandene Schritte; der laufende Schritt steht als Text daneben, am Ende öffnet sich das Freigabe-Panel. Schreibt nie selbst |
   | BPM Analyzer: Empfehlung | `/bpm-analyzer` | `bpm_recommend.js` | Steht direkt bei der Auswahl, nennt Wert, Sicherheit und Grund in Worten; umrandeter Knopf für den empfohlenen, gefüllter für den gewählten Wert. Nie vorausgewählt; „Keine Empfehlung“ wird ausdrücklich angezeigt |
   | BPM Analyzer: Tag-Prüfung | `/bpm-analyzer` | `bpm_tag_audit.js`, `bpm_track_summary.js` | Filterknöpfe nach Urteil statt Messstatus, vorgewählt „Alle offenen“; Zeile nur mit Titel, Tempo, Einschätzung und höchstens zwei Knöpfen, unter 992 px als Block. Messwerte nur in den Track-Details: Ergebnis und Entscheidung oben, Messungen als kurze Liste, alles Weitere unter „Messdetails“. Karten ohne Arbeit entfallen. Neue Werte werden vorgemerkt (`aria-pressed`) und über die haftende Leiste mit einer Bestätigung geschrieben |
   | BPM Analyzer: Werte vormerken | `/bpm-analyzer` | `bpm_collect.js` | Auswahl je Zeile als Umschaltknopf (`aria-pressed`), haftende Leiste unten mit Anzahl, „Verwerfen“ und genau einem Hauptknopf; danach das übliche Freigabe-Panel. Die Auswahl steht im Browser und wird nach jedem Laden gegen den Serverstand geprüft |
   | BPM Analyzer: Track-Details, Verlauf und Freigabe | `/bpm-analyzer` | `bpm_track_details.js`, `bpm_history.js`, `bpm_release.js` | Titel öffnet in jedem Reiter dasselbe Panel; jeder Schreibweg läuft über Vorschau (bisher/neu) und danach `ccConfirm`. Es ist immer nur ein Overlay offen: Das Panel schließt, bevor das nächste Panel oder der Dialog kommt, und „Zurück“ öffnet es wieder, sonst streiten beide um den Fokus. Blättern mit „Voriger“/„Nächster“; einbuchstabige Kürzel nur im offenen Panel, nie zum Bestätigen oder Schreiben. Filterknöpfe `.cc-list-pill` in `bpm_preview_filters.js` |
   | Bibliothek-Kennzahlen | `/overview` (Block) | `overview_library.js` | `ccKpi`, `list-group` |

## 16. Schreibende Requests und Sicherheit (Ist-Stand)

- Methoden: `GET` ohne Seiteneffekte auf Nutzdaten; `POST`, `PUT`, `PATCH`,
  `DELETE` für Änderungen.
- CSRF-Schutz: Cookie `SameSite=strict` plus serverseitige Same-Origin-Prüfung
  (`verify_same_origin`). Es gibt **kein** CSRF-Token.
- Welcher Endpunkt welche Rolle und welche Origin-Prüfung verlangt, steht in der
  [API-Referenz](API_REFERENCE.md).

## Zugehörige Dokumentationen

[Control Center](../CONTROL_CENTER.md) · [API-Referenz](API_REFERENCE.md) ·
[Index](../INDEX.md)
