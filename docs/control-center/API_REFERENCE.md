# Control Center — API-Referenz

[Hauptdokumentation: Control Center](../CONTROL_CENTER.md) · [Index](../INDEX.md)

Alle HTTP-Endpunkte des Web-Control-Centers, aus den Routern in
`control_center/routers/` ausgelesen. Request- und Response-Modelle stehen in
`control_center/schemas/`; FastAPI liefert das vollständige Schema zur Laufzeit
unter `/openapi.json` und `/docs`.
Die Antwortfelder stehen in [API-Antworten](API_RESPONSES.md). Erfolgsstatus ist
`200`, sofern in der Response-Spalte nichts anderes steht.

## Konventionen

- **Auth:** signiertes Session-Cookie `cc_session` (7 Tage). `Session` = angemeldet,
  ohne Mindestrolle; `keine` = ohne Anmeldung. Rollen: `PUBLIC < USER < MODERATOR <
  ADMIN < OWNER` (`services/access_control.py`). Navidrome-Logins sind auf
  höchstens `ADMIN` begrenzt.
- **Origin:** `ja` = zusätzliche Same-Origin-Prüfung (`verify_same_origin`).
- **Fehlerformat:** `{"error": {"code", "message", "request_id"?}}`
  (`control_center/app.py`). Unerwartete Fehler: `500 INTERNAL_ERROR`.
- **„dynamisch“** (Fehlerspalte): Status und Code werden erst zur Laufzeit aus der
  Ausnahme der Fachschicht abgeleitet.
- **Fehlerspalte:** im Router ausgelöste `HTTPException`s, auch aus seinen
  Hilfsfunktionen. Nutzen mehrere Routen denselben Fehler-Helfer, sind dessen Codes
  bei allen genannt; nicht jede Route kann jeden davon auslösen. Immer zusätzlich
  möglich: `401 NOT_AUTHENTICATED`/`SESSION_INVALID`, `403 FORBIDDEN`,
  `403 ORIGIN_CHECK_FAILED` und `422` (Parametervalidierung durch FastAPI).

Die HTML-Seiten-Routen (`routers/ui.py`) sind unter
[Control Center](../CONTROL_CENTER.md#seiten) beschrieben.

Stand: 198 API-Endpunkte, davon 98 schreibend.

## `control_center/routers/admin.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/users` | `get_users()` | ADMIN | — | — | `UsersResponse` | — |
| `POST /api/v1/admin/users` | `post_create_user()` | ADMIN | ja | body `payload: CreateUserRequest` | 201 `UserDetailResponse` | 409 USER_ALREADY_EXISTS<br>422 USER_VALIDATION_ERROR<br>500 USER_DATA_WRITE_FAILED |
| `POST /api/v1/admin/web-users` | Backlog 9: Web-Benutzer ohne Telegram anlegen = Freischaltung für den Login mit Navidrome-Benutzer. Vergibt eine negative ID (unter dem user_data-Lock). … — `post_create_web_user()` | ADMIN | ja | body `payload: CreateWebUserRequest` | 201 `UserDetailResponse` | 403 OWNER_PROMOTION_DENIED<br>409 USER_ALREADY_EXISTS<br>422 USER_VALIDATION_ERROR<br>500 USER_DATA_WRITE_FAILED |
| `PATCH /api/v1/admin/users/{telegram_id}/navidrome` | `patch_navidrome_user()` | ADMIN | ja | path `telegram_id: str`<br>body `payload: UpdateNavidromeRequest` | `UserDetailResponse` | 404 USER_NOT_FOUND<br>422 USER_VALIDATION_ERROR<br>500 USER_DATA_WRITE_FAILED |
| `PATCH /api/v1/admin/users/{telegram_id}/role` | `patch_user_role()` | ADMIN | ja | path `telegram_id: str`<br>body `payload: UpdateRoleRequest` | `UserDetailResponse` | 403 OWNER_PROMOTION_DENIED<br>404 USER_NOT_FOUND<br>422 USER_VALIDATION_ERROR<br>500 USER_DATA_WRITE_FAILED |
| `PATCH /api/v1/admin/users/{telegram_id}/permissions` | `patch_user_permissions()` | ADMIN | ja | path `telegram_id: str`<br>body `payload: UpdatePermissionsRequest` | `UserDetailResponse` | 404 USER_NOT_FOUND<br>422 USER_VALIDATION_ERROR<br>500 USER_DATA_WRITE_FAILED |
| `DELETE /api/v1/admin/users/{telegram_id}` | `delete_user()` | ADMIN | ja | path `telegram_id: str` | `DeleteUserResponse` | 404 USER_NOT_FOUND<br>500 USER_DATA_WRITE_FAILED |

## `control_center/routers/admin_cover.py`

`cover-edit/preview` und `cover-edit/execute` erwarten zusätzlich das Bild als rohen Request-Body (`_read_cover`); die Tabelle zeigt nur die Query-Parameter.

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `POST /api/v1/admin/maintenance/cover-edit/preview` | `post_cover_preview()` | ADMIN | ja | query `artist: str`<br>query `target: str`<br>query `scope: str` | `—` | 413<br>415<br>422 |
| `POST /api/v1/admin/maintenance/cover-edit/execute` | `post_cover_execute()` | ADMIN | ja | query `artist: str`<br>query `target: str`<br>query `scope: str` | `—` | 413<br>415<br>422 |
| `POST /api/v1/admin/maintenance/cover-edit/fetch-auto` | `post_cover_fetch_auto()` | ADMIN | ja | body `req: AutoCoverRequest` | `—` | 400<br>404<br>500 |
| `POST /api/v1/admin/maintenance/cover-edit/debug-log` | `js_debug_log()` | ADMIN | ja | body `payload: dict` | `—` | — |

## `control_center/routers/admin_duplicates.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/duplicates/stats` | `get_duplicate_cache_stats()` | ADMIN | — | — | `DuplicateCacheStatsResponse` | — |
| `POST /api/v1/admin/duplicates/clear` | `clear_duplicate_cache()` | ADMIN | ja | body `payload: ClearDuplicateCacheRequest` | `ClearDuplicateCacheResponse` | 422 CONFIRMATION_REQUIRED |

## `control_center/routers/admin_maintenance.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/maintenance/artist-casing/preview` | `get_artist_casing_preview()` | ADMIN | — | query `artist: str` | `MaintenancePreviewResponse` | — |
| `POST /api/v1/admin/maintenance/artist-casing/execute` | `post_artist_casing_execute()` | ADMIN | ja | query `artist: str` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING |
| `GET /api/v1/admin/maintenance/legacy-genre-cleanup/preview` | `get_legacy_genre_cleanup_preview()` | ADMIN | — | query `artist: str` | `MaintenancePreviewResponse` | — |
| `POST /api/v1/admin/maintenance/legacy-genre-cleanup/execute` | `post_legacy_genre_cleanup_execute()` | ADMIN | ja | query `artist: str` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING |
| `GET /api/v1/admin/maintenance/artist-rename/preview` | `get_artist_rename_preview()` | ADMIN | — | query `artist: str`<br>query `new_artist: str` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/artist-rename/execute` | `post_artist_rename_execute()` | ADMIN | ja | body `payload: ArtistRenameRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/title-edit/preview` | `get_title_edit_preview()` | ADMIN | — | query `artist: str`<br>query `rel_path: str`<br>query `new_title: str` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/title-edit/execute` | `post_title_edit_execute()` | ADMIN | ja | body `payload: TitleEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/album-edit/preview` | `get_album_edit_preview()` | ADMIN | — | query `artist: str`<br>query `album: str`<br>query `new_album: str` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/album-edit/execute` | `post_album_edit_execute()` | ADMIN | ja | body `payload: AlbumEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/albumartist-edit/preview` | `get_album_artist_edit_preview()` | ADMIN | — | query `artist: str`<br>query `album: str`<br>query `new_album_artist: str` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/albumartist-edit/execute` | `post_album_artist_edit_execute()` | ADMIN | ja | body `payload: AlbumArtistEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/year-edit/preview` | `get_year_edit_preview()` | ADMIN | — | query `artist: str`<br>query `album: str`<br>query `new_year: str` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/year-edit/execute` | `post_year_edit_execute()` | ADMIN | ja | body `payload: YearEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/track-number-edit/preview` | `get_track_number_edit_preview()` | ADMIN | — | query `artist: str`<br>query `rel_path: str`<br>query `new_track_number: int` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/track-number-edit/execute` | `post_track_number_edit_execute()` | ADMIN | ja | body `payload: TrackNumberEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |
| `GET /api/v1/admin/maintenance/feature-artists-edit/current` | `get_feature_artists_edit_current()` | ADMIN | — | query `artist: str`<br>query `rel_path: str` | `_FeatureArtistsCurrentResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/feature-artists-edit/preview` | `post_feature_artists_edit_preview()` | ADMIN | ja | body `payload: FeatureArtistsEditRequest` | `MaintenancePreviewResponse` | 422 MAINTENANCE_VALIDATION_ERROR |
| `POST /api/v1/admin/maintenance/feature-artists-edit/execute` | `post_feature_artists_edit_execute()` | ADMIN | ja | body `payload: FeatureArtistsEditRequest` | `MaintenanceExecuteResponse` | 409 REPAIR_ALREADY_RUNNING<br>422 MAINTENANCE_VALIDATION_ERROR |

## `control_center/routers/admin_operations.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/system/status` | `get_system_status()` | ADMIN | — | — | `SystemStatusResponse` | — |
| `GET /api/v1/admin/backups` | `get_backups()` | ADMIN | — | query `backup_type: str` | `BackupListResponse` | 422 INVALID_BACKUP_TYPE |
| `POST /api/v1/admin/backups` | `post_create_backup()` | ADMIN | ja | body `payload: CreateBackupRequest` | `JobSchema` | — |
| `DELETE /api/v1/admin/backups/{filename}` | `delete_backup()` | ADMIN | ja | path `filename: str` | `DeleteBackupResponse` | 404 BACKUP_NOT_FOUND<br>422 INVALID_BACKUP_FILENAME |
| `GET /api/v1/admin/maintenance` | `get_maintenance_status()` | ADMIN | — | — | `MaintenanceStatusResponse` | — |
| `POST /api/v1/admin/maintenance` | `post_set_maintenance()` | ADMIN | ja | body `payload: SetMaintenanceRequest` | `MaintenanceStatusResponse` | — |
| `POST /api/v1/admin/system/restart` | `post_restart()` | ADMIN | ja | — | `RestartResponse` | — |

## `control_center/routers/admin_runtime.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/runtime-snapshot` | `get_runtime_snapshot()` | ADMIN | — | — | `RuntimeSnapshotResponse` | — |
| `POST /api/v1/admin/debug-log` | Empfängt Frontend-Logs (ccDebug) und schreibt sie ins Server-Log. — `frontend_debug_log()` | ADMIN | nein | body (JSON-Objekt): `msg` (optional, Default: `"No message"`)<br>`data` (optional) | `{"status": "ok"}` | — |

## `control_center/routers/artist_mapping.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/artist-mapping/{area}` | `get_area()` | ADMIN | — | path `area: str` | `—` | 404 ARTIST_MAPPING_NOT_FOUND<br>500 ARTIST_MAPPING_WRITE_FAILED |
| `POST /api/v1/admin/artist-mapping/{area}` | `post_entry()` | ADMIN | ja | path `area: str`<br>body `body: CreateBody` | `—` | 400 ARTIST_MAPPING_INVALID<br>404 ARTIST_MAPPING_NOT_FOUND<br>409 ARTIST_MAPPING_CONFLICT<br>500 ARTIST_MAPPING_WRITE_FAILED |
| `PUT /api/v1/admin/artist-mapping/{area}` | `put_entry()` | ADMIN | ja | path `area: str`<br>body `body: UpdateBody`<br>query `name: str` | `—` | 400 ARTIST_MAPPING_INVALID<br>404 ARTIST_MAPPING_NOT_FOUND<br>409 ARTIST_MAPPING_CONFLICT<br>500 ARTIST_MAPPING_WRITE_FAILED |
| `DELETE /api/v1/admin/artist-mapping/{area}` | `delete_one()` | ADMIN | ja | path `area: str`<br>query `name: str`<br>query `expected_etag: str`<br>body `body: DeleteReasonBody` (`reason`, Pflicht) | `—` | 400 ARTIST_MAPPING_INVALID<br>404 ARTIST_MAPPING_NOT_FOUND<br>409 ARTIST_MAPPING_CONFLICT<br>500 ARTIST_MAPPING_WRITE_FAILED |

## `control_center/routers/auth.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `POST /api/v1/auth/telegram-callback` | `telegram_callback()` | keine | nein | body `payload: TelegramLoginPayload` | `AuthStatusResponse` | 401 TELEGRAM_LOGIN_INVALID |
| `POST /api/v1/auth/navidrome-login` | Backlog 9: Login mit Navidrome-Benutzer (auch ohne Telegram-Konto). Nur für vom Admin freigeschaltete Navidrome-Benutzer; Rolle höchstens ADMIN (Session mit … — `navidrome_login()` | keine | ja | body `payload: NavidromeLoginPayload` | `AuthStatusResponse` | 401 LOGIN_INVALID<br>429 LOGIN_RATE_LIMITED<br>503 NAVIDROME_UNAVAILABLE |
| `POST /api/v1/auth/logout` | Abmelden: löscht das Session-Cookie im Browser. Idempotent - auch ohne (gültige) Session 200. Einschränkung (bewusst, dokumentiert): Die Session ist ein … — `logout()` | keine | ja | — | `AuthStatusResponse` | — |
| `GET /api/v1/auth/whoami` | `whoami()` | Session | — | — | `WhoAmIResponse` | — |

## `control_center/routers/auto_learn.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/auto-learn/featured-artists` | `get_featured()` | ADMIN | — | — | `—` | — |
| `PUT /api/v1/admin/auto-learn/featured-artists` | `put_featured()` | ADMIN | ja | body `body: FeaturedUpdateBody`<br>query `name: str` | `—` | 400 AUTO_LEARN_FEATURED_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `POST /api/v1/admin/auto-learn/featured-artists/promote` | `post_featured_promote()` | ADMIN | ja | body `body: EtagBody`<br>query `name: str` | `—` | 400 AUTO_LEARN_FEATURED_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `DELETE /api/v1/admin/auto-learn/featured-artists` | `delete_featured()` | ADMIN | ja | query `name: str`<br>query `expected_etag: str`<br>body `reason` (Pflicht) | `—` | 400 AUTO_LEARN_FEATURED_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `GET /api/v1/admin/auto-learn/artist-aliases` | `get_aliases()` | ADMIN | — | — | `—` | — |
| `POST /api/v1/admin/auto-learn/artist-aliases` | `post_alias()` | ADMIN | ja | body `body: AliasCreateBody` | `—` | 400 AUTO_LEARN_ALIAS_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `PUT /api/v1/admin/auto-learn/artist-aliases` | `put_alias()` | ADMIN | ja | body `body: AliasUpdateBody`<br>query `name: str` | `—` | 400 AUTO_LEARN_ALIAS_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `DELETE /api/v1/admin/auto-learn/artist-aliases` | `delete_alias()` | ADMIN | ja | query `name: str`<br>query `expected_etag: str`<br>body `reason` (Pflicht) | `—` | 400 AUTO_LEARN_ALIAS_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `GET /api/v1/admin/auto-learn/discogs-artists` | `get_discogs_artists()` | ADMIN | — | — | `—` | — |
| `DELETE /api/v1/admin/auto-learn/discogs-artists` | `delete_discogs_artists()` | ADMIN | ja | query `key: str`<br>query `expected_etag: str`<br>body `reason` (Pflicht) | `—` | 400 AUTO_LEARN_DISCOGS_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |
| `POST /api/v1/admin/auto-learn/discogs-artists/secondary-genres` | `post_discogs_secondary()` | ADMIN | ja | body `body: DiscogsSecondaryBody` | `—` | 400 AUTO_LEARN_DISCOGS_INVALID<br>404 AUTO_LEARN_NOT_FOUND<br>409 AUTO_LEARN_CONFLICT<br>500 AUTO_LEARN_WRITE_FAILED |

## `control_center/routers/bpm.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/music-intelligence/bpm/next-steps` | `get_next_steps()` | ADMIN | — | — | `BpmNextStepsResponse` | — |
| `GET /api/v1/music-intelligence/bpm/tag-precision` | `get_tag_precision()` | ADMIN | — | — | `BpmTagPrecisionResponse` | — |
| `GET /api/v1/music-intelligence/bpm/overview` | `get_overview()` | ADMIN | — | — | `BpmOverviewResponse` | — |
| `GET /api/v1/music-intelligence/bpm/preview` | `get_preview()` | ADMIN | — | — | `BpmPreviewResponse` | — |
| `GET /api/v1/music-intelligence/bpm/history` | `get_history()` | ADMIN | — | — | `BpmHistoryResponse` | — |
| `GET /api/v1/music-intelligence/bpm/history/{repair_id}` | `get_run_detail()` | ADMIN | — | path `repair_id: str` | `BpmRunDetailResponse` | 404 BPM_RUN_NOT_FOUND |
| `POST /api/v1/music-intelligence/bpm/history/{repair_id}/undo` | `start_undo()` | ADMIN | ja | path `repair_id: str`<br>body `payload: BpmUndoRequest` | `JobSchema` | 404 BPM_RUN_NOT_FOUND<br>409 BPM_JOB_RUNNING<br>409 BPM_SCAN_CHANGED<br>409 REPAIR_ALREADY_RUNNING<br>422 BPM_APPLY_INVALID<br>422 CONFIRMATION_REQUIRED |
| `POST /api/v1/music-intelligence/bpm/scan` | `start_scan()` | ADMIN | ja | — | `JobSchema` | dynamisch<br>409 BPM_JOB_RUNNING |
| `POST /api/v1/music-intelligence/bpm/analyze` | `start_analyze()` | ADMIN | ja | body `payload: BpmAnalyzeRequest` | `JobSchema` | dynamisch<br>409 BPM_JOB_RUNNING<br>409 BPM_SCAN_REQUIRED<br>422 BPM_NO_TRACKS<br>503 BPM_ENGINE_UNAVAILABLE |
| `GET /api/v1/music-intelligence/bpm/segment-check` | `get_segment_check()` | ADMIN | — | query `scope: tags\|open` = `tags` | `BpmSegmentCheckResponse` | — |
| `POST /api/v1/music-intelligence/bpm/segment-check` | `start_segment_check()` | ADMIN | ja | body `payload: BpmSegmentStartRequest` | `JobSchema` | dynamisch<br>409 BPM_JOB_RUNNING<br>409 BPM_SCAN_CHANGED<br>409 BPM_SEGMENT_SELECTION_CHANGED<br>422 CONFIRMATION_REQUIRED<br>503 BPM_ENGINE_UNAVAILABLE |
| `POST /api/v1/music-intelligence/bpm/tag-review/bulk` | `review_plausible_tags()` | ADMIN | ja | body `payload: BpmTagReviewBulkRequest` | `BpmTagReviewBulkResponse` | 409 BPM_SCAN_CHANGED<br>422 CONFIRMATION_REQUIRED |
| `POST /api/v1/music-intelligence/bpm/tag-review` | `review_tag()` | ADMIN | ja | body `payload: BpmTagReviewRequest` | `—` | dynamisch<br>409 BPM_SCAN_CHANGED<br>422 BPM_NO_TRACKS |
| `POST /api/v1/music-intelligence/bpm/apply` | `start_apply()` | ADMIN | ja | body `payload: BpmApplyRequest` | `JobSchema` | dynamisch<br>409 BPM_JOB_RUNNING<br>409 BPM_SCAN_CHANGED<br>409 REPAIR_ALREADY_RUNNING<br>422 BPM_APPLY_INVALID<br>422 CONFIRMATION_REQUIRED |

## `control_center/routers/bpm_reference.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/music-intelligence/bpm/reference/overview` | `get_overview()` | ADMIN | — | — | `RefOverviewResponse` | — |
| `GET /api/v1/music-intelligence/bpm/reference/tracks` | `get_tracks()` | ADMIN | — | — | `RefTracksResponse` | — |
| `GET /api/v1/music-intelligence/bpm/reference/worksheet` | `get_worksheet()` | ADMIN | — | — | CSV-Datei | — |
| `POST /api/v1/music-intelligence/bpm/reference/import/preview` | `import_preview()` | ADMIN | ja | body `payload: RefImportPreviewRequest` | `—` | — |
| `POST /api/v1/music-intelligence/bpm/reference/import/commit` | `import_commit()` | ADMIN | ja | body `payload: RefImportCommitRequest` | `—` | dynamisch<br>409 REFERENCE_CONTENT_CHANGED<br>422 CONFIRMATION_REQUIRED<br>500 REFERENCE_STORE_WRITE_FAILED |
| `POST /api/v1/music-intelligence/bpm/reference/link` | `set_link()` | ADMIN | ja | body `payload: RefLinkRequest` | `RefLinkResponse` | dynamisch<br>404 REFERENCE_LINK_NOT_FOUND<br>409 BPM_SCAN_REQUIRED<br>500 REFERENCE_STORE_WRITE_FAILED |
| `POST /api/v1/music-intelligence/bpm/reference/link/bulk` | Bestaetigt eindeutige Treffer mit Uebereinstimmung gesammelt. Nur der Referenzspeicher wird geschrieben. — `bulk_confirm()` | ADMIN | ja | body `payload: RefBulkConfirmRequest` | `RefBulkConfirmResponse` | dynamisch<br>409 BPM_SCAN_REQUIRED<br>422 CONFIRMATION_REQUIRED<br>422 REFERENCE_BULK_INVALID<br>500 REFERENCE_STORE_WRITE_FAILED |
| `POST /api/v1/music-intelligence/bpm/reference/apply` | Schreibt den Analyse-Wert aller bestaetigten Referenz-Uebereinstimmungen. — `apply_confirmed()` | ADMIN | ja | body `payload: RefApplyRequest` | `RefApplyResponse` | dynamisch<br>409 BPM_SCAN_CHANGED<br>422 CONFIRMATION_REQUIRED<br>422 REFERENCE_APPLY_EMPTY |

## `control_center/routers/bpm_tag_audit.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/music-intelligence/bpm/tag-audit` | `get_tag_audit()` | ADMIN | — | — | `TagAuditResponse` | — |

## `control_center/routers/downloads.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/downloads/history` | `get_download_history()` | ADMIN | — | query `limit: int` | `DownloadHistoryResponse` | — |

## `control_center/routers/findings.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/findings` | `get_open_findings()` | ADMIN | — | — | `list[FindingCategoryGroup]` | 500 FINDINGS_REGISTRY_INVALID |
| `GET /api/v1/library/findings/summary` | `get_findings_summary()` | ADMIN | — | — | `FindingsSummaryResponse` | 500 FINDINGS_REGISTRY_INVALID |
| `GET /api/v1/library/findings/accepted` | Nachtrag zu Findings Accept/Unaccept: macht akzeptierte Findings im Web sichtbar (bisher nur über Telegram/CLI einsehbar) — schließt den Review-Kreislauf, … — `get_accepted_findings_endpoint()` | ADMIN | — | query `limit: int` | `AcceptedFindingsResponse` | 500 FINDINGS_REGISTRY_INVALID |
| `GET /api/v1/library/findings/{finding_id}/details` | Belege zu EINEM Finding (read-only): warum ist es offen? — `get_finding_details()` | ADMIN | — | path `finding_id: str` | `FindingDetailsResponse` | 404 FINDING_NOT_FOUND<br>500 FINDINGS_REGISTRY_INVALID |
| `POST /api/v1/library/findings/{finding_id}/accept` | `accept_finding_endpoint()` | ADMIN | ja | path `finding_id: str`<br>body `payload: AcceptFindingRequest` | `FindingActionResponse` | 404 FINDING_NOT_FOUND<br>422 REASON_REQUIRED<br>500 FINDINGS_REGISTRY_INVALID |
| `POST /api/v1/library/findings/{finding_id}/review` | Generischer Review-Endpunkt (api_health.md Abschnitt 7) — additiv neben accept/unaccept, kein Ersatz: accept/unaccept bleiben die bestehende, spezialisierte … — `review_finding_endpoint()` | ADMIN | ja | path `finding_id: str`<br>body `payload: ReviewFindingRequest` | `FindingActionResponse` | 404 FINDING_NOT_FOUND<br>422 INVALID_REVIEW_STATUS<br>422 REASON_REQUIRED<br>500 FINDINGS_REGISTRY_INVALID |
| `POST /api/v1/library/findings/{finding_id}/unaccept` | `unaccept_finding_endpoint()` | ADMIN | ja | path `finding_id: str`<br>body `payload: UnacceptFindingRequest` | `FindingActionResponse` | 404 FINDING_NOT_FOUND<br>409 ALREADY_OPEN<br>500 FINDINGS_REGISTRY_INVALID |

## `control_center/routers/health.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/health` | `get_library_health()` | USER | — | — | `LibraryHealthResponse` | — |
| `GET /api/v1/library/health/cached` | Liest den persistenten Library-Health-Report (kein Scan) — Konsument: Overview-Dashboard. Identisches 404-Muster wie routers/library_overview.py:: … — `get_cached_library_health()` | USER | — | — | `CachedLibraryHealthResponse` | 404 LIBRARY_REPORT_MISSING |
| `GET /api/v1/library/health/score-history` | Health-Score-Verlauf ueber mehrere Scans hinweg (services/ library_health/score_history.py — bereits von jedem Scan befuellt, hier erstmals ueber die … — `get_health_score_history()` | USER | — | query `limit: int` | `ScoreHistoryResponse` | — |

## `control_center/routers/jobs.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/jobs` | `list_jobs()` | ADMIN | — | query `limit: int` | `JobListResponse` | — |
| `GET /api/v1/jobs/{job_id}` | `get_job()` | ADMIN | — | path `job_id: str` | `JobSchema` | 404 JOB_NOT_FOUND |
| `POST /api/v1/jobs/demo` | `start_demo_job()` | ADMIN | ja | — | `JobSchema` | — |
| `POST /api/v1/jobs/health-scan` | `start_health_scan_job()` | ADMIN | ja | — | `JobSchema` | — |
| `POST /api/v1/jobs/repair-safe-automatic` | `start_safe_automatic_repair_job()` | ADMIN | ja | — | `JobSchema` | — |
| `POST /api/v1/jobs/repair-level3` | `start_level3_repair_job()` | ADMIN | ja | body `payload: ArtistLevelRepairRequest` | `JobSchema` | 422 ARTIST_REQUIRED |
| `POST /api/v1/jobs/repair-cover` | `start_cover_repair_job()` | ADMIN | ja | body `payload: CoverRepairRequest` | `JobSchema` | 422 INVALID_ISSUE_CODE<br>422 REPORT_SCANNED_AT_REQUIRED |
| `POST /api/v1/jobs/repair-metadata` | `start_metadata_repair_job()` | ADMIN | ja | body `payload: MetadataRepairRequest` | `JobSchema` | 422 INVALID_ISSUE_CODE<br>422 REPORT_SCANNED_AT_REQUIRED |
| `POST /api/v1/jobs/repair-album-cover` | `start_album_cover_job()` | ADMIN | ja | body `payload: AlbumCoverUnifyRequest` | `JobSchema` | 422 ALBUM_FIELD_REQUIRED<br>422 CONFIRMATION_REQUIRED |
| `POST /api/v1/jobs/repair-album-release-id` | `start_album_release_id_job()` | ADMIN | ja | body `payload: ReleaseIdUnifyRequest` | `JobSchema` | 422 ALBUM_FIELD_REQUIRED<br>422 CONFIRMATION_REQUIRED<br>422 INVALID_RELEASE_ID |
| `POST /api/v1/jobs/{job_id}/cancel` | `cancel_job()` | ADMIN | ja | path `job_id: str` | `JobSchema` | 404 JOB_NOT_FOUND |
| `POST /api/v1/jobs/download` | `start_download_job()` | USER | ja | body `payload: DownloadJobRequest` | `JobSchema` | 422 URL_NOT_SUPPORTED |
| `GET /api/v1/jobs/download/{job_id}` | `get_own_download_job()` | USER | — | path `job_id: str` | `JobSchema` | 404 JOB_NOT_FOUND |
| `POST /api/v1/jobs/download/{job_id}/cancel` | `cancel_own_download_job()` | USER | ja | path `job_id: str` | `JobSchema` | 404 JOB_NOT_FOUND |
| `POST /api/v1/jobs/genre-revalidation-preview` | Read-only: fragt Last.fm ab und zeigt, ob die Overturn-Regel eine Aenderung zuliesse. Schreibt nichts. — `start_genre_revalidation_preview_job()` | ADMIN | ja | body `payload: ArtistLevelRepairRequest` | `JobSchema` | 422 ARTIST_INVALID<br>422 ARTIST_REQUIRED |
| `POST /api/v1/jobs/genre-revalidation-apply` | Fragt Last.fm erneut ab und schreibt die Beobachtung NUR, wenn die Overturn-Regel erfuellt ist (sonst keine Mutation). Die Entscheidung trifft der Service, … — `start_genre_revalidation_apply_job()` | ADMIN | ja | body `payload: ArtistLevelRepairRequest` | `JobSchema` | 422 ARTIST_INVALID<br>422 ARTIST_REQUIRED |
| `POST /api/v1/jobs/duplicate-check` | Read-only Dry-Run-Scan: sucht Duplikate für EINEN Artist und zeigt einen Vorschlag, löscht/schreibt nichts. — `start_duplicate_check_job()` | ADMIN | ja | body `payload: ArtistLevelRepairRequest` | `JobSchema` | 422 ARTIST_REQUIRED |

## `control_center/routers/library_artist_lyrics.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `POST /api/v1/library/artists/{artist}/lyrics/preview` | Genius-Suche als Vorschau; keine Mediendatei und kein Produktiv-Journal wird beschrieben. — `preview_artist_lyrics()` | ADMIN | ja | path `artist: str` | `—` | 400<br>409 |
| `POST /api/v1/library/artists/{artist}/lyrics/execute` | Erneute Suche und explizites verlustfreies Einbetten der Lyrics. — `execute_artist_lyrics()` | ADMIN | ja | path `artist: str` | `—` | 400<br>409 |

## `control_center/routers/library_overview.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/artists-overview` | `get_artists_overview()` | ADMIN | — | — | `ArtistsOverviewResponse` | 404 LIBRARY_REPORT_MISSING |
| `POST /api/v1/library/report/refresh` | Aktualisiert den persistenten Library-Report (derselbe Scan und derselbe Speicherort wie Telegram-Doctor: services/library_repair/doctor_runner.py). Nur auf … — `refresh_report()` | ADMIN | ja | — | `ReportRefreshResponse` | 409 REPORT_REFRESH_RUNNING<br>502 REPORT_REFRESH_FAILED |
| `GET /api/v1/library/artists-overview/{artist}` | `get_artist_overview_detail()` | ADMIN | — | path `artist: str` | `ArtistDetailResponse` | 404 ARTIST_NOT_FOUND<br>404 LIBRARY_REPORT_MISSING |

## `control_center/routers/logger.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/logger/files` | Liste aller tatsächlich vorhandenen Logdateien (aktuelle + rotierte + Modul-Dateien), sortiert nach mtime (neueste zuerst). — `get_log_files()` | ADMIN | — | — | `LogFileListResponse` | — |
| `GET /api/v1/admin/logger/files/stats` | Aggregat über alle Logdateien: Anzahl, Gesamtgröße, größte Datei, älteste Datei. Keine Runtime-Aussage, nur Filesystem-Metriken. — `get_log_files_stats()` | ADMIN | — | — | `LogFileStatsResponse` | — |
| `GET /api/v1/admin/logger/files/{name}` | Inhalt + Metadaten einer einzelnen Logdatei. Filter (level/ component/search) und `limit` werden unverändert an services/logs/reader.py::read_logs() … — `get_log_file_detail()` | ADMIN | — | path `name: str`<br>query `level: Optional[str]`<br>query `component: Optional[str]`<br>query `search: Optional[str]`<br>query `limit: int` | `LogFileDetailResponse` | 404 |
| `GET /api/v1/admin/logger/config` | Liefert die persistente Logger-Konfiguration (data/module_logger_config.json). — `get_logger_config()` | ADMIN | — | — | `LoggerConfigResponse` | dynamisch |
| `PATCH /api/v1/admin/logger/config` | Aktualisiert die persistente Logger-Konfiguration. — `patch_logger_config()` | ADMIN | ja | body `body: LoggerConfigPatchRequest` | `LoggerConfigPatchResponse` | dynamisch |
| `GET /api/v1/admin/logger/runtime-status` | Liefert den zuletzt geschriebenen Runtime-Snapshot des Bots (`data/logger_runtime_snapshot.json`). — `get_logger_runtime_status()` | ADMIN | — | — | `LoggerRuntimeStatusResponse` | — |
| `POST /api/v1/admin/logger/apply` | Wendet die persistierte Logger-Konfiguration durch einen kontrollierten Bot-Neustart an. — `post_logger_apply()` | ADMIN | ja | — | `LoggerApplyResponse` | 409<br>429<br>dynamisch<br>409 LOGGER_APPLY_BLOCKED<br>409 LOGGER_CONFIG_MISSING<br>429 LOGGER_APPLY_RATE_LIMITED |

## `control_center/routers/logs.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/logs` | `get_logs()` | ADMIN | — | query `source: Optional[str]`<br>query `level: Optional[str]`<br>query `component: Optional[str]`<br>query `search: Optional[str]`<br>query `job: Optional[str]`<br>query `limit: int` | `LogsResponse` | — |

## `control_center/routers/genre_analysis.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/genre-analysis` | Genre-Analyse (nur lesend); ohne Datenbank `available=false`. — `get_genre_analysis()` | ADMIN | — | — | `GenreAnalysisResponse` | — |
| `GET /api/v1/admin/genre-analysis/audit` | Protokoll der Genre-Änderungen, neueste zuerst. — `get_genre_audit_log()` | ADMIN | — | query `limit` (1–500, Standard 50) | `GenreAuditResponse` | — |
| `POST /api/v1/admin/genre-analysis/decision` | Befund ablehnen/ignorieren/zurückstellen. — `post_genre_decision()` | ADMIN | ja | body `check`, `key`, `reason`, optional `note` (Begründung, bei `ignored` Pflicht), `etag` aus `decision_dialog` | `GenreDecisionResponse` | 400 GENRE_DECISION_INVALID, 409 DECISION_CONFLICT, 422 MAPPING_REASON_REQUIRED |
| `POST /api/v1/admin/genre-analysis/decision/remove` | Befund wieder öffnen. — `post_genre_decision_remove()` | ADMIN | ja | body `check`, `key` | `GenreDecisionResponse` | 400 GENRE_DECISION_INVALID |
| `POST /api/v1/admin/genre-analysis/remove-genres` | Ungenutzte Genres aus der Hierarchie entfernen, alles oder nichts; nur, was die Analyse aktuell zum Entfernen vorschlägt. — `post_remove_genres()` | ADMIN | ja | body `genres` (1–500), `etag` (der Genre-Hierarchie), `reason` (Pflicht) | `GenreRemovalResponse` | 409 MAPPING_CHANGED, 422 MAPPING_INVALID_INPUT, 503 MAPPING_UNAVAILABLE/MAPPING_BACKUP_FAILED |
| `GET /api/v1/admin/genre-analysis/merge-preview` | Zusammenführen mit dem Alias-Ziel: Änderungen und ETag, ohne zu schreiben. — `get_merge_preview()` | ADMIN | — | query `genre` | `GenreMergePreviewResponse` | 409 MAPPING_CHANGED, 422 MAPPING_INVALID_INPUT, 503 MAPPING_UNAVAILABLE |
| `POST /api/v1/admin/genre-analysis/merge` | Manuelle Artist-Zuordnungen auf das Zielgenre umstellen und das Genre aus der Hierarchie entfernen, alles oder nichts. — `post_merge()` | ADMIN | ja | body `genre`, `etag` (aus der Vorschau), `reason` (Pflicht) | `GenreMergeResponse` | 409 MAPPING_CHANGED, 422 MAPPING_INVALID_INPUT, 503 MAPPING_UNAVAILABLE/MAPPING_BACKUP_FAILED |
| `POST /api/v1/admin/genre-analysis/merge/undo` | Zusammenführen zurücknehmen. — `post_merge_undo()` | ADMIN | ja | body: `undo` aus der Antwort von `merge` | `GenreMergeUndoResponse` | 404 MAPPING_BACKUP_NOT_FOUND, 409 MAPPING_CHANGED, 503 MAPPING_UNAVAILABLE |
| `GET /api/v1/admin/mappings/genre-aliases/removal-preview` | Wirkung einer Alias-Entfernung. — `get_alias_removal_preview()` | ADMIN | — | query `key` | `AliasRemovalPreviewResponse` | 404 MAPPING_ENTRY_NOT_FOUND<br>422 MAPPING_INVALID_INPUT<br>503 MAPPING_UNAVAILABLE |
| `DELETE /api/v1/admin/mappings/genre-aliases` | Genau einen Alias entfernen. — `delete_alias()` | ADMIN | ja | query `key`, `etag`, `acknowledged`; body `reason` (Pflicht) | `AliasRemovalResponse` | 404 MAPPING_ENTRY_NOT_FOUND<br>409 MAPPING_CHANGED<br>409 MAPPING_ACKNOWLEDGEMENT_REQUIRED<br>422 MAPPING_INVALID_INPUT<br>503 MAPPING_UNAVAILABLE / MAPPING_BACKUP_FAILED |

## `control_center/routers/mapping_admin.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mappings/{mapping_id}` | Liste aller Eintraege bzw. Werte. Antwort-Schema haengt von der mapping_id ab. — `get_mapping()` | ADMIN | — | path `mapping_id: str` | `—` | 404 MAPPING_UNKNOWN<br>dynamisch |
| `GET /api/v1/admin/mappings/{mapping_id}/entry` | `get_mapping_entry_endpoint()` | ADMIN | — | path `mapping_id: str`<br>query `key: str` | `—` | 404 MAPPING_NO_ENTRIES<br>404 MAPPING_UNKNOWN<br>dynamisch |
| `POST /api/v1/admin/mappings/{mapping_id}/preview` | `post_mapping_preview()` | ADMIN | ja | path `mapping_id: str`<br>body (JSON): siehe [Mapping-Bodies](#mapping-bodies)<br>query `key: Optional[str]` | `—` | 404 MAPPING_UNKNOWN<br>422 MAPPING_INVALID_INPUT<br>dynamisch |
| `PUT /api/v1/admin/mappings/{mapping_id}` | `put_mapping()` | ADMIN | ja | path `mapping_id: str`<br>body (JSON): siehe [Mapping-Bodies](#mapping-bodies)<br>query `key: Optional[str]` | `—` | 422 MAPPING_REASON_REQUIRED (Entfernen ohne `reason`)<br>404 MAPPING_UNKNOWN<br>422 MAPPING_INVALID_INPUT<br>dynamisch |

## `control_center/routers/mapping_audit.py`

| Endpunkt | Zweck | Rolle | Same-Origin | Parameter | Antwort | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mapping-audit` | Gemeinsames Änderungsprotokoll, neueste zuerst. — `get_mapping_audit()` | ADMIN | — | query `area` (mehrfach; leer = alle)<br>query `limit` (1–500, Standard 50) | `MappingAuditResponse` | — |

## `control_center/routers/mapping_backups.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mappings/{mapping_id}/backups` | `get_backups()` | ADMIN | — | path `mapping_id: str` | `BackupListResponse` | — |
| `POST /api/v1/admin/mappings/{mapping_id}/backups/{version_id}/preview` | `post_restore_preview()` | ADMIN | ja | path `mapping_id: str`<br>path `version_id: str` | `RestorePreviewResponse` | — |
| `POST /api/v1/admin/mappings/{mapping_id}/backups/{version_id}/restore` | `post_restore()` | ADMIN | ja | path `mapping_id: str`<br>path `version_id: str`<br>body `body: RestoreBody` | `RestoreResponse` | — |

## `control_center/routers/mapping_checks.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mapping-checks/yaml` | `get_yaml_checks()` | ADMIN | — | — | `—` | — |
| `GET /api/v1/admin/mapping-checks/json` | `get_json_checks()` | ADMIN | — | — | `—` | — |
| `GET /api/v1/admin/mapping-checks/consistency` | `get_consistency_checks()` | ADMIN | — | — | `—` | — |
| `GET /api/v1/admin/mapping-checks/all` | `get_all_mapping_checks()` | ADMIN | — | — | `—` | — |
| `GET /api/v1/admin/mapping-checks/artist-profile` | Gesamtbild eines Artists über alle Mapping-Dateien (nur lesend). — `get_artist_mapping_profile()` | ADMIN | — | query `artist: str` | `—` | 400 ARTIST_PROFILE_UNAVAILABLE |
| `GET /api/v1/admin/mapping-checks/learn-genre` | `get_learn_genre_entries()`; mit `include_confirmed` auch CONFIRMED, `thresholds` und je Eintrag `conflict` (`effective`, `state`) oder `null` | ADMIN | — | query `include_confirmed: bool` | `—` | 500 |
| `DELETE /api/v1/admin/mapping-checks/learn-genre/{artist}` | Löscht einen Eintrag (auch CONFIRMED) samt Beobachtungen, mit Backup. — `delete_learn_genre()` | ADMIN | ja | path `artist: str` (darf `/` enthalten)<br>body `body: LearnGenreDeleteBody` (`expected_etag`, `reason`) | `—` | 400 LEARN_GENRE_DELETE_INVALID<br>409 LEARN_GENRE_CONFLICT<br>500 LEARN_GENRE_WRITE_FAILED |
| `PUT /api/v1/admin/mapping-checks/learn-genre/{artist}` | Ändert Genres eines OBSERVED- oder LEARNED-Eintrags mit ETag-Konfliktschutz. — `put_learn_genre()` | ADMIN | ja | path `artist: str`<br>body `body: LearnGenreUpdateBody` | `—` | 400<br>409<br>400 LEARN_GENRE_UPDATE_INVALID<br>409 LEARN_GENRE_CONFLICT |
| `POST /api/v1/admin/mapping-checks/learn-genre/{artist}/transfer` | Übernimmt einen OBSERVED-/LEARNED-Artist create-only ins Mapping. — `post_transfer_learn_genre()` | ADMIN | ja | path `artist: str`<br>body `body: LearnGenrePromoteBody` | `—` | 400<br>409<br>400 LEARN_GENRE_TRANSFER_INVALID<br>409 ARTIST_ALREADY_EXISTS<br>409 LEARN_GENRE_CONFLICT |
| `POST /api/v1/admin/mapping-checks/learn-genre/{artist}/promote` | Setzt einen OBSERVED-Eintrag ausdrücklich auf LEARNED. — `post_promote_learn_genre()` | ADMIN | ja | path `artist: str`<br>body `body: LearnGenrePromoteBody` | `—` | 400<br>409<br>400 LEARN_GENRE_PROMOTION_INVALID<br>409 LEARN_GENRE_CONFLICT |
| `POST /api/v1/admin/mapping-checks/decision` | Führt eine Option aus dem Entscheidungsdialog aus (Whitelist, gelernten Eintrag löschen, Genre-Verweis ersetzen oder entfernen). — `post_decision()` | ADMIN | ja | body `check`, `key`, `option_id`, `etag`, `reason` (≤ 500 Zeichen) | `—` | 400 DECISION_INVALID<br>409 DECISION_CONFLICT<br>422 MAPPING_REASON_REQUIRED<br>500 DECISION_WRITE_FAILED |
| `POST /api/v1/admin/mapping-checks/consistency/confirm` | `post_confirm_finding()` | ADMIN | ja | body `check`, `key`, `reason` (Pflicht, wenn die Regel eine Korrektur empfiehlt) | `—` | 400<br>400 MAPPING_CHECK_ACTION_INVALID<br>422 MAPPING_REASON_REQUIRED |
| `POST /api/v1/admin/mapping-checks/consistency/unconfirm` | `post_unconfirm_finding()` | ADMIN | ja | body `body: FindingActionBody` | `—` | 400<br>400 MAPPING_CHECK_ACTION_INVALID |

## `control_center/routers/mapping_status.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mappings/status` | `get_mapping_status()` | ADMIN | — | — | `MappingStatusResponse` | — |

## `control_center/routers/mapping_yaml.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/admin/mappings/{mapping_id}/yaml` | `get_yaml()` | ADMIN | — | path `mapping_id: str` | `RawFileResponse` | — |
| `POST /api/v1/admin/mappings/{mapping_id}/yaml/preview` | `post_yaml_preview()` | ADMIN | ja | path `mapping_id: str`<br>body `body: RawBody` | `RawPreviewResponse` | 413 MAPPING_YAML_TOO_LARGE |
| `PUT /api/v1/admin/mappings/{mapping_id}/yaml` | `put_yaml()` | ADMIN | ja | path `mapping_id: str`<br>body `body: RawSaveBody` | `RawSaveResponse` | 413 MAPPING_YAML_TOO_LARGE |

## `control_center/routers/metadata.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/tracks` | `get_tracks()` | ADMIN | — | query `limit: int`<br>query `offset: int`<br>query `issue_code: Optional[str]` | `TracksResponse` | — |
| `GET /api/v1/library/artists` | `get_artists()` | ADMIN | — | query `limit: int`<br>query `offset: int` | `ArtistsResponse` | — |
| `GET /api/v1/library/albums` | `get_albums()` | ADMIN | — | query `limit: int`<br>query `offset: int` | `AlbumsResponse` | — |
| `GET /api/v1/library/mapping-summary` | `get_mapping_summary()` | ADMIN | — | — | `MappingSummaryResponse` | — |

## `control_center/routers/metadata_actions.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/artists/{artist}/genre-preview` | `get_genre_preview()` | ADMIN | — | path `artist: str` | `MaintenancePreviewResponse` | 404 ARTIST_NOT_IN_MAPPING |
| `POST /api/v1/library/artists/{artist}/set-genre` | `post_set_genre()` | ADMIN | ja | path `artist: str` | `MaintenanceExecuteResponse` | 404 ARTIST_NOT_IN_MAPPING<br>409 REPAIR_ALREADY_RUNNING |
| `GET /api/v1/library/artists/genre-mappings` | Gesamtliste mit Status und Herkunft fuer die Artist-Genres-Verwaltung. — `get_all_artist_genre_mappings()` | ADMIN | — | — | `GenreMappingListResponse` | dynamisch |
| `POST /api/v1/library/artists/genre-mappings/alias-replacements/preview` | Vorschau für das gesammelte Übernehmen von Alias-Hinweisen (schreibt nichts). — `post_alias_replacements_preview()` | ADMIN | ja | body `body: AliasBulkBody` | `AliasBulkResponse` | dynamisch |
| `POST /api/v1/library/artists/genre-mappings/alias-replacements` | Ersetzt Alias-Namen bei mehreren Artists mit einer Sicherung und einem Schreibvorgang. — `post_alias_replacements()` | ADMIN | ja | body `body: AliasBulkBody` | `AliasBulkResponse` | dynamisch |
| `GET /api/v1/library/artists/{artist}/genre-mapping` | `get_artist_genre_mapping()` | ADMIN | — | path `artist: str` | `GenreMappingResponse` | dynamisch |
| `POST /api/v1/library/artists/{artist}/genre-mapping/preview` | Reine Vorschau (schreibt nichts): was aendert sich im Mapping? — `post_genre_mapping_preview()` | ADMIN | ja | path `artist: str`<br>body `body: GenreMappingBody` | `GenreMappingPreviewResponse` | dynamisch |
| `PUT /api/v1/library/artists/{artist}/genre-mapping` | `put_artist_genre_mapping()` | ADMIN | ja | path `artist: str`<br>body `body: GenreMappingSaveBody` | `GenreMappingSaveResponse` | dynamisch |
| `DELETE /api/v1/library/artists/{artist}/genre-mapping` | `delete_artist_genre_mapping()` | ADMIN | ja | path `artist: str`<br>body `body: GenreMappingDeleteBody` (`etag`, `reason`) | `GenreMappingDeleteResponse` | dynamisch |

## `control_center/routers/music_intelligence.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/music-intelligence/playlists/options` | `playlist_options()` | USER | — | — | `PlaylistOptionsResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |
| `POST /api/v1/music-intelligence/playlists/preview` | `playlist_preview()` | USER | ja | body `body: PlaylistRulesRequest` | `PlaylistPreviewResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |
| `POST /api/v1/music-intelligence/playlists/plan` | `playlist_plan()` | USER | ja | body `body: PlaylistPlanRequest` (vergleicht, schreibt nichts) | `PlaylistPlanResponse` | dynamisch<br>422 INVALID_PLAYLIST<br>502 NAVIDROME_REQUEST_FAILED |
| `POST /api/v1/music-intelligence/playlists/save` | `playlist_save()` | USER | ja | body `body: PlaylistSaveRequest` (`mode`: `create`, `append`, `replace`) | `PlaylistSaveResponse` | dynamisch<br>409 PLAYLIST_CHANGED<br>422 INVALID_PLAYLIST<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/discovery` | `discovery()` | USER | — | — | `DiscoveryResponse`; `days` = 7, 30 (Vorgabe) oder 90 | dynamisch<br>422 INVALID_PERIOD<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/discovery/state` | Merkliste und Verlauf des angemeldeten Nutzers — `discovery_marks()` | USER | — | — | `DiscoveryStateResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |
| `PUT /api/v1/music-intelligence/discovery/state` | Status setzen oder mit `null` zurücksetzen — `discovery_mark()` | USER | ja | body `body: RecommendationStateRequest` | `RecommendationStateResponse` | dynamisch<br>404 CONTENT_NOT_FOUND<br>500 DISCOVERY_STATE_FAILED<br>502 NAVIDROME_REQUEST_FAILED |
| `POST /api/v1/music-intelligence/discovery/events` | Anzeigen und Ansehen festhalten, je Inhalt und Tag einmal — `discovery_events()` | USER | ja | body `body: DiscoveryEventsRequest` | `DiscoveryEventsResponse` | dynamisch<br>500 DISCOVERY_STATE_FAILED<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/new-releases` | Abgelegte Veröffentlichungen, ohne Anfrage nach außen — `new_releases()` | USER | — | — | `NewReleasesResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |
| `POST /api/v1/music-intelligence/new-releases/refresh` | Fragt MusicBrainz, höchstens alle zehn Minuten — `refresh_new_releases()` | USER | ja | — | `NewReleasesResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED<br>502 RELEASES_FAILED |
| `GET /api/v1/music-intelligence/similar-tracks` | Titel mit gemeinsamen Genres und ähnlichem Tempo; mit `strategy` auch nach Klang (AudioMuse), bei dessen Ausfall 200 mit lokaler Liste und `fallback_reason` — `similar_tracks()` | USER | — | query `track: str`<br>query `limit: int` = 12, höchstens 30<br>query `strategy: Literal['local', 'similarity', 'flow', 'hybrid']` = `local` | `SimilarTracksResponse` | dynamisch<br>404 TRACK_NOT_FOUND<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/moods` | Stimmungen und Begriffe für die Klangsuche und ob AudioMuse eingerichtet ist — `moods()` | USER | — | — | `MoodsResponse` | — |
| `GET /api/v1/music-intelligence/sound-search` | Titel nach Stimmung, Begriffen oder Klangbeschreibung (AudioMuse; bekannte deutsche Wörter werden übersetzt), Tempo aus den Tags; bei Ausfall 200 mit leerer Liste und Grund in `status` — `sound_tracks()` | USER | — | genau eines von query `mood: str`, `q: str` (2–200 Zeichen) und `term: str` (ein- bis viermal, je Gruppe einer)<br>query `bpm_min`, `bpm_max: int`?, 0–400<br>query `limit: int` = 30, höchstens 100 | `SoundSearchResponse` | dynamisch<br>422 INVALID_SOUND_SEARCH<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/similar-artists` | `similar_artists()` | USER | — | query `artist: str`, ein- bis fünfmal<br>query `limit: int` | `SimilarArtistsResponse` | dynamisch<br>404 ARTIST_NOT_FOUND<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/artist-profile` | `artist_profile()` | USER | — | query `artist: str` | `ArtistProfileResponse` | dynamisch<br>404 ARTIST_NOT_FOUND<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/library-summary` | `library_summary()` | USER | — | — | `LibrarySummaryResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |
| `GET /api/v1/music-intelligence/artist-covers` | Bild-Zuordnung in einem Abruf, statt je Artist eine Navidrome-Suche. — `artist_covers()` | USER | — | — | `ArtistCoversResponse` | dynamisch<br>502 NAVIDROME_REQUEST_FAILED |

## `control_center/routers/navidrome.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/navidrome/status` | `get_navidrome_status()` | USER | — | — | `NavidromeStatusResponse` | — |
| `POST /api/v1/navidrome/scan` | `post_navidrome_scan()` | ADMIN | ja | — | `ScanTriggerResponse` | 422 NAVIDROME_SCAN_CONFIG_ERROR<br>504 NAVIDROME_SCAN_TIMEOUT |
| `GET /api/v1/navidrome/cover/{cover_id}` | `get_cover()` | USER | — | path `cover_id: str`<br>query `size: int`<br>query `placeholder: bool` (Vorgabe `true`; `false`: 204 statt Navidromes Standardbild für Künstler) | `—` | 404 |
| `GET /api/v1/navidrome/stream/{song_id}` | `get_stream()` | USER | — | path `song_id: str` | `—` | dynamisch |
| `GET /api/v1/navidrome/artists` | `list_artists()` | USER | — | query `page: int`<br>query `page_size: int` | `ArtistListResponse` | — |
| `GET /api/v1/navidrome/artists/{artist_id}` | `get_artist()` | USER | — | path `artist_id: str` | `ArtistDetailResponse` | 404 |
| `GET /api/v1/navidrome/artists/{artist_id}/top` | `get_top_songs()` | USER | — | path `artist_id: str`<br>query `count: int` | `TopSongsResponse` | 404 |
| `GET /api/v1/navidrome/albums` | `list_albums()` | USER | — | query `page: int`<br>query `page_size: int`<br>query `artist_id: Optional[str]` | `AlbumListResponse` | — |
| `GET /api/v1/navidrome/albums/{album_id}` | `get_album()` | USER | — | path `album_id: str` | `AlbumDetailResponse` | 404 |
| `GET /api/v1/navidrome/genres` | `list_genres()` | USER | — | — | `GenreListResponse` | — |
| `GET /api/v1/navidrome/genres/{genre_name}` | `get_genre_songs()` | USER | — | path `genre_name: str`<br>query `size: int` | `GenreDetailResponse` | — |
| `GET /api/v1/navidrome/songs/{song_id}` | `get_song()` | USER | — | path `song_id: str` | `SongDetailResponse` | 404 |
| `GET /api/v1/navidrome/search` | `search()` | USER | — | query `q: str`<br>query `type: str`<br>query `limit: int` (1–200, nur Songs; ohne Angabe 20) | `SearchResponse` | — |
| `GET /api/v1/navidrome/random` | `random_songs()` | USER | — | query `size: int` | `RandomSongsResponse` | — |
| `GET /api/v1/navidrome/newest` | `newest_albums()` | USER | — | query `page: int`<br>query `page_size: int` | `NewestAlbumsResponse` | — |
| `GET /api/v1/navidrome/favorites` | `favorites()` | USER | — | — | `FavoritesResponse` | — |
| `PUT /api/v1/navidrome/favorites/{kind}/{item_id}` | `add_favorite()` | USER | ja | path `kind: str`<br>path `item_id: str` | `FavoriteMutationResponse` | dynamisch |
| `DELETE /api/v1/navidrome/favorites/{kind}/{item_id}` | `remove_favorite()` | USER | ja | path `kind: str`<br>path `item_id: str` | `FavoriteMutationResponse` | dynamisch |
| `POST /api/v1/navidrome/scrobble/{song_id}` | submission=false: "läuft gerade" (Navidrome-Anzeige, von der Statistik per getNowPlaying erfasst); submission=true: gezählte Wiedergabe (Play-Count). — `scrobble()` | USER | ja | path `song_id: str`<br>body `body: ScrobbleRequest` | `ScrobbleResponse` | dynamisch |
| `GET /api/v1/navidrome/playlists` | `list_playlists()` | USER | — | query `page: int`<br>query `page_size: int` | `PlaylistListResponse` | — |
| `GET /api/v1/navidrome/playlists/{playlist_id}` | `get_playlist()` | USER | — | path `playlist_id: str` | `PlaylistDetailResponse` | 404 |
| `POST /api/v1/navidrome/playlists` | `create_playlist()` | USER | ja | body `body: PlaylistCreateRequest` | `PlaylistMutationResponse` | 422 |
| `PUT /api/v1/navidrome/playlists/{playlist_id}` | `rename_playlist()` | USER | ja | path `playlist_id: str`<br>body `body: PlaylistRenameRequest` | `PlaylistMutationResponse` | 422 |
| `DELETE /api/v1/navidrome/playlists/{playlist_id}` | `delete_playlist()` | USER | ja | path `playlist_id: str` | `PlaylistMutationResponse` | — |
| `POST /api/v1/navidrome/playlists/{playlist_id}/songs` | `add_songs_to_playlist()` | USER | ja | path `playlist_id: str`<br>body `body: PlaylistAddSongsRequest` | `PlaylistAddSongsResponse` | dynamisch |

## `control_center/routers/repair.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/library/repair-plan` | `get_repair_plan()` | ADMIN | — | — | `RepairPlanResponse` | — |
| `GET /api/v1/library/repair-plan/by-artist` | Pendant zur Telegram-Pro-Artist-Auswahl (ARCH-033 §12) — L2/L3 sind bewusst NICHT als globaler Batch wie SAFE_AUTOMATIC ausführbar, sondern nur pro Artist … — `get_repair_plan_by_artist()` | ADMIN | — | — | `ArtistRepairPlanResponse` | — |
| `GET /api/v1/library/repair-plan/cover` | Cover-Vorschau aus dem GESPEICHERTEN Health-Report — bewusst load_cached_report() statt run_library_scan(): kein Scan beim Öffnen, Laden oder Aktualisieren. … — `get_cover_repair_plan()` | ADMIN | — | — | `CoverRepairPreviewResponse` | 404 LIBRARY_REPORT_MISSING<br>500 COVER_PLAN_FAILED |
| `GET /api/v1/library/repair-plan/metadata` | MusicBrainz-Metadaten-Vorschau aus dem GESPEICHERTEN Health-Report — wie /repair-plan/cover bewusst load_cached_report() statt eines Scans. Nur offene … — `get_metadata_repair_plan()` | ADMIN | — | — | `MetadataRepairPreviewResponse` | 404 LIBRARY_REPORT_MISSING<br>500 METADATA_PLAN_FAILED |
| `GET /api/v1/library/repair-plan/album-cover` | Vorschau „Album-Cover vereinheitlichen“ (nur ALBUM_COVER_INCONSISTENT) aus dem GESPEICHERTEN Health-Report — load_cached_report(), kein Scan. Die Cover-Maße … — `get_album_cover_plan()` | ADMIN | — | — | `AlbumCoverPreviewResponse` | 404 LIBRARY_REPORT_MISSING<br>500 ALBUM_PLAN_FAILED |
| `GET /api/v1/library/repair-plan/album-release-id` | Vorschau „Release-ID vereinheitlichen“ (nur ALBUM_RELEASE_ID_INCONSISTENT) aus dem GESPEICHERTEN Health-Report — ohne Scan, ohne Vorauswahl einer ID. — `get_album_release_id_plan()` | ADMIN | — | — | `AlbumReleasePreviewResponse` | 404 LIBRARY_REPORT_MISSING<br>500 ALBUM_PLAN_FAILED |
| `GET /api/v1/library/repairs/history` | Repair-/Maintenance-History (services/library_repair/run_tracking.py:: load_repair_history()) — gemeinsamer Run-Index ueber beide Flows, neueste zuerst … — `get_repair_history()` | ADMIN | — | query `limit: int` | `RepairHistoryResponse` | — |
| `GET /api/v1/library/repairs/statistics` | services/library_repair/run_tracking.py::compute_repair_statistics() unveraendert uebernommen — reines Mapping, keine eigene Aggregation hier (CLAUDE.md … — `get_repair_statistics()` | ADMIN | — | — | `RepairStatisticsResponse` | — |

## `control_center/routers/statistics.py`

| Methode & Route | Zweck / Funktion | Auth | Origin | Parameter | Response | Fehler |
|---|---|---|---|---|---|---|
| `GET /api/v1/statistics/me` | `get_my_statistics()` | USER | — | body `period: Literal['week', 'month', 'year']` | `StatisticsResponse` | 404 NAVIDROME_USER_NOT_CONFIGURED |
| `GET /api/v1/statistics/me/genres` | `get_my_genre_stats()` | USER | — | query `top_n: int` | `GenreStatsResponse` | 404 NAVIDROME_USER_NOT_CONFIGURED |
| `GET /api/v1/statistics/me/music-dna` | `get_my_music_dna()` | USER | — | query `top_n: int` | `MusicDnaResponse` | 404 NAVIDROME_USER_NOT_CONFIGURED |
| `GET /api/v1/statistics/me/timeline` | `get_my_timeline()` | USER | — | — | `TimelineResponse` | 404 NAVIDROME_USER_NOT_CONFIGURED |
| `GET /api/v1/statistics/me/recap` | `get_my_recap()` | USER | — | query `year: Optional[int]`<br>query `month: Optional[int]` | `RecapResponse` | 404 NAVIDROME_USER_NOT_CONFIGURED |
| `GET /api/v1/statistics/{navidrome_username}` | `get_user_statistics()` | ADMIN | — | path `navidrome_username: str`<br>body `period: Literal['week', 'month', 'year']` | `StatisticsResponse` | — |

## Mapping-Bodies

Für `POST /api/v1/admin/mappings/{mapping_id}/preview` und
`PUT /api/v1/admin/mappings/{mapping_id}`. `PUT` verlangt zusätzlich `etag` im Body
(sonst `422 MAPPING_INVALID_INPUT`) und nimmt optional `reason` (Text, höchstens 1000 Zeichen) für das
Genre-Protokoll an; `reason` wird nie in die Mapping-Datei geschrieben.
Bei `genre-aliases` und `genre-hierarchy` enthält die Antwort von `PUT` zusätzlich `backup_version_id`: die Version
der Vorgängerdatei für `…/backups/{version_id}/restore`, `null` ohne Schreibvorgang.

| `mapping_id` | Query `key` | Body-Felder |
|---|---|---|
| `channel-genres` | Pflicht | `primary`, `secondary` (Liste), `description` |
| `genre-aliases` | Pflicht | `canonical` |
| `genre-filters` | – | `values` (Liste), optional `value_categories` (Objekt Wert → Kategoriename oder `null`; nicht genannte Werte behalten ihre Kategorie, neue haben keine) |
| `genre-hierarchy` | – | `entries` (Liste aus `genre`, `parent`) |
| `special-channels` | – | `categories` (Liste aus `name`, `channels`) |
