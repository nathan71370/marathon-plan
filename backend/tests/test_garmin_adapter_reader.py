"""Reader methods exercised via the mock adapter."""


def test_list_recent_running_returns_seeded(mock_garmin):
    mock_garmin.list_recent_running.return_value = [
        {"activityId": 111, "startTimeGMT": "2026-04-17 07:00:00", "distance": 10000.0,
         "duration": 3600.0, "activityType": {"typeKey": "running"}},
        {"activityId": 222, "startTimeGMT": "2026-04-16 07:00:00", "distance": 8000.0,
         "duration": 2700.0, "activityType": {"typeKey": "running"}},
    ]
    items = mock_garmin.list_recent_running(limit=20)
    assert [i["activityId"] for i in items] == [111, 222]


def test_get_activity_details_seeded(mock_garmin):
    mock_garmin.get_activity_details.return_value = {
        "activityId": 111,
        "summaryDTO": {"averageHR": 148, "distance": 10000.0, "duration": 3600.0},
        "activityTypeDTO": {"typeKey": "running"},
    }
    d = mock_garmin.get_activity_details("111")
    assert d["summaryDTO"]["averageHR"] == 148


def test_get_activity_splits_seeded(mock_garmin):
    mock_garmin.get_activity_splits.return_value = {
        "lapDTOs": [
            {"distance": 1000.0, "duration": 355.0, "averageHR": 142},
            {"distance": 1000.0, "duration": 350.0, "averageHR": 147},
        ]
    }
    s = mock_garmin.get_activity_splits("111")
    assert len(s["lapDTOs"]) == 2


def test_get_activity_hr_in_timezones_returns_list(mock_garmin):
    mock_garmin.get_activity_hr_in_timezones.return_value = [
        {"zoneNumber": 1, "secsInZone": 30},
        {"zoneNumber": 2, "secsInZone": 3200},
        {"zoneNumber": 3, "secsInZone": 550},
    ]
    z = mock_garmin.get_activity_hr_in_timezones("111")
    assert sum(e["secsInZone"] for e in z) == 3780


def test_download_activity_fit_returns_bytes(mock_garmin):
    mock_garmin.download_activity_fit.return_value = b"FIT_BYTES_AFTER_UNZIP"
    blob = mock_garmin.download_activity_fit("111")
    assert blob == b"FIT_BYTES_AFTER_UNZIP"


def test_defaults_safe_when_not_seeded(mock_garmin):
    """Unseeded methods return safe empty defaults, not MagicMock objects."""
    assert mock_garmin.list_recent_running() == []
    assert mock_garmin.get_activity_details("999") == {}
    assert mock_garmin.get_activity_splits("999") == {}
    assert mock_garmin.get_activity_hr_in_timezones("999") == []
    assert mock_garmin.download_activity_fit("999") == b""


import io
import zipfile
from unittest.mock import MagicMock

from app.garmin.adapter import _RealAdapter


def _build_zip_with_fit(fit_bytes: bytes, name: str = "activity.fit") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, fit_bytes)
    return buf.getvalue()


def _build_fake_fit_payload(extra: bytes = b"") -> bytes:
    """Minimum bytes to satisfy the raw-FIT fast-path check (bytes 8..12 == '.FIT')."""
    # header: 8 bytes of junk + 4 bytes '.FIT' marker + any trailing data
    return b"\x0e\x10\x00\x00\x00\x00\x00\x00" + b".FIT" + extra


def _real_adapter_with(download_bytes: bytes) -> _RealAdapter:
    c = MagicMock()
    c.download_activity.return_value = download_bytes
    return _RealAdapter(c)


def test_real_adapter_get_activity_details_calls_get_activity_not_details():
    """Regression guard: our adapter method is named `get_activity_details` but
    it MUST call python-garminconnect's `get_activity()` (summary endpoint),
    NOT the lib's `get_activity_details()` (which returns metric time-series
    without a summaryDTO). Calling the wrong one parses to all-zero fields.
    """
    c = MagicMock()
    c.get_activity.return_value = {"summaryDTO": {"distance": 10000.0}}
    c.get_activity_details.return_value = {"metricDescriptors": []}
    adapter = _RealAdapter(c)
    result = adapter.get_activity_details("123")
    assert result == {"summaryDTO": {"distance": 10000.0}}
    c.get_activity.assert_called_once_with("123")
    c.get_activity_details.assert_not_called()


def test_real_download_activity_fit_zip_unwraps_fit():
    fit_body = _build_fake_fit_payload(b"FITBODY")
    zip_bytes = _build_zip_with_fit(fit_body)
    adapter = _real_adapter_with(zip_bytes)
    assert adapter.download_activity_fit("123") == fit_body


def test_real_download_activity_fit_passes_through_raw_fit():
    fit_body = _build_fake_fit_payload(b"RAW")
    adapter = _real_adapter_with(fit_body)
    assert adapter.download_activity_fit("123") == fit_body


def test_real_download_activity_fit_returns_empty_for_malformed_zip():
    adapter = _real_adapter_with(b"not a zip nor a fit")
    assert adapter.download_activity_fit("123") == b""


def test_real_download_activity_fit_returns_empty_when_zip_has_no_fit():
    # ZIP with only a .txt entry
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("notes.txt", b"hello")
    adapter = _real_adapter_with(buf.getvalue())
    assert adapter.download_activity_fit("123") == b""


def test_real_download_activity_fit_returns_empty_on_empty_payload():
    adapter = _real_adapter_with(b"")
    assert adapter.download_activity_fit("123") == b""
