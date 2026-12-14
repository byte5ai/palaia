"""Synthetic memory maps exercising metadata and expiry without filesystem times."""

import json
from datetime import UTC, datetime

import pytest

from palaia_hub.importers import ImportOptions, MappedNote, SourceItem
from palaia_hub.importers.holographic_source import NOT_AN_EXPORT_REASON, SOURCE
from palaia_hub.importers.models import SkippedItem


def _snapshot(**overrides):
    return {
        "schema_version": 1,
        "SNAP": {"made": "2026-12-01T00:00:00Z", "store": "memory_store.db"},
        "FACTS": [
            {"id": 1, "text": "A current fact.", "status": "current"},
            {"id": 2, "text": "An ended fact.", "status": "ended", "to": "2026-04-01"},
        ],
        "TOMBS": [],
        "HIDDEN": [],
        **overrides,
    }


def _item(document, *, path="sample.json", mtime=None):
    return SourceItem(path=path, content=json.dumps(document).encode(), mtime=mtime)


def _keys(results):
    return {
        entry.frontmatter["import"]["source_key"]
        for entry in results
        if isinstance(entry, MappedNote)
    }


def test_uses_snapshot_date_when_no_file_or_export_time_was_given():
    item = _item(_snapshot())
    results = list(SOURCE.map([item], ImportOptions()))
    assert _keys(results) == {"sample/1"}
    assert any(
        isinstance(entry, SkippedItem) and entry.source_path == "sample.json#sample/2"
        for entry in results
    )
    assert _keys(SOURCE.map([item], ImportOptions(extra={"expired": "include"}))) == {
        "sample/1",
        "sample/2",
    }


def test_explicit_dates_still_take_precedence_over_snapshot_date():
    snapshot = _snapshot()
    file_date = datetime(2026, 1, 1, tzinfo=UTC)
    assert _keys(SOURCE.map([_item(snapshot, mtime=file_date)], ImportOptions())) == {
        "sample/1",
        "sample/2",
    }
    assert _keys(SOURCE.map([_item(snapshot)], ImportOptions(exported_at="2026-01-01"))) == {
        "sample/1",
        "sample/2",
    }


@pytest.mark.parametrize("field", ["SNAP", "FACTS", "TOMBS", "HIDDEN", "ENT", "CONFLICTS"])
def test_malformed_metadata_is_skipped_without_stopping_other_files(field):
    bad = _item(_snapshot(**{field: 1}), path="malformed.json")
    good = _item(_snapshot(), path="valid.json")
    assert SOURCE.detect([bad]) == 0
    results = list(SOURCE.map([bad, good], ImportOptions()))
    assert _keys(results) == {"valid/1"}
    assert results[0] == SkippedItem("malformed.json", NOT_AN_EXPORT_REASON)


@pytest.mark.parametrize("field", ["ents", "mergedFrom", "versions"])
def test_malformed_fact_metadata_does_not_mask_other_facts(field):
    snapshot = _snapshot()
    snapshot["FACTS"].insert(0, {"id": 3, "text": "Malformed fact.", field: 1})
    results = list(SOURCE.map([_item(snapshot)], ImportOptions()))
    assert _keys(results) == {"sample/1"}
    assert isinstance(results[0], SkippedItem)
    assert results[0].source_path == "sample.json#0"
    assert field in results[0].reason
