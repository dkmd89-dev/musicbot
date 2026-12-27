# Discovery 3.0: Funktionsmatrix und Teilplan Phase 3

Stand 2026-12-27. Designreferenz: `Discover_Revision_2_1.html` (nur Aufbau und Aussehen).

**Bisheriger Einstieg** ist der Stand `cb11a4b`, also vor dem Umbau. **Neuer Einstieg** ist geplant, solange
der Status „Noch offen“ oder „Blockiert“ ist. Keine Zeile wird entfernt.

Status: **Erhalten** (unverändert), **Integriert** (am neuen Ort), **Verbessert**, **Noch offen**, **Blockiert** (braucht eine Entscheidung).

Abkürzungen: API-Pfade liegen unter `/api/v1/music-intelligence`, `ND` steht für `/api/v1/navidrome`.
Testdateien: ohne Zusatz `tests/test_control_center_discover_page.py`, `NP:` `test_control_center_navidrome_player.py`,
`R:`/`ST:`/`SS:`/`D:`/`DS:`/`TP:`/`P:` `test_music_intelligence_{releases,sound_terms,sound_search,discovery,discovery_state,track_picks,playlists}.py`.

## Matrix

| Bestehende Funktion | Bisheriger Einstieg | Neuer Einstieg | Backend/API | Regressionstest | Status |
|---|---|---|---|---|---|
| Weiterleitungen und Deep Links | `/discovery`, `/smart-playlists`, `?tab=` | unverändert | UI-Router | `test_old_routes_redirect_and_keep_parameters`, `test_tab_comes_from_the_address` | Erhalten |
| Tagesvorschlag | Banner auf „Empfehlungen“ | Startseite | `GET /discovery` | `test_banner_shows_the_daily_suggestion_or_nothing` | Integriert |
| „Für dich“ | Reihe | Startseite als Reihe; `view=fuer-dich` | `GET /discovery` | `test_track_suggestions_show_cover_artist_and_reasons` | Integriert |
| „Noch nicht gehört“ | Reihe | Kachel, `view=ungehoert` | `GET /discovery` | `test_unheard_count_is_shown_only_when_it_can_be_true` | Integriert |
| Zeitraum 7/30/90 Tage | Umschalter oben | Umschalter in den Ansichten | `?days=` | `test_period_comes_from_the_address` | Integriert |
| Titelsuche | Suchfeld | Startseite, oben | `ND GET /search` | `test_search_lists_titles_that_open_similar_ones` | Erhalten |
| Künstler nach Geschmack | Spalte rechts | `view=kuenstler` | `rediscover` | `test_cards_never_guess_a_missing_number` | Integriert |
| Neue Künstler | Spalte rechts | `view=kuenstler` | `new_artists` | `test_rows_are_compact_and_details_move_to_menu_and_panel` | Integriert |
| Wiederentdecken | Abschnitt | `view=kuenstler` | `long_unplayed` | `D:test_long_unplayed_lists_former_favorites_with_date_and_count` | Integriert |
| Ähnliche Künstler, bis fünf, gemeinsam | Abschnitt „Ähnliche Künstler“ | `view=kuenstler` | `GET /similar-artists` | `test_first_choice_replaces_the_preset_artist_and_more_are_added`, `test_group_card_says_how_many_of_the_chosen_match` | Integriert |
| Gemeinsame Playlist der Gruppe | Knopf unter der Gruppe | unverändert | Smart Playlists | `D:test_group_needs_a_match_with_at_least_two_of_the_chosen` | Erhalten |
| Genre entdecken | Kacheln | `view=stoebern` | `GET /discovery` `genres` | `test_genre_tiles_lead_to_unheard_titles_or_disappear` | Integriert |
| Acht Stimmungen | „Nach Stimmung“ | `view=stoebern` | `GET /moods`, `/sound-search?mood=` | `test_mood_with_own_tempo_lists_playable_titles_and_names_the_playlist` | Integriert |
| Begriffe kombinieren (je Gruppe einer, vier Gruppen) | „Nach Stimmung“ | `view=stoebern` | `/sound-search?term=` | `test_terms_combine_with_one_per_group`, `SS:test_combined_terms_must_also_fit_the_mood` | Integriert |
| Freitext nach Klang | „Nach Stimmung“ | `view=stoebern` | `/sound-search?q=` | `test_own_words_are_searched_and_short_input_is_ignored`, `ST:*` | Integriert |
| Genre wählen | „Genre entdecken“ (Kacheln) und Genre-Filter im Playlist-Bau | `view=stoebern` und Playlist-Bau | `GET /discovery` `genres`, `…/playlists/*` | `test_genre_tiles_lead_to_unheard_titles_or_disappear` | Integriert |
| BPM-Filter der Klangsuche | „Nach Stimmung“ | `view=stoebern` | `bpm_min`, `bpm_max` | `test_mood_with_own_tempo_…` | Integriert |
| AudioMuse fehlt oder gestört | Abschnitt verborgen bzw. Grund | `view=stoebern`, Hinweis wenn leer | `status` | `test_moods_are_hidden_without_audiomuse`, `test_without_titles_the_reason_is_named_and_nothing_can_be_saved` | Verbessert |
| Vier Modi ähnlicher Titel und Rückfall | Auswahlfeld im Titel-Panel | Knöpfe im Titel-Panel | `GET /similar-tracks?strategy=` | `test_choice_loads_each_strategy_once_and_names_the_source`, `test_fallback_is_explained_and_an_outage_is_tried_again` | Noch offen |
| Titeldetails und Menü | Seitenpanel, ⋮ | unverändert | `PUT /discovery/state` | `test_discovered_is_a_status_in_the_panel_and_an_action_in_the_menu` | Erhalten |
| Neue Veröffentlichungen (180 Tage) | „Neue Musik“ | `view=neu`; Aufteilung folgt in 3.3 | `GET /new-releases` | `test_releases_show_origin_and_only_lead_to_a_search`, `R:*` (17) | Integriert |
| Angekündigtes (bis 365 Tage) | in derselben Liste, „ab …“ | Ansicht „Angekündigt“ | `GET /new-releases` | neu | Noch offen |
| Unvollständige Termine (nur Jahr/Monat) | **gibt es nicht**: werden verworfen | offen | `releases.py::_full_date` | `R:test_unusable_groups_are_left_out` | Blockiert (E2) |
| „Fehlt“ / „schon in der Library“ | nur Fehlendes, dazu eine Anzahl | unverändert | `in_library` | `R:test_what_the_library_has_is_counted_but_not_listed` | Erhalten |
| Bild je Veröffentlichung | Künstlerbild | unverändert | `…/artist-covers` | – | Erhalten |
| Filter Künstlergruppe und Art, inkl. „Vorgemerkt“ | zwei Auswahlfelder | unverändert | `groups`, `kind` | `test_filters_apply_to_kind_and_artists` | Erhalten |
| Stand, Lücken, „Jetzt prüfen“, Teilausfall | Zeile unter der Liste | unverändert | `POST /new-releases/refresh` | `test_old_data_is_checked_once_and_a_silent_server_is_named`, `R:test_failed_part_keeps_its_old_releases_and_is_tried_again_soon` | Erhalten |
| Manuelle Suche statt Download | „Suchen“, Hinweis im Panel | unverändert | – | `test_release_menu_and_panel_have_no_track_actions` | Erhalten |
| Künstlerprofil: Kennzahlen, Verteilungen, Discogs, gemeinsame Tracks, ähnliche | Reiter „Artist Intelligence“ | Knopf „Künstlerprofile“ und Links | `GET /artist-profile` | `test_artist_profile_shows_every_available_fact` | Integriert |
| Merkliste und Verlauf | Seitenpanel | Reiter „Sammlung“ | `GET`/`PUT /discovery/state` | `test_collection_*`, `DS:test_users_are_separated` | Integriert |
| Rückgängig und Zurücksetzen | Hinweis, Merkliste | auch in der Sammlung | `PUT /discovery/state` | `test_reset_in_the_collection_can_be_undone_without_loaded_recommendations` | Verbessert |
| Player und Warteschlange | untere Leiste | dazu Anzahl der Titel | `ND /stream` | `test_discover_uses_the_existing_player`, `NP:*` | Noch offen |
| Favorit (Stern) | Player | unverändert | ND Favoriten | `NP:test_player_favorite_toggle_stars_and_unstars_the_current_song` | Erhalten |
| Titel sammeln und entfernen | ⋮, „Als Playlist“ | unverändert | – | `test_single_titles_are_collected_and_removed_again` | Verbessert |
| Vorschau, Anlegen, Ergänzen, Ersetzen | Reiter „Smart Playlists“ | Reiter „Playlists“, drei Schritte | `…/playlists/*` | `test_each_way_of_saving_says_what_it_does`, `test_changed_playlist_is_reported_and_the_selection_kept`, `P:*` | Verbessert, Umbau Phase 4 |
| Schutz vor stillem Verlust | fehlte teilweise | Rückfragen | – | `test_rules_preview_*`, `test_a_late_preview_*` | Verbessert |

## Kombinierte Suche heute (gemessen mit `sound_terms.read_text`)

| Eingabe | Suchtext an AudioMuse | Zusätzliche Stimmungsprüfung | Weggelassen |
|---|---|---|---|
| `Deutschrap melancholisch nächtlich` | `sad hip-hop` | `sad melancholic song` | `nächtlich` |
| `Deutschrap melancholisch` | `sad hip-hop` | `sad melancholic song` | – |
| `nächtlich` | – (nicht verstanden) | – | `nächtlich` |

Stil und Stimmung wirken also gemeinsam in **einem** Suchlauf, die Stimmung wird zusätzlich geprüft.
„nächtlich“ ist kein bekannter Begriff. Die Genre-Wahl läuft getrennt über „Genre entdecken“ und den Playlist-Bau.

## Teilplan Phase 3

| PR | Inhalt | API |
|---|---|---|
| 3.1 | **Umgesetzt 2026-12-27:** schlanke Startseite (Suche, Tagesvorschlag, vier große Einstiege, „Für dich“), Ansichten `&view=` einschließlich „Stöbern“; die früheren Sprungmarken entfallen | unverändert |
| 3.2 | Künstler in drei Gruppen, „Zurück“ im Künstlerprofil | unverändert |
| 3.3 | Neue Musik: Ansichten „Erschienen“ und „Angekündigt“ (nach Datum), Status je Zeile | unverändert |
| 3.4 | Titeldetails mit Modus-Knöpfen, Anzahl an der Warteschlange (mit Prüfung von `/navidrome`) | unverändert |
| 3.5 | Stimmung und Begriffe übersichtlicher | unverändert |

Jeder PR: gezielte Tests, betroffene Suiten, Browserprüfung 1440/768/390 px hell und dunkel, Matrix fortschreiben, Stopp.

**Bewusste Teständerungen in 3.1:** `test_sections_have_no_card_frames_…` ohne die Sprungmarken,
`test_moods_are_hidden_without_audiomuse` ohne die Stimmungs-Sprungmarke; die Tests zu „Neue Musik“ und zu
den Begriffen öffnen jetzt ihre Ansicht.

**Risiken:** eingeklappte Bereiche dürfen nicht als „gezeigt“ zählen; gekürzte Reihen müssen die ganze
Warteschlange behalten; Player-Änderungen wirken auf `/navidrome`.

## Nachbesserung nach dem Test am Gerät (2026-12-27)

| Bestehende Funktion | bisher | neu | Status |
|---|---|---|---|
| Acht Stimmungen | immer sichtbar | unter „Schnellwahl“ (Vorauswahl) | Verbessert |
| Begriffe kombinieren | aufklappbar unter den Stimmungen | Umschalter „Kombinieren“; nie beide Listen zugleich, der Wechsel verwirft die Auswahl der anderen | Verbessert |
| BPM-Filter und Freitext | immer sichtbar | eingeklappt unter „Tempo und eigene Beschreibung“; gesetztes Tempo steht in der Zeile | Verbessert |
| Genre entdecken | Vorlagenkacheln | kompakte Farbkacheln | Verbessert |
| „Für dich“ und „Noch nicht gehört“, eigene Ansicht | zwei Spalten bis 991 px | Raster mit so vielen Spalten, wie passen | Verbessert |

APIs und Suchlogik unverändert.

## Entscheidungen

| Nr. | Frage | Empfehlung |
|---|---|---|
| E1 | Genre-Filter in der Klangsuche | Entschieden 2026-12-27: nicht nötig, die Genre-Funktion ist vorhanden. Keine API-Erweiterung |
| E2 | Termine nur mit Jahr oder Monat | Vorerst weiter auslassen. Anzeigen ändert die Release-Engine und die Bedeutung von `date`; ob MusicBrainz sie bei der Datumssuche überhaupt liefert, ist ungeprüft |
| E3 | Vorhandenes bei Veröffentlichungen | Entschieden 2026-12-27: so lassen |
| E4 | Cover für Veröffentlichungen | Entschieden 2026-12-27: so lassen |
