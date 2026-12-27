import os, tempfile
from db import DB

def test_cooldown_preserves_stop_ts():
    path = tempfile.mktemp(suffix=".db")
    try:
        db = DB(path)
        db.set_cooldown("BTCUSDT", "long", "A", 95000.0)
        db.mark_stop("BTCUSDT", "long", "A")
        db.set_cooldown("BTCUSDT", "long", "A", 96000.0)
        row = db.get_cooldown("BTCUSDT", "long", "A")
        assert row is not None
        assert row["last_stop_ts"] > 0
        assert row["last_price"] == 96000.0
    finally:
        if os.path.exists(path):
            os.remove(path)

if __name__ == "__main__":
    test_cooldown_preserves_stop_ts()
    print("test_db: PASS")
