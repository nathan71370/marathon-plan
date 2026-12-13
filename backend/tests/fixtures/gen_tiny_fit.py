"""One-off script to regenerate tests/fixtures/tiny.fit.

Produces a FIT file with 10 record messages, HR values [120, 125, 130, 135, 140,
145, 150, 155, 160, 165] and 1-second spacing. Run manually when updating the
fixture; otherwise the checked-in tiny.fit is authoritative.
"""
from pathlib import Path
from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.profile_type import FileType, Manufacturer
from datetime import datetime, timezone

EPOCH = int(datetime(2026, 4, 18, 6, 0, 0, tzinfo=timezone.utc).timestamp())
HR_SEQ = [120, 125, 130, 135, 140, 145, 150, 155, 160, 165]

def main() -> None:
    b = FitFileBuilder()
    fid = FileIdMessage()
    fid.type = FileType.ACTIVITY
    fid.manufacturer = Manufacturer.DEVELOPMENT.value
    fid.product = 0
    fid.time_created = EPOCH * 1000
    b.add(fid)
    for i, hr in enumerate(HR_SEQ):
        r = RecordMessage()
        r.timestamp = (EPOCH + i) * 1000
        r.heart_rate = hr
        b.add(r)
    out = Path(__file__).parent / "tiny.fit"
    out.write_bytes(b.build().to_bytes())
    print(f"wrote {out}")

if __name__ == "__main__":
    main()
