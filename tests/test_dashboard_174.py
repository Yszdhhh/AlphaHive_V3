"""174 看板：HTML 不含 D 回填当主 KPI 头图数字逻辑。"""
import importlib.util
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "dash174", PROJECT_ROOT / "scripts" / "174_dashboard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_write_html_mentions_wash_not_d_as_title(tmp_path, monkeypatch):
    m = _load()
    monkeypatch.setattr(m, "OUT_DIR", tmp_path)
    monkeypatch.setattr(m, "REPORTS", tmp_path)
    out = m.write_html({}, {"n": 11, "wash": 1, "bear": 10, "ret24_wash": "-3.18%"})
    text = out.read_text(encoding="utf-8")
    assert "wash_cvd" in text
    assert "dashboard.png" in text
    assert "C_path72" in text
    assert "D 前向" in text
    assert out.name == "index.html"
