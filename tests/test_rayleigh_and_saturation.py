"""Tests for adaptive first-order Rayleigh widening and flat-top saturation detection."""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eem_tool import (
    DEFAULT_FIRST_WIDTH,
    detect_flat_top_saturation,
    estimate_first_width,
    interpolate,
    main,
)


def test():
    ex = list(range(200, 451, 5))
    em = list(range(200, 601, 5))

    # 1. Broadened first-order Rayleigh shoulder (out to +/- 20 nm) + flat-top Peak C saturation.
    ceiling = 2_621_000.0
    x = []
    for m in em:
        row = []
        for e in ex:
            rayleigh = ceiling * math.exp(-((m - e) / 14.0) ** 2)
            peak_c = ceiling * 1.05 * math.exp(-((e - 355.0) / 30.0) ** 2 - ((m - 445.0) / 35.0) ** 2)
            row.append(min(ceiling, rayleigh + peak_c))
        x.append(row)

    widened = estimate_first_width(x, ex, em)
    assert widened > DEFAULT_FIRST_WIDTH, f"expected widened > 12, got {widened}"

    diag = {}
    corrected, counts = interpolate(x, ex, em, diagnostics=diag)
    assert diag["first_width"] == widened
    assert diag["plateau_outside"] > 0
    assert counts[3] >= diag["plateau_outside"]

    # Explicit width override should be respected.
    diag_fixed = {}
    interpolate(x, ex, em, first_width=15.0, diagnostics=diag_fixed)
    assert diag_fixed["first_width"] == 15.0

    # 2. Normal smooth EEM without broadened scatter or flat-top saturation.
    smooth = [
        [200.0 * math.exp(-((e - 350.0) / 35.0) ** 2 - ((m - 440.0) / 45.0) ** 2) for e in ex]
        for m in em
    ]
    assert estimate_first_width(smooth, ex, em) == DEFAULT_FIRST_WIDTH
    plateau, _ = detect_flat_top_saturation(smooth)
    assert plateau == set()

    # 3. End-to-end batch run records the auto-widening and saturation warning in 运行记录.
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        csv_path = folder / "broad_saturated.csv"
        lines = ["," + ",".join(str(e) for e in ex)]
        for m, row in zip(em, x):
            lines.append(f"{m}," + ",".join(f"{v:.2f}" for v in row))
        csv_path.write_text("\n".join(lines), encoding="utf-8")

        assert main(folder) == 0
        summary = load_workbook(folder / "EEM_处理结果" / "02_五区积分汇总.xlsx",
                                read_only=True, data_only=True)
        try:
            log_row = list(summary["运行记录"].iter_rows(min_row=2, values_only=True))[0]
            assert log_row[1] == "成功"
            assert "自动展宽" in log_row[2]
            assert "平顶过曝点" in log_row[2]
            assert log_row[6] > 0
        finally:
            summary.close()

    print("adaptive Rayleigh width and flat-top saturation tests passed")


if __name__ == "__main__":
    test()
