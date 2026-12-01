"""Tests for Aqualog, FluoroMax-4, Cary Eclipse, Hitachi F-7000, and missing values."""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eem_tool import main, read_eem


def test():
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)

        # 1. HORIBA Aqualog (.dat with unit/normalization lines and descending Ex)
        aqualog = folder / "aqualog.dat"
        aqualog.write_text(
            "Sample - Blank\t400\t350\t300\t240\n"
            "nm\t\t\t\t\n"
            "Normalized by 75.0\t\t\t\t\n"
            "260.5\t1.0\t2.0\t3.0\t4.0\n"
            "350.2\t5.0\t6.0\t7.0\t8.0\n"
            "420.8\t9.0\t10.0\t11.0\t12.0\n",
            encoding="utf-8",
        )
        ex, em, x = read_eem(aqualog)
        assert ex == [240.0, 300.0, 350.0, 400.0]
        assert em == [260.5, 350.2, 420.8]
        assert x[0] == [4.0, 3.0, 2.0, 1.0]

        # 2. HORIBA FluoroMax-4 (.dat with sample label in A1)
        fmax = folder / "fluoromax4.dat"
        fmax.write_text(
            "F1\t240\t275\t350\n"
            "310\t10.0\t20.0\t30.0\n"
            "350\t15.0\t25.0\t35.0\n"
            "440\t40.0\t50.0\t60.0\n",
            encoding="utf-8",
        )
        ex, em, _ = read_eem(fmax)
        assert ex == [240.0, 275.0, 350.0] and em == [310.0, 350.0, 440.0]

        # 3. Agilent Cary Eclipse paired-column CSV
        cary_paired = folder / "cary_paired.csv"
        cary_paired.write_text(
            "s1_EX_240.00,,s1_EX_300.00,,s1_EX_360.00,\n"
            "Wavelength (nm),Intensity (a.u.),Wavelength (nm),Intensity (a.u.),Wavelength (nm),Intensity (a.u.)\n"
            "310,10.0,310,12.0,310,14.0\n"
            "360,20.0,360,22.0,360,24.0\n"
            "440,30.0,440,32.0,440,34.0\n"
            "\n"
            "Method Name : test.FBSW\n",
            encoding="utf-8",
        )
        ex, em, x = read_eem(cary_paired)
        assert ex == [240.0, 300.0, 360.0] and em == [310.0, 360.0, 440.0]
        assert x[1] == [20.0, 22.0, 24.0]

        # 4. Agilent Cary Eclipse Z-axis CSV
        cary_z = folder / "cary_z.csv"
        cary_z.write_text(
            "Wavelength (nm),Intensity (a.u.),Z Axis,\n"
            ",01_SYN_240.00,01_SYN_300.00,01_SYN_360.00\n"
            ",1,2,3\n"
            "310,5.0,6.0,7.0\n"
            "360,8.0,9.0,10.0\n"
            "440,11.0,12.0,13.0\n",
            encoding="utf-8",
        )
        ex, em, x = read_eem(cary_z)
        assert ex == [240.0, 300.0, 360.0] and em == [310.0, 360.0, 440.0]
        assert x[0] == [5.0, 6.0, 7.0]

        # 5. Hitachi F-7000 TXT with Data Points
        f7000 = folder / "f7000.TXT"
        f7000.write_text(
            "Model:\tF-7000 FL Spectrophotometer\n"
            "EX  Start WL:\t240.0 nm\n"
            "EX  End WL:\t360.0 nm\n"
            "EM  Start WL:\t310.0 nm\n"
            "EM  End WL:\t440.0 nm\n"
            "Data Points\n"
            "\t240.0\t300.0\t360.0\n"
            "310.0\t10.0\t20.0\t30.0\n"
            "360.0\t15.0\t25.0\t35.0\n"
            "440.0\t40.0\t50.0\t60.0\n",
            encoding="utf-8",
        )
        ex, em, _ = read_eem(f7000)
        assert ex == [240.0, 300.0, 360.0] and em == [310.0, 360.0, 440.0]

        # 6. Missing values (NaN / blank) in CSV and XLSX
        missing_csv = folder / "missing.csv"
        missing_csv.write_text(
            ",240,280,350\n"
            "310,10.0,NaN,NA\n"
            "350,20.0,30.0,\n"
            "440,40.0,50.0,60.0\n",
            encoding="utf-8",
        )
        ex, em, x = read_eem(missing_csv)
        assert math.isnan(x[0][1]) and math.isnan(x[0][2]) and math.isnan(x[1][2])

        missing_xlsx = folder / "missing.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append([None, 240, 280, 350])
        ws.append([310, 10.0, None, "NaN"])
        ws.append([350, 20.0, 30.0, ""])
        ws.append([440, 40.0, 50.0, 60.0])
        wb.save(missing_xlsx)

        assert main(folder) == 0
        summary = load_workbook(folder / "EEM_处理结果" / "02_五区积分汇总.xlsx",
                                read_only=True, data_only=True)
        try:
            logs = {row[0]: row for row in summary["运行记录"].iter_rows(min_row=2, values_only=True)}
            assert len(logs) == 7
            assert all(row[1] == "成功" for row in logs.values())
            assert "缺失值" in logs["missing.csv"][2]
            assert "缺失值" in logs["missing.xlsx"][2]
        finally:
            summary.close()

    print("Aqualog, FluoroMax-4, Cary Eclipse, F-7000 and missing-value tests passed")


if __name__ == "__main__":
    test()
