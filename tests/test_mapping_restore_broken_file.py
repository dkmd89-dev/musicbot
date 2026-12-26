"""Eine Version muss sich auch dann wiederherstellen lassen, wenn die aktuelle Datei kaputt ist."""

import pytest

from services import mapping_admin as ma
from services import mapping_restore as mr

_GOOD = {
    "genre-aliases": "GENRE_ALIASES:\n  hiphop: Hip-Hop\n",
    "genre-hierarchy": "GENRE_HIERARCHY:\n  Rock: null\n",
}


@pytest.fixture(params=sorted(_GOOD))
def broken(request, tmp_path):
    mapping_id = request.param
    descriptor = ma.get_descriptor(mapping_id)
    mapping_dir, backup_dir = tmp_path / "mapping", tmp_path / "backups"
    mapping_dir.mkdir()
    path = mapping_dir / descriptor.filename
    path.write_text(_GOOD[mapping_id], encoding="utf-8")
    ma.snapshot_before_write(descriptor, mapping_dir, backup_dir)
    version = mr.list_backup_versions(mapping_id, backup_dir)[0].version_id
    path.write_text(_GOOD[mapping_id] + "  kaputt: [\n", encoding="utf-8")
    return mapping_id, version, mapping_dir, backup_dir, path


def test_broken_file_can_be_restored_and_is_backed_up_first(broken):
    mapping_id, version, mapping_dir, backup_dir, path = broken
    damaged = path.read_text(encoding="utf-8")

    plan = mr.plan_restore(mapping_id, version, mapping_dir, backup_dir)
    assert plan.current_unreadable and plan.change == "update"
    assert plan.added == plan.removed == plan.changed == []

    _, result = mr.apply_restore(mapping_id, version, mapping_dir, backup_dir, expected_etag=plan.etag)
    assert result.written
    assert path.read_text(encoding="utf-8") == _GOOD[mapping_id]
    assert result.new_etag == ma.get_current_etag(mapping_id, mapping_dir)
    saved = [mr.mb.read_version(backup_dir, mapping_id, v.version_id)
             for v in mr.list_backup_versions(mapping_id, backup_dir)]
    assert damaged in saved


def test_change_after_the_preview_is_a_conflict(broken):
    mapping_id, version, mapping_dir, backup_dir, path = broken
    plan = mr.plan_restore(mapping_id, version, mapping_dir, backup_dir)
    newer = path.read_text(encoding="utf-8") + "# inzwischen bearbeitet\n"
    path.write_text(newer, encoding="utf-8")

    with pytest.raises(ma.MappingConflictError):
        mr.apply_restore(mapping_id, version, mapping_dir, backup_dir, expected_etag=plan.etag)
    assert path.read_text(encoding="utf-8") == newer


def test_non_utf8_file_is_refused_without_writing(broken):
    mapping_id, version, mapping_dir, backup_dir, path = broken
    path.write_bytes(b"\xff\xfe\x00")

    with pytest.raises(ma.MappingUnavailableError, match="UTF-8"):
        mr.plan_restore(mapping_id, version, mapping_dir, backup_dir)
    with pytest.raises(ma.MappingUnavailableError, match="UTF-8"):
        mr.apply_restore(mapping_id, version, mapping_dir, backup_dir, expected_etag="x")
    assert path.read_bytes() == b"\xff\xfe\x00"


def test_readable_file_is_not_flagged(broken):
    mapping_id, version, mapping_dir, backup_dir, path = broken
    path.write_text(_GOOD[mapping_id], encoding="utf-8")
    plan = mr.plan_restore(mapping_id, version, mapping_dir, backup_dir)
    assert not plan.current_unreadable and plan.change == "unchanged"
