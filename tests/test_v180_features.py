"""Tests for second-order auto-fit, multi-sample TXT, long-table CSV, batch-sync, and file lock."""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eem_tool import (
    DEFAULT_SECOND_WIDTH,
    estimate_second_window,
    interpolate,
    main,
    read_eem,
    save_summary,
)


def test():
    # 1. Second-order Rayleigh center offset (+8 nm instead of +4 nm) and broadened shoulder (>20 nm)
    ex = list(range(200, 321, 5))
    em = list(range(250, 651, 5))
    x = []
    for m in em:
        row = []
        for e in ex:
            second = 5000.0 * math.exp(-((m - (2 * e + 8.0)) / 22.0) ** 2)
            fluo = 50.0 * math.exp(-((e - 260.0) / 30.0) ** 2 - ((m - 440.0) / 40.0) ** 2)
            row.append(second + fluo)
        x.append(row)

    off, width = estimate_second_window(x, ex, em)
    assert abs(off - 8.0) <= 2.5, f"expected offset near 8.0, got {off}"
    assert width > DEFAULT_SECOND_WIDTH, f"expected widened second_width > 20, got {width}"
    diag = {}
    corrected, _ = interpolate(x, ex, em, diagnostics=diag)
    assert diag["second_offset"] == off
    assert diag["second_width"] == width
    # Ensure second-order peak at (Ex=250, Em=508) is smoothly suppressed
    assert corrected[em.index(510)][ex.index(250)] < 1000.0

    # Ensure negative values in the 2*Ex band (blank-subtracted noise) do not crash.
    neg_second = [[-5.0 if abs(m - 2 * e) <= 20 else 50.0 for e in ex] for m in em]
    assert estimate_second_window(neg_second, ex, em) == (4.0, DEFAULT_SECOND_WIDTH)

    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)

        # 2. Multi-sample merged Hitachi TXT
        merged = folder / "merged_hitachi.TXT"
        merged.write_text(
            "Sample:\tRiver_A\n"
            "Data Points\n"
            "\t240.0\t280.0\t350.0\n"
            "310.0\t10.0\t20.0\t30.0\n"
            "360.0\t15.0\t25.0\t35.0\n"
            "440.0\t40.0\t50.0\t60.0\n"
            "\n"
            "Sample:\tRiver_B\n"
            "Data Points\n"
            "\t240.0\t280.0\t350.0\n"
            "310.0\t12.0\t22.0\t32.0\n"
            "360.0\t18.0\t28.0\t38.0\n"
            "440.0\t44.0\t54.0\t64.0\n",
            encoding="utf-8",
        )

        # 3. 3-column long-table CSV (Em, Ex, Intensity order)
        long_csv = folder / "long_table.csv"
        long_csv.write_text(
            "Em,Ex,Intensity\n"
            "310,240,10.0\n310,280,20.0\n310,350,30.0\n"
            "360,240,15.0\n360,280,25.0\n360,350,35.0\n"
            "440,240,40.0\n440,280,50.0\n440,350,60.0\n",
            encoding="utf-8",
        )
        lx, lm, _ = read_eem(long_csv)
        assert lx == [240.0, 280.0, 350.0] and lm == [310.0, 360.0, 440.0]

        # 4. Batch-unified scatter window across normal + broadened samples
        ex_b = list(range(220, 421, 5))
        em_b = list(range(250, 561, 5))
        normal_lines = ["," + ",".join(str(e) for e in ex_b)]
        broad_lines = ["," + ",".join(str(e) for e in ex_b)]
        for m in em_b:
            n_row, b_row = [], []
            for e in ex_b:
                n_row.append(f"{50.0:.2f}")
                ray = 2_000_000.0 * math.exp(-((m - e) / 14.0) ** 2)
                b_row.append(f"{ray + 50.0:.2f}")
            normal_lines.append(f"{m}," + ",".join(n_row))
            broad_lines.append(f"{m}," + ",".join(b_row))
        (folder / "normal.csv").write_text("\n".join(normal_lines), encoding="utf-8")
        (folder / "broad.csv").write_text("\n".join(broad_lines), encoding="utf-8")

        assert main(folder) == 0
        summary = load_workbook(folder / "EEM_处理结果" / "02_五区积分汇总.xlsx",
                                read_only=True, data_only=True)
        try:
            logs = {row[0]: row for row in summary["运行记录"].iter_rows(min_row=2, values_only=True)}
            assert "merged_hitachi.TXT::River_A" in logs
            assert "merged_hitachi.TXT::River_B" in logs
            assert "long_table.csv" in logs
            assert "批次统一" in logs["normal.csv"][2]
            assert logs["normal.csv"][3] == logs["broad.csv"][3]
        finally:
            summary.close()

        # 5. Friendly PermissionError message when target summary is locked
        locked_target = folder / "locked.xlsx"
        locked_target.write_bytes(b"placeholder")
        # Simulate PermissionError via monkeypatching os.replace
        import eem_tool
        orig_replace = eem_tool.os.replace
        def fail_replace(src, dst):
            raise PermissionError("WinError 32")
        eem_tool.os.replace = fail_replace
        try:
            try:
                save_summary(locked_target, [], [])
                assert False, "expected PermissionError"
            except PermissionError as exc:
                assert "Excel" in str(exc)
        finally:
            eem_tool.os.replace = orig_replace

        # 6. Batch width estimation isolates per-sample errors instead of aborting the batch
        batch_iso_dir = folder / "batch_iso"
        batch_iso_dir.mkdir()
        (batch_iso_dir / "normal.csv").write_text("\n".join(normal_lines), encoding="utf-8")
        (batch_iso_dir / "broad.csv").write_text("\n".join(broad_lines), encoding="utf-8")
        orig_est_first = eem_tool.estimate_first_width
        calls = {"n": 0}
        def flaky_est_first(mat, ex_a, em_a):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("simulated estimator error")
            return orig_est_first(mat, ex_a, em_a)
        eem_tool.estimate_first_width = flaky_est_first
        try:
            assert main(batch_iso_dir) == 0
        finally:
            eem_tool.estimate_first_width = orig_est_first

    print("v1.8.0 second-order, multi-sample, long-table, batch-sync and lock tests passed")


if __name__ == "__main__":
    test()
