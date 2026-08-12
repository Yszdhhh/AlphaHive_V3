r"""232 — 纸面交易资格看板：汇总实验室结果 vs 虚拟交易门槛。

门槛（本系统）：
  1) 预注册/有报告  2) 无已知前视  3) n≥80  4) CI_lo>0 且 med≥0
  5) cost 后 mean_net27>0  6) 至少两时段同向  7) 非关闭族
  8) 未宣称 live；进 143 仍需 Owner

输出：reports/paper_gate_board_232.md
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "paper_gate_board_232.md"

# 人工维护的候选卡（由各报告填写 verdict 字段解析）
CANDIDATES = [
    {
        "id": "CONF4_BASE",
        "name": "wash + 4h confirm（主规格，binance 复测）",
        "report": "lab_multi_s0_225.md",
        "lookahead_ok": True,
        "closed_family": False,
        "notes": "E18；前向影子已在跑",
    },
    {
        "id": "CROWD_ISOLATED",
        "name": "conf4 × 孤立（非级联）",
        "report": "lab_geometry_crowd_227.md",
        "lookahead_ok": True,
        "closed_family": False,
        "notes": "E32 门控增强；108 已 annotate",
    },
    {
        "id": "PATH_EFF_LOW",
        "name": "conf4 × path_eff 低（曲折吸筹）",
        "report": "path_eff_s1_holdout_230.md",
        "lookahead_ok": True,
        "closed_family": False,
        "notes": "E33；看 S1 报告",
    },
    {
        "id": "MFE4H_T3",
        "name": "conf4 × mfe4h 顶三分位（可执行）",
        "report": "mfe4h_executable_s0_231.md",
        "lookahead_ok": True,
        "closed_family": False,
        "notes": "修正 12h 前视",
    },
    {
        "id": "S014_SPARSE",
        "name": "s014 稀疏 funding",
        "report": "s014_sparse_s0.md",
        "lookahead_ok": True,
        "closed_family": False,
        "notes": "预期不通过成本",
    },
]


def read_text(name: str) -> str:
    p = ROOT / "reports" / name
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8", errors="replace")


def main() -> int:
    lines = [
        f"# 纸面交易资格看板 232\n",
        f"- date: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}",
        f"- 规则：全部门控通过才标 **PAPER_READY_NOTIFY**；否则继续实验室\n",
        "| ID | 名称 | 报告存在 | 关键摘录 | 纸面？ |\n|---|---|---|---|---|",
    ]
    notify = []
    for c in CANDIDATES:
        txt = read_text(c["report"])
        exists = bool(txt)
        # extract PAPER_CANDIDATE / S1_PASS / WEAK
        paper_flag = False
        excerpt = "n/a"
        if "PAPER_CANDIDATE" in txt:
            m = re.search(r"PAPER_CANDIDATE[^\n]*\*\*(True|False|true|false)\*\*", txt)
            if m:
                paper_flag = m.group(1).lower() == "true"
                excerpt = f"PAPER_CANDIDATE={paper_flag}"
            else:
                excerpt = "see report PAPER field"
        if "S1_PASS" in txt and not paper_flag:
            m = re.search(r"S1_PASS[^\n]*\*\*(True|False)\*\*", txt)
            if m:
                excerpt = f"S1_PASS={m.group(1)} · {excerpt}"
        if "WEAK" in txt and c["id"] == "S014_SPARSE":
            excerpt = "S0 WEAK (fund < cost)"
            paper_flag = False
        if "S0_INTERESTING" in txt and c["id"] in ("CONF4_BASE", "CROWD_ISOLATED"):
            # parse a mean line if possible
            excerpt = "S0_INTERESTING in lab (combo gate not full paper stack)"
            # base conf4 is already paper-ish via existing 143 account C - not new
            if c["id"] == "CONF4_BASE":
                paper_flag = False  # already in paper; not a NEW notify
                excerpt = "已在 143 账户 C 影子 — 非新接线"
            if c["id"] == "CROWD_ISOLATED":
                paper_flag = False
                excerpt = "annotate-only 增强，不单独开账户"
        status = "PAPER_READY_NOTIFY" if paper_flag else ("lab" if exists else "missing")
        if paper_flag:
            notify.append(c)
        lines.append(
            f"| {c['id']} | {c['name']} | {exists} | {excerpt} | **{status}** |"
        )

    lines.append("\n## 通知区\n")
    if notify:
        lines.append("### ⚠ 达到纸面候选门槛（需 Owner 签批进 143）\n")
        for c in notify:
            lines.append(f"- **{c['id']}**: {c['name']} — {c['notes']}")
    else:
        lines.append("**当前无新的 PAPER_READY 组合**（无需打断 Owner）。\n")
        lines.append("已在跑的影子（s001/s009）继续积累；实验室增强为 annotate/门控。\n")

    lines.append("\n## 推荐组合（研究栈，非自动 paper）\n")
    lines.append(
        "1. **触发**：wash_cvd + 4h 确认（既有）\n"
        "2. **降权/跳过**：crowd_crowded、vix_high\n"
        "3. **偏好**：crowd_isolated + 低 path_eff（待 S1）+ 低流动性层\n"
        "4. **禁止**：s014/s018 funding 方向或高频截面\n"
    )
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    # machine-readable notify flag
    (ROOT / "reports" / "paper_gate_notify.flag").write_text(
        "NOTIFY\n" + "\n".join(c["id"] for c in notify) if notify else "NONE\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
