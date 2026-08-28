"""klines_store auto 选最后一根更新的源。"""
from pathlib import Path

import pandas as pd

from harness.lib.klines_store import _last_open_time


def test_last_open_time_picks_max(tmp_path: Path):
    a = tmp_path / "old.parquet"
    b = tmp_path / "new.parquet"
    pd.DataFrame({"open_time": [1000, 2000]}).to_parquet(a)
    pd.DataFrame({"open_time": [1000, 9000]}).to_parquet(b)
    assert _last_open_time(a) == 2000
    assert _last_open_time(b) == 9000
    assert _last_open_time(tmp_path / "missing.parquet") == -1.0


def test_last_open_time_alt_col(tmp_path: Path):
    p = tmp_path / "t.parquet"
    pd.DataFrame({"t": [5, 8]}).to_parquet(p)
    assert _last_open_time(p) == 8
