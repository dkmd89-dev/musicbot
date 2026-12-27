# Control Center — API-Antworten

[API-Referenz](API_REFERENCE.md) · [Hauptdokumentation: Control Center](../CONTROL_CENTER.md) · [Index](../INDEX.md)

Felder der Antworten, statisch aus dem Code gelesen. Verbindlich bleibt das
Laufzeit-Schema unter `/openapi.json`.

## Routen ohne Response-Modell

41 Routen geben ein nicht typisiertes `dict` oder eine Datei zurück; `/openapi.json`
beschreibt ihre Antwort nicht. „Schlüssel“ sind die in den `return`-Anweisungen der
genannten Funktion als dict-Literal erkennbaren Namen. Je nach Ergebnis (Erfolg,
Validierungsfehler) kommt nur eine Teilmenge; ein Strich heißt, dass die Schlüssel
statisch nicht erkennbar sind. Die Listen können unvollständig sein.

| Methode & Route | Antwort aus | Schlüssel |
|---|---|---|
| `POST /api/v1/admin/maintenance/cover-edit/preview` | `preview_cover()` | `scope`, `target_count`, `targets` |
| `POST /api/v1/admin/maintenance/cover-edit/execute` | `apply_cover()` | `scope`, `target_count`, `success_count`, `failed_count`, `mime_type`, `outcomes` |
| `POST /api/v1/admin/maintenance/cover-edit/fetch-auto` | `apply_cover()` | `scope`, `target_count`, `success_count`, `failed_count`, `mime_type`, `outcomes` |
| `POST /api/v1/admin/maintenance/cover-edit/debug-log` | Router | `status` |
| `POST /api/v1/admin/debug-log` | Router | `status` |
| `GET /api/v1/admin/artist-mapping/{area}` | `get_entries()` | `kind`, `filename`, `has_value`, `total`, `results` (je Eintrag `name`, `value`, `warnings`, `peer`, `same_name`), `etag`, `error` |
| `POST /api/v1/admin/artist-mapping/{area}` | `create_entry()` | — |
| `PUT /api/v1/admin/artist-mapping/{area}` | `update_entry()` | `changed`, `message`, `name`, `etag` |
| `DELETE /api/v1/admin/artist-mapping/{area}` | `delete_entry()` | — |
| `GET /api/v1/admin/auto-learn/featured-artists` | `get_featured_artists()` | `kind`, `total`, `counts`, `results`, `etag`, `error` |
| `PUT /api/v1/admin/auto-learn/featured-artists` | `update_featured_artist()` | — |
| `POST /api/v1/admin/auto-learn/featured-artists/promote` | `promote_featured_artist()` | — |
| `DELETE /api/v1/admin/auto-learn/featured-artists` | `delete_featured_artist()` | — |
| `GET /api/v1/admin/auto-learn/artist-aliases` | `get_artist_aliases()` | `kind`, `total`, `results`, `etag`, `error` |
| `POST /api/v1/admin/auto-learn/artist-aliases` | `create_artist_alias()` | — |
| `PUT /api/v1/admin/auto-learn/artist-aliases` | `update_artist_alias()` | — |
| `DELETE /api/v1/admin/auto-learn/artist-aliases` | `delete_artist_alias()` | — |
| `GET /api/v1/admin/auto-learn/discogs-artists` | `get_discogs_artist_ids()` | `kind`, `total`, `counts`, `results`, `etag`, `error` |
| `DELETE /api/v1/admin/auto-learn/discogs-artists` | `delete_discogs_artist()` | `changed`, `message`, `etag`, `backup` |
| `POST /api/v1/admin/auto-learn/discogs-artists/secondary-genres` | `add_manual_secondary_genres()` | `changed`, `added`, `message`, `manual_etag` |
| `POST /api/v1/music-intelligence/bpm/tag-review` | Router | `track_id`, `reviewed` |
| `POST /api/v1/music-intelligence/bpm/reference/import/preview` | `preview_import()` | `filename`, `content_sha256`, `valid`, `file_errors`, `delimiter`, `columns`, `source_name`, `worksheet`, `unfilled`, `totals`, `invalid_rows`, `conflicts`, `warnings`, `new_sample` |
| `POST /api/v1/music-intelligence/bpm/reference/import/commit` | `commit_csv_import()` | `written`, `added`, `replaced`, `invalid`, `skipped_conflicts`, `already_present` |
| `POST /api/v1/library/artists/{artist}/lyrics/preview` | `_run_artist_lyrics()` | `artist`, `candidate_count`, `found_count`, `success_count`, `skipped_count`, `failed_count`, `outcomes`, `message` |
| `POST /api/v1/library/artists/{artist}/lyrics/execute` | `_run_artist_lyrics()` | `artist`, `candidate_count`, `found_count`, `success_count`, `skipped_count`, `failed_count`, `outcomes`, `message` |
| `GET /api/v1/admin/mappings/{mapping_id}` | Modell je Mapping-Typ: `GenreAliasListResponse`, `GenreFilterListResponse`, `HierarchyListResponse`, `SpecialChannelListResponse`, `ChannelGenreListResponse` | Modelle in `control_center/schemas/mapping_*.py` |
| `GET /api/v1/admin/mappings/{mapping_id}/entry` | Modell je Mapping-Typ: `GenreAliasGetResponse`, `ChannelGenreGetResponse` | Modelle in `control_center/schemas/mapping_*.py` |
| `POST /api/v1/admin/mappings/{mapping_id}/preview` | je Mapping-Typ erzeugt von: `genre_filter_plan_to_preview`, `plan_to_preview`, `special_channel_plan_to_preview`, `genre_alias_plan_to_preview` | Modelle in `control_center/schemas/mapping_*.py` |
| `PUT /api/v1/admin/mappings/{mapping_id}` | je Mapping-Typ erzeugt von: `genre_filter_save_to_response`, `save_to_response`, `special_channel_save_to_response`, `genre_alias_save_to_response` | Modelle in `control_center/schemas/mapping_*.py` |
| `GET /api/v1/admin/mapping-checks/yaml` | `check_yaml()` | `kind`, `total`, `valid`, `invalid`, `results` (fehlerhafte Einträge mit `repair`: Liste aus `kind` = `yaml`/`versions` und `link`, sowie `decision_dialog`), `findings` (Konsistenzbefunde zu diesem Dateiformat), `finding_errors` |
| `GET /api/v1/admin/mapping-checks/json` | `check_json()` | `kind`, `total`, `valid`, `invalid`, `results` (fehlerhafte Einträge mit `repair`: Liste aus `kind` = `yaml`/`versions` und `link`, sowie `decision_dialog`), `findings` (Konsistenzbefunde zu diesem Dateiformat), `finding_errors` |
| `GET /api/v1/admin/mapping-checks/consistency` | `check_consistency()` | `kind`, `findings` (je Befund u. a. `check`, `key`, `message`, `filename`, `whitelisted`, `severity`, `subject`, `link`, `state`, `guidance`, `decision`, `decision_dialog`), `errors`, `summary` |
| `GET /api/v1/admin/mapping-checks/all` | `check_all()` | `yaml`, `json`, `consistency` |
| `GET /api/v1/admin/mapping-checks/learn-genre` | `get_learn_genre()` | `kind`, `total`, `counts` (je Status), `observed`, `results`, `error` |
| `PUT /api/v1/admin/mapping-checks/learn-genre/{artist}` | `update_learned_genres()` | `changed`, `artist`, `message`, `backup`, `etag` |
| `POST /api/v1/admin/mapping-checks/learn-genre/{artist}/transfer` | `transfer_learn_genre_to_artist_mapping()` | `changed`, `artist`, `primary`, `secondary`, `confidence`, `message` |
| `POST /api/v1/admin/mapping-checks/learn-genre/{artist}/promote` | `promote_observed_to_learned()` | `changed`, `artist`, `message`, `backup`, `etag` |
| `POST /api/v1/admin/mapping-checks/decision` | `execute_decision()` | `changed`, `message`, `backup`, `restart_required` |
| `POST /api/v1/admin/mapping-checks/consistency/confirm` | `add_confirmation()` | `changed`, `check`, `key`, `message`, `count`, `backup` |
| `POST /api/v1/admin/mapping-checks/consistency/unconfirm` | `remove_confirmation()` | `changed`, `check`, `key`, `message`, `count`, `backup` |
| `GET /api/v1/navidrome/cover/{cover_id}` | Binärdaten (Bild); 204 ohne Inhalt bei `placeholder=false` und Künstlern ohne Foto | — |
| `GET /api/v1/navidrome/stream/{song_id}` | Audio-Stream (Range-fähig) | — |

Sammelübernahme (`…/genre-mappings/alias-replacements[/preview]`): Body `items` mit `artist`,
`etag` und `replace` (Liste aus `role`, `value`); den Ersatz bestimmt das Backend. Antwort:
`changes` (je Artist `before`/`after` mit `primary`, `secondary`), `changed_artists`,
`replacements`, `removed_duplicates`, `written`, `message`. Ein veralteter ETag oder ein nicht
mehr gemeldeter Hinweis ergibt `409 GENRE_MAPPING_CHANGED`, eine leere oder fehlerhafte Anfrage
`422 GENRE_INPUT_INVALID`; in beiden Fällen wird nichts geschrieben.

Artist-Genres (`GET /api/v1/library/artists/genre-mappings`): Alias-Hinweise in `issues` tragen zusätzlich `role` (`primary`/`secondary`), `value` und `replacement`; bei anderen Hinweisen sind die Felder `null`.

`genre-filters`: Die Liste liefert zusätzlich `categories` (Namen in Dateireihenfolge),
`value_categories` (je Wert aus `values` der Name oder `null`) und `hierarchy_genres`
(Genre in Kleinschreibung → Eltern-Genre, `null` = Wurzel). Vorschau und Speichern
liefern zusätzlich `categories`, `value_categories` und `moved` (Text „wert: alt → neu“).
`values` kommt nach Kategorie geordnet zurück; eine unbekannte Kategorie ergibt
`422 MAPPING_INVALID_INPUT`.

**`decision_dialog`** (`DecisionDialogResponse`, an jedem offenen Befund der Mapping Checks, der Artist-Details und der Genre-Analyse): `finding_type`, `severity`, `subject`, `sources`, `etag` (Fingerabdruck der Quelldateien), `recommended_option_id`, `confidence` (`rule`, `heuristic`, `fallback`, `none`), `is_fallback`, `reason`, `rule_trace` (tatsächlich geprüfte Schritte), `options`. Je Option `id` (beim Ersetzen eines Genre-Verweises `replace:<Genre>`), `label`, `kind` (`noop`, `mutate_manual`, `mutate_auto`, `delete_auto`, `mutate_genre`, `ignore`), `badge`, `effect`, `diff` (`before`, `after`), `requires_reason`, `destructive`, `blocked` (Grund oder `null`) und `run` (Ausführungsweg, beim Ersetzen mit `target`: `via` = `execute`, `genre-decision`, `solution`, `artist-editor`, `link` oder `none`).

Genre-Analyse (`GET /api/v1/admin/genre-analysis`): `available`, `message`, `rows`. Je Zeile `genre`, `status`, `flags`, `recommendation` (`action`, `target`, `confidence`, `confidence_reason`, `reasons`, `sources`, `side_effects`), Verwendung (`tracks`, `albums`, `artists`, `primary_tracks`, `top_artists`, `sample_tracks`), Abhängigkeiten, `check`, `key`, `decision`, `conflict_kinds` (nur bei `CONFLICT` gefüllt: `runtime`, `filter`), `guidance`, `open`. `guidance`: `title`, `summary`, `todo` (Aufgabe in einem Satz), `today`, `solutions` (nur bei offenen Befunden) mit `id` (`merge`, `separate`, `unfilter`, `unlist`, `alias`, `subgenre`, `remove`), `title`, `steps`, `effect`, `basis`, `target`, `recommended`, `destructive`, `notes`, `blocked` (Grund oder `null`), `changes` (`rule` = `alias`/`hierarchy`/`filter`/`artists`, `before`, `after`) und `genres`. Protokoll (`GET …/genre-analysis/audit`): `total`, `entries` mit `id`, `ts` (UTC), `user_id`, `role`, `area` (`genre-analysis` oder Mapping-ID), `action` (`rejected`, `ignored`, `deferred`, `reopened`, `saved`, `removed`, `merged`, `restored`), `genre`, `detail`, `reason`, `reverted`. Entfernen (`POST …/genre-analysis/remove-genres`): `removed`, `written`, `new_etag`, `backup_version_id`, `message`. Zusammenführen: Vorschau mit `genre`, `target`, `parent`, `tracks`, `artists` (`artist`, `before`, `after`), `etag`; Ergebnis mit `genre`, `target`, `artists`, `undo` (unverändert an `…/merge/undo` senden), `message`. Alias entfernen und Genre-Filter speichern nennen ebenfalls `backup_version_id`. Modelle in `control_center/schemas/genre_analysis.py`. Die Alias-Vorschau liefert `after`, `outcome` (`same`/`case_only`/`other_genre`/`unresolved`), `pipeline_before`/`pipeline_after`, `tracks` (`null`, wenn Navidrome nicht lesbar ist), Zuordnungen, `requires_acknowledgement` und `etag`.

Änderungsprotokoll (`GET /api/v1/admin/mapping-audit`): `total`, `entries` mit `id`, `ts` (UTC), `user_id`, `role`, `area`, `action` (zusätzlich zu denen der Genre-Analyse `promoted`, `confirmed`, `unconfirmed`), `subject`, `detail`, `reason`, `reverted`. Speichern, das ohne `reason` Einträge entfernt, ergibt `422 MAPPING_REASON_REQUIRED`.

## Response-Modelle

Alle in `response_model` verwendeten Modelle einschließlich ihrer Untermodelle.
`?` = darf `null` sein.

### `control_center/routers/admin_maintenance.py`

| Modell | Felder |
|---|---|
| `_FeatureArtistsCurrentResponse` | `feature_artists: list[str]` |

### `control_center/schemas/admin.py`

| Modell | Felder |
|---|---|
| `DeleteUserResponse` | `telegram_id: int`, `role: str` |
| `UserDetailResponse` | `telegram_id: int`, `role: str`, `navidrome_user: str`?, `created_at: str`?, `permissions: list[str]` |
| `UserEntry` | `telegram_id: int`, `role: str`, `navidrome_user: str`?, `created_at: str`? |
| `UsersResponse` | `users: list[UserEntry]` |

### `control_center/schemas/admin_duplicates.py`

| Modell | Felder |
|---|---|
| `ClearDuplicateCacheResponse` | `url_entries_removed: int`, `content_entries_removed: int`, `deleted_files: list[str]` |
| `DuplicateCacheStatsResponse` | `url_entries: int`, `content_entries: int`, `oldest_entry: str`?, `newest_entry: str`? |

### `control_center/schemas/admin_operations.py`

| Modell | Felder |
|---|---|
| `BackupEntryResponse` | `name: str`, `size: int`, `created_at: str` |
| `BackupListResponse` | `backups: list[BackupEntryResponse]`, `max_keep: int` |
| `DeleteBackupResponse` | `name: str`, `deleted: bool` |
| `MaintenanceStatusResponse` | `active: bool`, `changed_at: str`?, `changed_by_user_id: int`? |
| `RestartResponse` | `message: str` |

### `control_center/schemas/auth.py`

| Modell | Felder |
|---|---|
| `AuthStatusResponse` | `status: str` |
| `WhoAmIResponse` | `user_id: int`, `access_level: str` |

### `control_center/schemas/bpm.py`

| Modell | Felder |
|---|---|
| `BpmAgreementSchema` | `state: str`, `ratio: float`?, `difference_bpm: float`?, `difference_pct: float`?, `tolerance_pct: float`? |
| `BpmAnalysisSchema` | `status: str`, `failed: bool`, `bpm: int`?, `raw_bpm: float`?, `secondary_bpm: float`?, `confidence: float`?, `beat_cv: float`?, `candidates: list[int]`, `reason: str`, `error: str`?, `analysed_at: str`?, `reasons: list[BpmReasonSchema]`, `agreement: BpmAgreementSchema`?, `quality: BpmQualitySchema`?, `levels: BpmLevelsSchema`?, `segment_quality: dict`?, `exact_bpm: float`? |
| `BpmGroupsSchema` | `ready: int`, `review: int`, `disagreement: int`, `failed: int` |
| `BpmHistoryEntry` | `repair_id: str`, `started_at: str`?, `finished_at: str`?, `triggered_by: str`?, `status: str`, `status_counts: dict`, `issue_codes: list[str]`, `changed_files: list[str]`, `rejected: int`, `dry_run: bool`, `undo_of: str`? |
| `BpmHistoryResponse` | `runs: list[BpmHistoryEntry]` |
| `BpmRunDetailResponse` | `run: BpmHistoryEntry`, `scan_id: str`?, `tracks: list[BpmRunTrackSchema]` |
| `BpmRunTrackSchema` | `track_id: str`, `rel: str`, `artist: str`?, `title: str`?, `album: str`?, `status: str`, `error: str`?, `before_bpm: int`?, `before_state: str`?, `after_bpm: int`?, `source: str`?, `undoable: bool`, `undo_blocker: str`? |
| `BpmLevelSchema` | `bpm: int`, `raw: float`, `source: str` |
| `BpmLevelsSchema` | `high: BpmLevelSchema`, `low: BpmLevelSchema` |
| `BpmNextStepSchema` | `code: str`, `count: int` |
| `BpmNextStepsResponse` | `steps: list[BpmNextStepSchema]`, `open_conflicts: int`, `open_reviews: int` |
| `BpmOverviewResponse` | `scanned: bool`, `scan_id: str`?, `scanned_at: str`?, `tracks_total: int`, `with_bpm: int`, `missing: int`, `invalid: int`, `unreadable: int`, `analysed: int`, `analysis_ok: int`, `uncertain: int`, `failed: int`, `stale: int`, `disagreements: int`, `pending: int`, `engine_available: bool`, `engine: str`, `analysis_running: bool`, `repair_running: bool`, `progress: dict`? |
| `BpmPreviewResponse` | `scanned: bool`, `scan_id: str`?, `scanned_at: str`?, `rows: list[BpmRowSchema]`, `groups: BpmGroupsSchema` |
| `BpmQualitySchema` | `confidence: BpmQualityValueSchema`, `beat_cv: BpmQualityValueSchema` |
| `BpmQualityValueSchema` | `value: float`?, `limit: float`, `ok: bool`? |
| `BpmReasonSchema` | `code: str`, `value: float`?, `limit: float`? |
| `BpmRecommendationSchema` | `bpm: int`?, `certainty: HIGH\|MEDIUM`?, `basis: str`, `reference_bpm: float`?, `reference_step: CONFIRM\|WRITE`? |
| `BpmTagPrecisionResponse` | `scanned: bool`, `scan_id: str`?, `measurable: int`, `rows: list[BpmTagPrecisionRowSchema]` |
| `BpmTagPrecisionRowSchema` | `track_id: str`, `rel: str`, `artist: str`?, `title: str`?, `album: str`?, `tag_bpm: int`, `exact_bpm: int`, `reference_bpm: float`? |
| `BpmRowSchema` | `track_id: str`, `rel: str`, `artist: str`?, `title: str`?, `album: str`?, `existing_bpm: int`?, `existing_state: str`, `cache_state: str`, `analysis: BpmAnalysisSchema`?, `issue_code: str`?, `action: str`, `proposed_bpm: int`?, `candidates: list[int]`, `bulk_eligible: bool`, `requires_single_confirmation: bool`, `reason: str`, `recommendation: BpmRecommendationSchema`? |
| `BpmSegmentCheckResponse` | `scanned: bool`, `scan_id: str`?, `selected: int`, `startable: bool`, `by_status: dict[str, int]`, `excluded: dict[str, int]`, `segments: dict[str, int]` |
| `BpmTagReviewBulkResponse` | `reviewed: int`, `skipped: list[str]` |

### `control_center/schemas/bpm_reference.py`

| Modell | Felder |
|---|---|
| `RefAnalysisSchema` | `status: str`, `failed: bool`, `essentia: float`?, `percival: float`?, `confidence: float`?, `candidates: list[int]`, `second: float`?, `second_consistency: float`? |
| `RefApplyResponse` | `job: dict`, `planned: int`, `skipped: list[RefBulkSkipped]`, `remaining: int` |
| `RefAssignmentSchema` | `status: str`, `quality: str`?, `confirmed: bool`, `rejected: int`, `decided_at: str`?, `candidates: list[RefCandidateSchema]` |
| `RefBulkConfirmResponse` | `requested: int`, `confirmed: int`, `skipped: list[RefBulkSkipped]` |
| `RefBulkSkipped` | `track_id: str`, `reason: str` |
| `RefCandidateSchema` | erbt von `RefEntrySchema`, `quality: str`, `note: str`, `artist_match: str`? |
| `RefComparisonSchema` | `relation: str`, `per_estimator: dict`, `delta_bpm: float`?, `note: str`, `supports_candidate: int`? |
| `RefEntrySchema` | `ref_id: str`?, `artist: str`?, `title: str`?, `version: str`?, `remixers: str`?, `bpm: float`?, `label: str`?, `release: str`?, `release_date: str`?, `isrc: str`?, `duration: float`?, `source: str`?, `source_name: str`?, `url: str`?, `imported_at: str`? |
| `RefLinkResponse` | `track_id: str`, `confirmed: str`?, `rejected: list[str]` |
| `RefOverviewResponse` | `providers: list[RefProviderSchema]`, `scanned: bool`, `scan_has_isrc: bool`, `open_tracks: int`, `groups: dict`, `entries_total: int`, `sources: list[dict]`, `confirmed: int`, `rejected: int`, `second_method_tracks: int`, `imports: list[dict]` |
| `RefProviderSchema` | `name: str`, `label: str`, `kind: str`, `available: bool`, `reason: str`? |
| `RefRowSchema` | `track_id: str`, `rel: str`, `artist: str`?, `title: str`?, `album: str`?, `existing_state: str`, `analysis: RefAnalysisSchema`?, `assignment: RefAssignmentSchema`, `reference: RefEntrySchema`?, `comparison: RefComparisonSchema`, `filter_class: str`, `reference_apply: int`? |
| `RefTracksResponse` | `scanned: bool`, `scan_id: str`?, `scan_has_isrc: bool`, `open_tracks: int`, `rows: list[RefRowSchema]`, `groups: dict` |

### `control_center/schemas/bpm_tag_audit.py`

| Modell | Felder |
|---|---|
| `TagAuditAnalysisSchema` | `status: str`, `raw_bpm: float`?, `secondary_bpm: float`?, `confidence: float`?, `beat_cv: float`?, `candidates: list[int]`, `reasons: list[BpmReasonSchema]`, `levels: BpmLevelsSchema`? |
| `TagAuditOptionSchema` | `bpm: int`, `kinds: list[str]` |
| `TagAuditOriginSchema` | `state: str`, `timestamp: str`?, `source: str`?, `individually_confirmed: bool` |
| `TagAuditReferenceSchema` | `status: str`, `bpm: float`?, `quality: str`?, `tag_relation: str`?, `rejected: int` |
| `TagAuditResponse` | `scanned: bool`, `scan_id: str`?, `scanned_at: str`?, `rows: list[TagAuditRowSchema]`, `groups: dict[str, int]`, `origins: dict[str, int]`, `decisions: dict[str, int]`, `totals: TagAuditTotalsSchema` |
| `TagAuditRowSchema` | `track_id: str`, `rel: str`, `artist: str`?, `title: str`?, `album: str`?, `tag_bpm: int`, `analysis: TagAuditAnalysisSchema`, `tag_vs_primary: str`?, `tag_vs_secondary: str`?, `tag_level: str`?, `reference: TagAuditReferenceSchema`, `origin: TagAuditOriginSchema`, `segments: TagAuditSegmentsSchema`?, `audit_level: str`, `priority: str`, `options: list[TagAuditOptionSchema]`, `reviewed: bool`, `bulk_value: int`?, `confirmable: bool`, `verdict: TagVerdictSchema`, `open: bool` |
| `TagAuditSegmentSchema` | `index: int`, `start: float`?, `end: float`?, `primary: float`?, `percival: float`?, `ratio: float`?, `confidence: float`?, `beat_cv: float`?, `status: str` |
| `TagAuditSegmentsSchema` | `status: str`, `segment_count: int`, `median_ratio: float`?, `details_available: bool`, `tempo: TagAuditTempoSchema`, `items: list[TagAuditSegmentSchema]` |
| `TagAuditTempoEstimatorSchema` | `status: str`, `median: float`?, `min: float`?, `max: float`?, `spread_pct: float`?, `groups: list[TagAuditTempoGroupSchema]` |
| `TagAuditTempoGroupSchema` | `count: int`, `bpm: float` |
| `TagAuditTempoSchema` | `status: str`, `reason: str`?, `valid_segments: int`, `total_segments: int`, `primary: TagAuditTempoEstimatorSchema`?, `percival: TagAuditTempoEstimatorSchema`? |
| `TagAuditTotalsSchema` | `tracks: int`, `valid_tags: int`, `audited: int`, `analysis_ok: int`, `stale: int` |
| `TagVerdictEvidenceSchema` | `bpm: float`?, `relation: str`? |
| `TagVerdictSchema` | `state: str`, `bpm: int`?, `certainty: str`?, `basis: str`, `pulse: str`?, `evidence: dict[str, TagVerdictEvidenceSchema]`, `segments: TagVerdictSegmentsSchema`? |
| `TagVerdictSegmentsSchema` | `fits: list[bool?]`, `matching: int`, `valid: int` |

### `control_center/schemas/downloads.py`

| Modell | Felder |
|---|---|
| `DownloadHistoryEntrySchema` | `chat_id: int`, `url: str`, `title: str`, `artist: str`, `status: str`, `timestamp: str`, `genre_ok: bool`?, `lyrics_ok: bool`?, `cover_ok: bool`?, `mb_ok: bool`?, `loudness_ok: bool`? |
| `DownloadHistoryResponse` | `entries: list[DownloadHistoryEntrySchema]` |

### `control_center/schemas/findings.py`

| Modell | Felder |
|---|---|
| `AcceptedFindingSchema` | `finding_id: str`, `code: str`, `scope: str`, `artist: str`?, `album: str`?, `title: str`?, `path: str`?, `message: str`, `severity: str`?, `confidence: str`?, `occurrences: int`, `present_in_latest_scan: bool`, `reviewed_at: str`?, `reviewed_by: str`?, `review_note: str`? |
| `AcceptedFindingsResponse` | `findings: list[AcceptedFindingSchema]`, `total: int` |
| `DiffSegmentSchema` | `op: str`, `a: str`, `b: str` |
| `FilenameTitleEvidence` | `stem: str`, `prefix: str`, `remainder: str`, `title: str`, `normalized_remainder: str`, `normalized_title: str`, `matches: bool`, `segments: list[DiffSegmentSchema]`, `title_at_scan: str`? |
| `FindingActionResponse` | `finding_id: str`, `status: str`, `reviewed_at: str`?, `reviewed_by: str`?, `review_note: str`? |
| `FindingCategoryGroup` | `code: str`, `tier: str`, `open_count: int`, `findings: list[FindingSchema]` |
| `FindingDetailsResponse` | `finding_id: str`, `code: str`, `supported: bool`, `file_status: str`, `path: str`?, `message: str`?, `evidence_kind: str`?, `evidence: FilenameTitleEvidence`? |
| `FindingSchema` | `finding_id: str`, `code: str`, `scope: str`, `status: str`, `artist: str`?, `album: str`?, `title: str`?, `path: str`?, `message: str`, `severity: str`?, `confidence: str`?, `occurrences: int`, `first_seen: str`, `last_seen: str` |
| `FindingsSummaryResponse` | `open: int`, `repaired: int`, `accepted: int`, `accepted_stale: int`, `resolved_by_scan: int`, `total: int` |

### `control_center/schemas/genre_mapping.py`

| Modell | Felder |
|---|---|
| `GenreMappingDeleteResponse` | `artist: str`, `key: str`, `deleted: bool`, `bot_reload_required: bool`, `message: str` |
| `GenreMappingEntrySchema` | `key: str`, `primary: str`, `secondary: list[str]`, `description: str`? |
| `ArtistIssueSchema` | `code: str`, `severity: str`, `message: str`, `conflict: bool` |
| `ArtistSourceSchema` | `source: str`, `filename: str`, `name: str`, `detail: str` |
| `ArtistInfoSchema` | `key: str`, `display_name: str`, `status: str`, `issues: list[ArtistIssueSchema]`, `sources: list[ArtistSourceSchema]`, `spellings: list[str]` |
| `GenreMappingListItemSchema` | wie `ArtistInfoSchema`, dazu `primary: str`, `secondary: list[str]`, `description: str`?, `description_missing: bool`, `etag: str` |
| `GenreMappingListResponse` | `entries: list[GenreMappingListItemSchema]`, `total: int`, `known_genres: list[str]`, `unmapped: list[ArtistInfoSchema]`, `source_errors: list[str]` |
| `GenreMappingPreviewResponse` | `artist: str`, `artist_key: str`, `change: str`, `existing: GenreMappingEntrySchema`?, `primary: str`, `secondary: list[str]`, `description: str`?, `primary_changed: bool`, `added: list[str]`, `removed: list[str]`, `warnings: list[str]`, `etag: str` |
| `GenreMappingResponse` | `artist: str`, `exists: bool`, `entry: GenreMappingEntrySchema`?, `etag: str`, `known_genres: list[str]` |
| `GenreMappingSaveResponse` | erbt von `GenreMappingPreviewResponse`, `written: bool`, `unchanged: bool`, `new_etag: str`, `bot_reload_required: bool`, `message: str` |

### `control_center/schemas/health.py`

| Modell | Felder |
|---|---|
| `CachedLibraryHealthResponse` | erbt von `LibraryHealthResponse`, `stale: bool` |
| `HealthScoreInfo` | `score: float`?, `status: str` |
| `LibraryHealthResponse` | `schema_version: str`, `scanner_version: str`, `scan: ScanInfo`, `library: LibraryInfo`, `health: HealthScoreInfo`, `statistics: dict[str, Any]` |
| `LibraryInfo` | `files: int`, `artists: int`, `albums: int` |
| `ScanInfo` | `started_at: str`, `completed_at: str`, `duration_seconds: float` |
| `ScoreHistoryEntry` | `timestamp: str`?, `score: float`?, `status: str`?, `total_issues: int`?, `total_files: int`? |
| `ScoreHistoryResponse` | `entries: list[ScoreHistoryEntry]` |

### `control_center/schemas/jobs.py`

| Modell | Felder |
|---|---|
| `JobEventSchema` | `at: str`, `message: str`, `progress: float`? |
| `JobListResponse` | `jobs: list[JobSchema]` |
| `JobSchema` | `job_id: str`, `kind: str`, `initiator: str`, `status: str`, `progress: float`, `message: str`, `created_at: str`, `started_at: str`?, `finished_at: str`?, `result: dict`?, `error: str`?, `context: dict`?, `events: list[JobEventSchema]` |

### `control_center/schemas/logger.py`

| Modell | Felder |
|---|---|
| `LogFileDetailResponse` | `name: str`, `size_bytes: int`, `size_human: str`, `modified_at: str`, `source: str`, `available_sources: List[str]`, `total_matched: int`, `limit: int`, `entries: List[LogEntrySchema]` |
| `LogFileListResponse` | `files: List[LogFileSchema]`, `total: int` |
| `LogFileSchema` | `name: str`, `size_bytes: int`, `size_human: str`, `modified_at: str` |
| `LogFileStatsResponse` | `total_files: int`, `total_size_bytes: int`, `total_size_human: str`, `largest_file: str`?, `largest_size_bytes: int`, `largest_size_human: str`, `oldest_file: str`?, `oldest_age_days: int` |
| `LoggerApplyResponse` | `status: str`, `message: str`, `preflight: PreflightStatusSchema` |
| `LoggerConfigPatchResponse` | `success: bool`, `message: str`, `modules_updated: List[str]`, `total: int` |
| `LoggerConfigResponse` | `modules: Dict[str, ModuleConfigSchema]`, `total: int` |
| `LoggerRuntimeStatusResponse` | `status: str`, `state_semantics: str`, `snapshot: RuntimeSnapshotSchema`?, `message: str`? |
| `ModuleConfigSchema` | `enabled: bool`, `level: str`, `file_handler: bool`, `console_handler: bool`, `custom_format: str`? |
| `PreflightStatusSchema` | `status: str`, `checked: Dict[str, bool]`, `active: Dict[str, bool]`, `unverified: List[str]`, `message: str` |
| `RuntimeSnapshotSchema` | — |

### `control_center/schemas/logs.py`

| Modell | Felder |
|---|---|
| `LogEntrySchema` | `time: str`, `level: str`?, `component: str`?, `message: str`, `job_id: str`? |
| `LogsResponse` | `source: str`, `available_sources: list[str]`, `total_matched: int`, `limit: int`, `entries: list[LogEntrySchema]` |

### `control_center/schemas/maintenance.py`

| Modell | Felder |
|---|---|
| `MaintenanceExecuteResponse` | `run_id: str`, `artist: str`, `status: str`, `target_count: int`, `success_count: int`, `failed_count: int`, `skipped_count: int`, `affected_files: list[str]`, `error_message: str`? |
| `MaintenanceOutcomeSchema` | `file: str`, `status: str`, `before: dict`, `after: dict`, `reason: str`? |
| `MaintenancePreviewResponse` | `artist: str`, `target_count: int`, `changed_count: int`, `outcomes: list[MaintenanceOutcomeSchema]` |

### `control_center/schemas/mapping_backups.py`

| Modell | Felder |
|---|---|
| `BackupListResponse` | `mapping_id: str`, `versions: List[BackupVersionSchema]`, `count: int`, `max_versions: int` |
| `BackupVersionSchema` | `version_id: str`, `created_at: str`, `size: int`, `sha256: str` |
| `RestorePreviewResponse` | `mapping_id: str`, `version_id: str`, `created_at: str`, `change: str`, `added: List[str]`, `removed: List[str]`, `changed: List[str]`, `etag: str`, `warnings: List[str]`, `current_unreadable: bool` |
| `RestoreResponse` | erbt von `RestorePreviewResponse`, `written: bool`, `unchanged: bool`, `new_etag: str`, `bot_reload_required: bool`, `message: str` |

### `control_center/schemas/mapping_status.py`

| Modell | Felder |
|---|---|
| `MappingRuntimeStatusSchema` | `mapping_id: str`, `filename: str`, `state: Literal['applied', 'pending_restart', 'changed_outside', 'unknown', 'unavailable']`, `message: str`, `saved_sha256: str`?, `loaded_sha256: str`?, `note: str`? |
| `MappingStatusResponse` | `snapshot_status: str`, `bot_running: bool`, `bot_started_at: str`?, `age_seconds: float`?, `statuses: List[MappingRuntimeStatusSchema]` |

### `control_center/schemas/mapping_yaml.py`

| Modell | Felder |
|---|---|
| `RawFileResponse` | `mapping_id: str`, `filename: str`, `text: str`, `etag: str`, `size: int`, `max_bytes: int` |
| `RawPreviewResponse` | `mapping_id: str`, `change: str`, `added: List[str]`, `removed: List[str]`, `changed: List[str]`, `warnings: List[str]`, `text_diff: List[str]`, `etag: str` |
| `RawSaveResponse` | erbt von `RawPreviewResponse`, `written: bool`, `unchanged: bool`, `new_etag: str`, `bot_reload_required: bool`, `message: str` |

### `control_center/schemas/metadata.py`

| Modell | Felder |
|---|---|
| `AlbumSummarySchema` | `artist: str`, `album: str`, `file_count: int`, `health_score: float`, `issue_codes: list[str]` |
| `AlbumsResponse` | `total: int`, `limit: int`, `offset: int`, `albums: list[AlbumSummarySchema]` |
| `ArtistDetailResponse` | `artist: str`, `file_count: int`, `album_count: int`, `health_score: float`, `issue_codes: list[str]`, `albums: list[AlbumSummarySchema]`, `tracks: list[TrackSchema]`, `generated_at: str`?, `stale: bool` |
| `ArtistSummarySchema` | `artist: str`, `file_count: int`, `album_count: int`, `health_score: float`, `issue_codes: list[str]` |
| `ArtistsOverviewResponse` | `total: int`, `artists: list[ArtistSummarySchema]`, `generated_at: str`?, `stale: bool`, `stale_reason: str`? |
| `ArtistsResponse` | `total: int`, `limit: int`, `offset: int`, `artists: list[ArtistSummarySchema]` |
| `MappingSummaryResponse` | `artists: int`, `channels: int`, `hierarchy: int`, `rules: int`, `aliases: int`, `unique_primary_genres: int` |
| `ReportRefreshResponse` | `refreshed: bool`, `generated_at: str`?, `total_files: int`? |
| `TrackSchema` | `relative_path: str`, `filename: str`, `extension: str`, `file_size: int`, `library_section: str`, `artist_directory: str`?, `album_directory: str`?, `artist: str`?, `album_artist: str`?, `title: str`?, `album: str`?, `year: str`?, `genre: str`?, `track_number: int`?, `disc_number: int`?, `mb_recording_id: str`?, `mb_release_id: str`?, `isrc: str`?, `integrated_lufs: float`?, `issue_codes: list[str]`, `health_score: float`? |
| `TracksResponse` | `total: int`, `limit: int`, `offset: int`, `tracks: list[TrackSchema]` |

### `control_center/schemas/music_intelligence.py`

| Modell | Felder |
|---|---|
| `ArtistCoversResponse` | `artists: dict[str, str]` (Name in Kleinschreibung → Cover-ID) |
| `ArtistProfileResponse` | `name: str`, `description: str`, `genres: list[str]`, `genre_source: Literal['mapping', 'tracks']`, `genre_distribution: list[CountedName]`, `own_tracks: int`, `appearances: int`, `albums: int`, `plays: int`, `median_bpm: int`?, `bpm_distribution: list[CountedName]`, `years: list[CountedName]`, `collaborators: list[CountedName]`, `similar: list[ArtistSuggestion]`, `discogs: DiscogsEvidence`? |
| `ArtistSuggestion` | `name: str`, `score: float`, `reasons: list[str]`, `own_tracks: int`, `appearances: int`, `plays: int`, `genres: list[str]`, `genre_source: Literal['mapping', 'tracks', 'shared_tracks']`, `bpm: int`?, `sample_tracks: list[str]`, `shared_genres: int`? (nur `/similar-artists` und Artist-Profil), `unheard_tracks: int`? (nur `rediscover`), `matched_artists: int`? (nur bei mehreren gewählten Artists) |
| `CountedName` | `name: str`, `count: int` |
| `DiscogsEvidence` | `genres: list[CountedName]`, `styles: list[CountedName]`, `release_count: int` |
| `DiscoveryPeriod` | `days: int`, `start: Optional[str]`, `end: Optional[str]`, `plays: int` |
| `TrackSuggestion` | `id: str`, `title: str`, `artist: str`, `year: Optional[int]`, `bpm: Optional[int]`, `genres: list[str]`, `plays: int`, `reasons: list[str]`, `matching_genres: int` (Genres, die im Zeitraum oft liefen), `shared_genres: int`? (nur `/similar-tracks`), `album: str`, `duration: int`, `starred: bool` |
| `SimilarTrack` | wie `TrackSuggestion`, dazu `sources: list[Literal['local', 'audiomuse']]` (leer bei `local`), `match: Literal['exact', 'matched']`? (nur mit AudioMuse) |
| `SimilarSource` | `name: Literal['local', 'audiomuse']`, `status: Literal['ok', 'not_configured', 'not_analyzed', 'unavailable']`, `candidates: int`, `matched: int`, `ambiguous: int`, `unmatched: int` |
| `RecommendationState` | `status: Literal['later', 'not_interested', 'discovered', 'in_playlist']`, `updated_at: str` |
| `RecommendationStateResponse` | `success: bool`, `keys: list[str]`, `state: RecommendationState`? |
| `DiscoveryEventsResponse` | `recorded: int` |
| `NewReleasesResponse` | `releases: list[NewRelease]`, `in_library: int`, `checked_at: str`? (letzte Antwort von MusicBrainz), `stale: bool` (Prüfung fällig), `complete: bool`, `artists_total: int`, `artists_known: int` (mit MusicBrainz-Kennung) |
| `NewRelease` | `id: str`, `title: str`, `kind: Literal['album', 'ep', 'single']`, `note: str` (Live, Remix), `date: str`, `credit: str` (Angabe von MusicBrainz), `artist: str` (Name in der Library), `plays: int`, `groups: list[Literal['favorite', 'often', 'discovered']]`, `reasons: list[str]` |
| `MarkedItem` | wie `RecommendationState`, dazu `recommendation_id: str`, `content_type: Literal['track', 'artist', 'release']`, `content_id: str`? (leer: nicht mehr in der Library), `name: str`, `artist: str` |
| `DiscoveryEvent` | `event_type: str`, `name: str`, `content_type: str`, `timestamp: str` |
| `DiscoveryStateResponse` | `items: list[MarkedItem]`, `events: list[DiscoveryEvent]` (neueste 50, ohne Anzeigen), `shown_total: int`, `state_available: bool` |
| `DiscoveryResponse` | `history_available: bool`, `period: DiscoveryPeriod`, `daily: TrackSuggestion`?, `states: dict[str, RecommendationState]` (Schlüssel `track:<ID>`, `artist:<Name in Kleinschreibung>` oder `release:<MusicBrainz-ID>`), `state_available: bool`, `for_you: list[TrackSuggestion]`, `unheard: list[TrackSuggestion]`, `unheard_total: int`, `genres: list[CountedName]` (Anzahl = nie abgespielte Titel), `favorites: list[ArtistSuggestion]`, `new_artists: list[ArtistSuggestion]`, `rediscover: list[ArtistSuggestion]`, `long_unplayed: list[LongUnplayed]`, `artists: list[str]` |
| `LibrarySummaryResponse` | `tracks: int`, `artists: int`, `albums: int`, `genres: list[CountedName]`, `bpm_distribution: list[CountedName]`, `recently_added: list[RecentTrack]` |
| `LongUnplayed` | `kind: Literal['artist', 'track']`, `name: str`, `artist: str`, `cover_id: str`?, `bpm: int`?, `plays: int`, `last_played: str` |
| `PlaylistOptionsResponse` | `total_tracks: int`, `history_available: bool`, `genres: list[CountedName]`, `artists: list[CountedName]`, `presets: list[dict]` |
| `PlaylistPreviewResponse` | `tracks: list[PreviewTrack]`, `matched: int`, `duplicates_removed: int`, `duration: int`, `history_available: bool` |
| `PlaylistPlanResponse` | `name: str`, `song_count: int`, `changed: str`, `readonly: bool`, `new_tracks: int`, `already_in: list[str]` |
| `PlaylistSaveResponse` | `success: bool`, `playlist_id: str`, `song_count: int` (geschriebene Songs) |
| `PreviewTrack` | `id: str`, `title: str`, `artist: str`, `album: str`, `year: int`?, `bpm: int`?, `genres: list[str]`, `plays: int`, `duration: int` |
| `RecentTrack` | `title: str`, `artist: str`, `added: str` |
| `SimilarTracksResponse` | `track: TrackSuggestion`, `tracks: list[SimilarTrack]`, `requested` und `strategy: Literal['local', 'similarity', 'flow', 'hybrid']` (verlangt und angewendet), `fallback_reason: Literal['not_configured', 'not_analyzed', 'unavailable']`?, `strategies: list[…]` (derzeit wählbar), `sources: list[SimilarSource]` |
| `MoodsResponse` | `available: bool` (AudioMuse ist eingerichtet), `moods: list[{key: str, label: str}]`, `groups: list[{label: str, terms: list[{key: str, label: str}]}]` |
| `SoundSearchResponse` | `status: Literal['ok', 'not_configured', 'search_off', 'unavailable', 'not_understood']`, `label: str`, `searched: str` (Suchtext an AudioMuse), `unknown: list[str]` (weggelassene Wörter), `tracks: list[TrackSuggestion]` (leer, wenn `status` nicht `ok` ist) |
| `SimilarArtistsResponse` | `artist: str`, `artists: list[str]`, `similar: list[ArtistSuggestion]` |

### `control_center/schemas/navidrome.py`

| Modell | Felder |
|---|---|
| `AlbumDetailResponse` | `id: str`, `name: str`, `artist: str`?, `artist_id: str`?, `cover_art: str`?, `year: int`?, `song_count: int`?, `duration: int`?, `starred: bool`, `songs: List[SongItem]` |
| `AlbumItem` | `id: str`, `name: str`, `artist: str`?, `artist_id: str`?, `cover_art: str`?, `song_count: int`?, `year: int`?, `starred: bool` |
| `AlbumListResponse` | `items: List[AlbumItem]`, `page: int`, `page_size: int`, `total: int`?, `has_next: bool` |
| `ArtistDetailResponse` | `id: str`, `name: str`, `album_count: int`?, `starred: bool`, `albums: List[AlbumItem]` |
| `ArtistItem` | `id: str`, `name: str`, `album_count: int`?, `starred: bool` |
| `ArtistListResponse` | `items: List[ArtistItem]`, `page: int`, `page_size: int`, `total: int`, `has_next: bool` |
| `FavoriteMutationResponse` | `success: bool`, `kind: str`, `id: str`, `starred: bool` |
| `FavoritesResponse` | `artists: List[ArtistItem]`, `albums: List[AlbumItem]`, `songs: List[SongItem]` |
| `GenreDetailResponse` | `name: str`, `songs: List[SongItem]` |
| `GenreItem` | `name: str`, `song_count: int`? |
| `GenreListResponse` | `items: List[GenreItem]` |
| `NavidromeStatusResponse` | `connected: bool`, `artist_count: int`? |
| `NewestAlbumsResponse` | `items: List[AlbumItem]`, `page: int`, `page_size: int`, `has_next: bool` |
| `PlaylistAddSongsResponse` | `success: bool`, `playlist_id: str`, `added: int` |
| `PlaylistDetailResponse` | `id: str`, `name: str`, `owner: str`?, `song_count: int`, `duration: int`?, `songs: List[SongItem]` |
| `PlaylistItem` | `id: str`, `name: str`, `song_count: int`, `owner: str`?, `duration: int`?, `public: bool`?, `readonly: bool` (von Navidrome erzeugt) |
| `PlaylistListResponse` | `items: List[PlaylistItem]`, `page: int`, `page_size: int`, `total: int`, `has_next: bool` |
| `PlaylistMutationResponse` | `success: bool`, `playlist_id: str`?, `name: str`? |
| `RandomSongsResponse` | `songs: List[SongItem]` |
| `ScanTriggerResponse` | `success: bool`, `returncode: int`, `stdout: str`, `stderr: str` |
| `ScrobbleResponse` | `success: bool` |
| `SearchResponse` | `artists: List[ArtistItem]`, `albums: List[AlbumItem]`, `songs: List[SongItem]` |
| `SongDetailResponse` | erbt von `SongItem`, `genre: str`?, `genres: List[str]`, `play_count: int`?, `cover_art: str`? |
| `SongItem` | `id: str`, `title: str`, `artist: str`?, `artist_id: str`?, `album: str`?, `album_id: str`?, `duration: int`?, `track: int`?, `year: int`?, `starred: bool` |
| `TopSongsResponse` | `artist_id: str`, `artist_name: str`, `songs: List[SongItem]` |

### `control_center/schemas/repair.py`

| Modell | Felder |
|---|---|
| `AlbumCoverItemSchema` | `album_id: str`, `artist: str`?, `album: str`?, `dimensions: list[str]`, `tracks: list[AlbumTrackSchema]`, `target: AlbumCoverTargetSchema`?, `tracks_to_change: int`, `can_execute: bool` |
| `AlbumCoverPreviewResponse` | `report_scanned_at: str`?, `stale: bool`, `total: int`, `albums: list[AlbumCoverItemSchema]` |
| `AlbumCoverTargetSchema` | `path: str`, `width: int`?, `height: int`?, `sha256: str`? |
| `AlbumReleaseGroupSchema` | `release_id: str`, `count: int`, `tracks: list[str]` |
| `AlbumReleaseItemSchema` | `album_id: str`, `artist: str`?, `album: str`?, `tracks: list[AlbumTrackSchema]`, `groups: list[AlbumReleaseGroupSchema]`, `tracks_without_id: int` |
| `AlbumReleasePreviewResponse` | `report_scanned_at: str`?, `stale: bool`, `total: int`, `albums: list[AlbumReleaseItemSchema]` |
| `AlbumTrackSchema` | `path: str`, `title: str`?, `track_number: int`?, `cover: str`?, `action: str`?, `reason: str`?, `release_id: str`? |
| `ArtistRepairPlanResponse` | `plan_schema_version: str`, `health_score: float`?, `artists: list[ArtistRepairSummarySchema]` |
| `ArtistRepairSummarySchema` | `artist: str`, `l3_count: int`, `total: int` |
| `CoverRepairPreviewResponse` | `report_scanned_at: str`?, `stale: bool`, `total: int`, `counts_by_issue_code: dict[str, int]`, `candidates: list[RepairCandidateSchema]` |
| `MetadataRepairPreviewResponse` | erbt von `CoverRepairPreviewResponse` |
| `RepairCandidateSchema` | `issue_code: str`, `action: str`, `level: str`, `disposition: str`, `severity: str`, `scope: str`, `path: str`?, `artist: str`?, `album: str`?, `title: str`?, `related_files: list[str]`, `reuses_component: str`, `requires_approval: bool`, `requires_external: bool`, `is_destructive: bool`, `expected_change: str`, `issue_message: str` |
| `RepairHistoryEntry` | `repair_id: str`, `kind: str`, `level: str`, `status: str`, `started_at: str`, `finished_at: str`, `triggered_by: str`, `artist: str`?, `status_counts: dict[str, int]`, `affected_files: list[str]`, `finding_ids: list[str]`?, `resolved_finding_ids: list[str]`?, `issue_codes: list[str]`?, `regressed_issue_codes: list[str]`?, `target_count: int`? |
| `RepairHistoryResponse` | `runs: list[RepairHistoryEntry]`, `total: int` |
| `RepairPlanResponse` | `plan_schema_version: str`, `health_score: float`?, `counts_by_level: dict[str, int]`, `actionable_total: int`, `manual_review_total: int`, `unmapped_issue_codes: list[str]`, `candidates: list[RepairCandidateSchema]` |
| `RepairStatisticsResponse` | `total_runs: int`, `total: int`, `success: int`, `failed: int`, `skipped: int`, `most_common_issue_codes: list[tuple[str, int]]` |

### `control_center/schemas/runtime_snapshot.py`

| Modell | Felder |
|---|---|
| `DuplicateSessionResponse` | `total_checks: int`, `url_duplicates_found: int`, `content_duplicates_found: int`, `new_entries_added: int`, `duplicates_skipped: int`, `duplicate_rate: float`, `savings_percentage: float` |
| `ErrorSnapshotResponse` | `total_exceptions: int`, `by_category: Dict[str, int]`, `by_severity: Dict[str, int]`, `by_module: Dict[str, int]`, `by_type: Dict[str, int]`, `total_handled: int`, `avg_processing_time: float`, `recovery_success_rate: float`, `recent: List[RecentErrorResponse]` |
| `RecentErrorResponse` | `id: str`?, `timestamp: str`?, `type: str`?, `category: str`?, `severity: str`?, `module: str`?, `message: str` |
| `RuntimeSnapshotResponse` | `status: Literal['available', 'stale', 'missing', 'corrupt']`, `message: str`?, `age_seconds: float`?, `generated_at: str`?, `bot_started_at: str`?, `interval_seconds: int`?, `errors: ErrorSnapshotResponse`?, `duplicates: DuplicateSessionResponse`? |

### `control_center/schemas/statistics.py`

| Modell | Felder |
|---|---|
| `ActivityBucket` | `label: str`, `plays: int`? (Zukunft: `null`), `listening_seconds: int`?, `plays_with_duration: int`? |
| `GenreStatsResponse` | `has_data: bool`, `navidrome_username: str`, `total_plays_with_genre: int`?, `top_genres: list[TopEntry]` |
| `MusicDnaResponse` | `has_data: bool`, `navidrome_username: str`, `total_plays: int`?, `unique_songs: int`?, `top_genres_pct: list[PctEntry]`, `top_artists_pct: list[PctEntry]`, `time_of_day_pct: TimeOfDayPct`?, `repeat_rate_pct: float`? |
| `NamedCount` | `name: str`, `count: int` |
| `PctEntry` | `label: str`, `pct: float` |
| `RankedTitle` | `title: str`, `artist: str`, `count: int`, `cover_id: str`? |
| `RecapMonth` | `month: int`, `name: str`, `plays: int`, `listening_seconds: int`, `plays_with_duration: int`, `top_artists: list[NamedCount]`, `top_genres: list[NamedCount]`, `plays_with_genre: int`, `new_artists: int`, `median_bpm: int`? |
| `RecapPrevious` | `total_plays: int`, `listening_seconds: int`, `plays_with_duration: int`, `total_artists: int`, `total_albums: int` |
| `RecapResponse` | `has_data: bool`, `year: int`?, `month: int`?, `total_plays: int`, `listening_seconds: int`, `plays_with_duration: int`, `total_songs: int`, `total_artists: int`, `total_albums: int`, `top_artists: list[NamedCount]`, `top_tracks: list[RankedTitle]`, `top_albums: list[RankedTitle]`, `top_genres: list[NamedCount]`, `plays_with_genre: int`, `bpm_distribution: list[NamedCount]`, `plays_with_bpm: int`, `median_bpm: int`?, `new_artists: list[str]`, `new_artist_count: int`, `new_artists_reliable: bool`, `previous_total_plays: int`?, `previous: RecapPrevious`? (nur bei vollständig aufgezeichneter Vorperiode), `time_of_day: TimeOfDayCount`, `months: list[RecapMonth]`, `available_years: list[int]`, `first_entry: str`?, `missing_months: list[str]` |
| `StatisticsResponse` | `has_data: bool`, `navidrome_username: str`, `period: str`?, `period_start: str`?, `period_end: str`?, `total_plays: int`?, `top_artists: list[TopEntry]`, `top_songs: list[TopEntry]`, `top_artists_split: list[TopEntry]`, `activity: list[ActivityBucket]` |
| `TimeOfDayCount` | `morgens: int`, `nachmittags: int`, `abends: int`, `nachts: int` |
| `TimeOfDayPct` | `morgens: float`, `nachmittags: float`, `abends: float`, `nachts: float` |
| `TimelineResponse` | `has_data: bool`, `navidrome_username: str`?, `period_start: str`?, `period_end: str`?, `track_count: int`?, `listening_seconds: int`?, `top_artist: TopEntry`?, `top_album: TopEntry`?, `top_genre: TopEntry`?, `most_replayed_track: TopEntry`?, `new_track_count: int`?, `recent_tracks: list[TimelineTrack]` |
| `TimelineTrack` | `title: str`, `artist: str`, `album: str`, `played_at: str`, `cover_id: str`? |
| `TopEntry` | `label: str`, `count: int` |

### `control_center/schemas/system_status.py`

| Modell | Felder |
|---|---|
| `SystemStatusResponse` | `cpu_percent: float`, `cpu_count: int`, `memory_percent: float`, `memory_used_mb: float`, `memory_total_mb: float`, `disk_percent: float`, `disk_used_gb: float`, `disk_total_gb: float`, `bot_service_name: str`, `bot_service_active: bool`?, `bot_started_at: str`?, `bot_uptime_seconds: int`?, `bot_uptime_formatted: str`?, `platform_os: str`?, `platform_release: str`?, `platform_python: str`?, `platform_arch: str`?, `load_avg_1: float`?, `load_avg_5: float`?, `load_avg_15: float`?, `swap_percent: float`?, `swap_used_gb: float`?, `swap_total_gb: float`? |
