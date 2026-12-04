"""Batch Rayleigh interpolation and five-region EEM integration."""
from __future__ import annotations

import argparse
import bisect
import math
import os
import statistics
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from eem_readers import read_text_eem, read_text_eem_batch
from eem_metrics import METRIC_HEADERS, calculate_metrics


EX = list(range(200, 501, 10))
EM = list(range(250, 601, 2))
AREAS = [4000, 2500, 11000, 8450, 47800]
MF = [sum(AREAS) / area for area in AREAS]
DEFAULT_FIRST_WIDTH = 12.0
DEFAULT_SECOND_WIDTH = 20.0
DEFAULT_SECOND_OFFSET = 4.0
MAX_AUTO_FIRST_WIDTH = 35.0
MAX_AUTO_SECOND_WIDTH = 35.0
SATURATION_PLATEAU_RATIO = 0.985
REGIONS = [
    ([j for j, ex in enumerate(EX) if ex <= 250], [i for i, em in enumerate(EM) if em <= 330]),
    ([j for j, ex in enumerate(EX) if ex <= 250], [i for i, em in enumerate(EM) if 330 <= em <= 380]),
    ([j for j, ex in enumerate(EX) if ex <= 250], [i for i, em in enumerate(EM) if em >= 380]),
    ([j for j, ex in enumerate(EX) if ex >= 250], [i for i, em in enumerate(EM) if em <= 380]),
    ([j for j, ex in enumerate(EX) if ex >= 250], [i for i, em in enumerate(EM) if em >= 380]),
]


def read_xlsx_eem(path: Path) -> tuple[list[float], list[float], list[list[float]]]:
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book["Sheet1"] if "Sheet1" in book.sheetnames else book.worksheets[0]
        if sheet.max_row < 3 or sheet.max_column < 3:
            raise ValueError("至少需要两个 Ex 和两个 Em 波长点")
        if sheet.max_row * sheet.max_column > 1_000_000:
            raise ValueError("工作表过大；请移除数据区外的格式或内容")
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        book.close()
    if rows[0][0] not in (None, ""):
        raise ValueError("A1 应为空白")
    def numeric(value, position):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{position} 应为有限数值；公式请先保存计算结果")
        return float(value)
    def cell_intensity(value, position):
        if value is None:
            return math.nan
        if isinstance(value, str):
            text = value.strip().casefold()
            if text in ("", "nan", "na", "n/a", "null", "none", "-", "--"):
                return math.nan
            try:
                num = float(text)
                if math.isnan(num):
                    return math.nan
                if math.isfinite(num):
                    return num
            except ValueError:
                pass
            raise ValueError(f"{position} 应为有限数值或空白/NaN；公式请先保存计算结果")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{position} 应为有限数值；公式请先保存计算结果")
        if math.isnan(value):
            return math.nan
        if not math.isfinite(value):
            raise ValueError(f"{position} 含无穷大数值")
        return float(value)
    ex = [numeric(v, f"第一行第 {j+2} 列") for j, v in enumerate(rows[0][1:])]
    em = [numeric(row[0], f"第一列第 {i+2} 行") for i, row in enumerate(rows[1:])]
    x = [[cell_intensity(v, f"第 {i+2} 行第 {j+2} 列") for j, v in enumerate(row[1:])]
         for i, row in enumerate(rows[1:])]
    return ex, em, x


def _normalize_eem(ex: list[float], em: list[float], x: list[list[float]]
                   ) -> tuple[list[float], list[float], list[list[float]]]:
    if len(ex) < 2 or len(em) < 2 or len(x) != len(em) or any(len(row) != len(ex) for row in x):
        raise ValueError("强度矩阵须为至少 2×2，行数对应 Em、列数对应 Ex")
    if any(not math.isfinite(v) for v in ex + em) or any(
            math.isinf(v) for row in x for v in row):
        raise ValueError("波长或强度矩阵含非有限数值")
    ex, em, x = list(ex), list(em), [list(row) for row in x]
    if all(ex[i] > ex[i+1] for i in range(len(ex)-1)):
        ex.reverse()
        x = [row[::-1] for row in x]
    if all(em[i] > em[i+1] for i in range(len(em)-1)):
        em.reverse()
        x.reverse()
    if not all(ex[i] < ex[i+1] for i in range(len(ex)-1)) or not all(
            em[i] < em[i+1] for i in range(len(em)-1)):
        raise ValueError("Ex、Em 轴必须分别严格单调，不能有重复或乱序波长")
    return ex, em, x


def read_eem(path: Path) -> tuple[list[float], list[float], list[list[float]]]:
    """Read a standard workbook or a supported delimited text export."""
    if path.suffix.lower() == ".xlsx":
        ex, em, x = read_xlsx_eem(path)
    elif path.suffix.lower() in (".csv", ".txt", ".dat"):
        ex, em, x = read_text_eem(path)
    else:
        raise ValueError("支持的输入后缀为 .xlsx、.csv、.txt、.dat")
    return _normalize_eem(ex, em, x)


def read_eem_batch(path: Path) -> list[tuple[str | None, list[float], list[float], list[list[float]]]]:
    """Read one or more EEM samples from a workbook or text export."""
    if path.suffix.lower() == ".xlsx":
        ex, em, x = read_xlsx_eem(path)
        return [(None, *_normalize_eem(ex, em, x))]
    if path.suffix.lower() in (".csv", ".txt", ".dat"):
        return [(name, *_normalize_eem(ex, em, x)) for name, ex, em, x in read_text_eem_batch(path)]
    raise ValueError("支持的输入后缀为 .xlsx、.csv、.txt、.dat")


def read_matrix(path: Path) -> list[list[float]]:
    """Compatibility helper for the bundled example plot."""
    return read_eem(path)[2]


def line_fill(axis: list[float], values: list[float], keep: list[bool]) -> list[float]:
    known_axis = [a for a, ok in zip(axis, keep) if ok]
    known_values = [v for v, ok in zip(values, keep) if ok]
    if len(known_axis) < 2:
        raise ValueError("散射窗口外不足两个点，无法插值")
    result = []
    for a in axis:
        right = bisect.bisect_left(known_axis, a)
        if right == 0:
            result.append(known_values[0])
        elif right == len(known_axis):
            result.append(known_values[-1])
        elif known_axis[right] == a:
            result.append(known_values[right])
        else:
            left = right - 1
            fraction = (a - known_axis[left]) / (known_axis[right] - known_axis[left])
            result.append(known_values[left] + fraction * (known_values[right] - known_values[left]))
    return result


def estimate_first_width(x: list[list[float]], ex_axis: list[float], em_axis: list[float],
                         base_width: float = DEFAULT_FIRST_WIDTH,
                         max_width: float = MAX_AUTO_FIRST_WIDTH) -> float:
    """Widen the first-order Rayleigh mask when broadened scatter shoulders are present."""
    finite_vals = [v for row in x for v in row if math.isfinite(v)]
    if not finite_vals:
        return base_width
    global_max = max(finite_vals)
    if global_max <= 0:
        return base_width
    detected_outer = base_width
    for j, ex in enumerate(ex_axis):
        ridge = [x[i][j] for i, em in enumerate(em_axis)
                 if abs(em - ex) <= base_width and math.isfinite(x[i][j])]
        if not ridge:
            continue
        ridge_max = max(ridge)
        if ridge_max < 0.05 * global_max:
            continue
        beyond = [x[i][j] for i, em in enumerate(em_axis)
                  if max_width < em - ex <= max_width + 10.0 and math.isfinite(x[i][j])]
        if not beyond:
            continue
        valley = min(beyond)
        for i, em in enumerate(em_axis):
            delta = abs(em - ex)
            if base_width < delta <= max_width:
                val = x[i][j]
                if not math.isfinite(val):
                    continue
                if val >= 0.06 * ridge_max and val > 1.5 * max(valley, 0.0):
                    # Ensure the shoulder point is part of a decaying ridge rather than a rising peak.
                    outer = [x[k][j] for k, em_k in enumerate(em_axis)
                             if delta < abs(em_k - ex) <= max_width + 6.0
                             and (em_k - ex) * (em - ex) > 0 and math.isfinite(x[k][j])]
                    if outer and val > 1.35 * max(min(outer), 0.0):
                        detected_outer = max(detected_outer, delta)
    if detected_outer <= base_width:
        return base_width
    # Add a small margin so the next grid step outside the shoulder becomes the clean anchor.
    return min(max_width, math.ceil(detected_outer + 3.0))


def estimate_second_window(x: list[list[float]], ex_axis: list[float], em_axis: list[float],
                           base_offset: float = DEFAULT_SECOND_OFFSET,
                           base_width: float = DEFAULT_SECOND_WIDTH,
                           max_width: float = MAX_AUTO_SECOND_WIDTH,
                           fixed_offset: float | None = None) -> tuple[float, float]:
    """Estimate second-order Rayleigh center offset and broadened shoulder half-width."""
    finite_vals = [v for row in x for v in row if math.isfinite(v)]
    if not finite_vals:
        return (base_offset if fixed_offset is None else fixed_offset), base_width
    global_max = max(finite_vals)
    if global_max <= 0:
        return (base_offset if fixed_offset is None else fixed_offset), base_width

    if fixed_offset is None:
        offsets = []
        for j, ex in enumerate(ex_axis):
            band = [(em - 2 * ex, x[i][j]) for i, em in enumerate(em_axis)
                    if -10.0 <= em - 2 * ex <= 15.0 and math.isfinite(x[i][j])]
            bg = [x[i][j] for i, em in enumerate(em_axis)
                  if 25.0 < abs(em - (2 * ex + base_offset)) <= 40.0 and math.isfinite(x[i][j])]
            if not band or not bg:
                continue
            peak_val = max(val for _, val in band)
            if peak_val <= 0 or peak_val < 0.05 * global_max:
                continue
            bg_med = statistics.median(bg)
            if peak_val > 2.5 * max(bg_med, 1.0):
                peak_offs = [off for off, val in band if val >= 0.98 * peak_val]
                offsets.append(statistics.mean(peak_offs))
        if len(offsets) >= 3:
            est_offset = statistics.median(offsets)
            used_offset = base_offset if abs(est_offset - base_offset) <= 2.5 else round(est_offset, 2)
        else:
            used_offset = base_offset
    else:
        used_offset = float(fixed_offset)

    detected_outer = base_width
    for j, ex in enumerate(ex_axis):
        center = 2 * ex + used_offset
        ridge = [x[i][j] for i, em in enumerate(em_axis)
                 if abs(em - center) <= base_width and math.isfinite(x[i][j])]
        if not ridge:
            continue
        ridge_max = max(ridge)
        if ridge_max < 0.10 * global_max:
            continue
        beyond = [x[i][j] for i, em in enumerate(em_axis)
                  if max_width < abs(em - center) <= max_width + 12.0 and math.isfinite(x[i][j])]
        if not beyond:
            continue
        valley = min(beyond)
        for i, em in enumerate(em_axis):
            delta = abs(em - center)
            if base_width < delta <= max_width:
                val = x[i][j]
                if not math.isfinite(val):
                    continue
                if val >= 0.25 * ridge_max and val > 2.0 * max(valley, 0.0):
                    outer = [x[k][j] for k, em_k in enumerate(em_axis)
                             if delta < abs(em_k - center) <= max_width + 8.0
                             and (em_k - center) * (em - center) > 0 and math.isfinite(x[k][j])]
                    if outer and val > 1.35 * max(min(outer), 0.0):
                        detected_outer = max(detected_outer, delta)
    if detected_outer <= base_width:
        return used_offset, base_width
    return used_offset, min(max_width, math.ceil(detected_outer + 3.0))


def detect_flat_top_saturation(x: list[list[float]]) -> tuple[set[tuple[int, int]], float]:
    """Detect detector ceiling flat-top saturation (e.g. ~2.62e6) beyond exact 9999.9."""
    finite_vals = [v for row in x for v in row if math.isfinite(v)]
    if not finite_vals:
        return set(), 0.0
    global_max = max(finite_vals)
    if global_max <= 100.0:
        return set(), global_max
    threshold = SATURATION_PLATEAU_RATIO * global_max
    candidates = {(i, j) for i, row in enumerate(x) for j, v in enumerate(row)
                  if math.isfinite(v) and v >= threshold}
    if len(candidates) < 5:
        return set(), global_max
    dense_interior = sum(
        1 for i, j in candidates
        if sum((ni, nj) in candidates for ni, nj in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1))) >= 3
    )
    if dense_interior < 2 and len(candidates) < 10:
        return set(), global_max
    return candidates, global_max


def _safe_line_fill(axis: list[float], values: list[float], keep: list[bool]
                    ) -> tuple[list[float], list[bool]] | None:
    known_axis = [a for a, ok in zip(axis, keep) if ok]
    known_values = [v for v, ok in zip(values, keep) if ok]
    if len(known_axis) < 2:
        return None
    result, inside = [], []
    for a in axis:
        right = bisect.bisect_left(known_axis, a)
        if right == 0:
            result.append(known_values[0])
            inside.append(False)
        elif right == len(known_axis):
            result.append(known_values[-1])
            inside.append(False)
        elif known_axis[right] == a:
            result.append(known_values[right])
            inside.append(True)
        else:
            left = right - 1
            fraction = (a - known_axis[left]) / (known_axis[right] - known_axis[left])
            result.append(known_values[left] + fraction * (known_values[right] - known_values[left]))
            inside.append(True)
    return result, inside


def interpolate(x: list[list[float]], ex_axis=EX, em_axis=EM,
                first_width: float | None = None,
                second_width: float | None = None,
                second_offset: float | None = None,
                auto_first_width: bool = True,
                auto_second_width: bool = True,
                diagnostics: dict | None = None):
    if len(x) != len(em_axis) or any(len(row) != len(ex_axis) for row in x):
        raise ValueError("强度矩阵与 Ex、Em 波长轴的长度不一致")
    if first_width is None:
        used_first_width = (estimate_first_width(x, ex_axis, em_axis)
                            if auto_first_width else DEFAULT_FIRST_WIDTH)
    else:
        used_first_width = float(first_width)

    if second_width is None or second_offset is None:
        est_offset, est_width = estimate_second_window(
            x, ex_axis, em_axis, fixed_offset=second_offset
        )
        used_second_offset = est_offset if second_offset is None else float(second_offset)
        used_second_width = (
            (est_width if auto_second_width else DEFAULT_SECOND_WIDTH)
            if second_width is None else float(second_width)
        )
    else:
        used_second_offset = float(second_offset)
        used_second_width = float(second_width)

    first = [[abs(em - ex) <= used_first_width for ex in ex_axis] for em in em_axis]
    second = [[abs(em - (2 * ex + used_second_offset)) <= used_second_width for ex in ex_axis]
              for em in em_axis]
    missing = [[not math.isfinite(v) for v in row] for row in x]
    missing_count = sum(map(sum, missing))
    mask = [[first[i][j] or second[i][j] or missing[i][j]
             for j in range(len(ex_axis))] for i in range(len(em_axis))]
    exact_saturated = sum(value == 9999.9 for row in x for value in row)
    if any(x[i][j] == 9999.9 and not mask[i][j]
           for i in range(len(em_axis)) for j in range(len(ex_axis))):
        raise ValueError("散射窗口外发现 9999.9 饱和值，未自动填补")
    plateau_coords, global_max = detect_flat_top_saturation(x)
    plateau_outside = sum(1 for i, j in plateau_coords if not mask[i][j])
    saturated = max(exact_saturated, len(plateau_coords))
    if diagnostics is not None:
        diagnostics["first_width"] = used_first_width
        diagnostics["second_width"] = used_second_width
        diagnostics["second_offset"] = used_second_offset
        diagnostics["plateau_outside"] = plateau_outside
        diagnostics["global_max"] = global_max
        diagnostics["missing_count"] = missing_count
    vertical = [_safe_line_fill(em_axis, [x[i][j] for i in range(len(em_axis))],
                                [not mask[i][j] for i in range(len(em_axis))]) for j in range(len(ex_axis))]
    horizontal = [_safe_line_fill(ex_axis, x[i], [not m for m in mask[i]]) for i in range(len(em_axis))]
    if all(v is None for v in vertical) and all(h is None for h in horizontal):
        raise ValueError("散射窗口外不足两个有效点，无法插值")
    filled = []
    for i in range(len(em_axis)):
        row = []
        for j in range(len(ex_axis)):
            if not mask[i][j]:
                row.append(x[i][j])
            else:
                v_col, h_row = vertical[j], horizontal[i]
                if v_col is not None and h_row is not None:
                    v_val, v_in = v_col[0][i], v_col[1][i]
                    h_val, h_in = h_row[0][j], h_row[1][j]
                    if v_in and h_in:
                        val = (v_val + h_val) / 2
                    elif v_in:
                        val = v_val
                    elif h_in:
                        val = h_val
                    else:
                        val = min(v_val, h_val)
                elif v_col is not None:
                    val = v_col[0][i]
                elif h_row is not None:
                    val = h_row[0][j]
                else:
                    val = 0.0
                row.append(max(0.0, val))
        filled.append(row)
    counts = [sum(map(sum, first)),
              sum(second[i][j] and not first[i][j] for i in range(len(em_axis)) for j in range(len(ex_axis))),
              sum(map(sum, mask)), saturated]
    return filled, counts


REGION_PLANES = [
    [(-1, 0, 250), (0, -1, 330), (-1, 1, 0)],
    [(-1, 0, 250), (0, 1, -330), (0, -1, 380), (-1, 1, 0)],
    [(-1, 0, 250), (0, 1, -380), (-1, 1, 0)],
    [(1, 0, -250), (0, -1, 380), (-1, 1, 0)],
    [(1, 0, -250), (0, 1, -380), (-1, 1, 0)],
]


def clip_polygon(poly, plane):
    """Clip (Ex, Em, intensity) vertices against one wavelength half-plane."""
    if not poly:
        return []
    a, b, c = plane
    result = []
    previous = poly[-1]
    fprevious = a * previous[0] + b * previous[1] + c
    for current in poly:
        fcurrent = a * current[0] + b * current[1] + c
        inside_previous, inside_current = fprevious >= 0, fcurrent >= 0
        if inside_previous != inside_current:
            t = fprevious / (fprevious - fcurrent)
            result.append(tuple(previous[k] + t * (current[k] - previous[k]) for k in range(3)))
        if inside_current:
            result.append(current)
        previous, fprevious = current, fcurrent
    return result


def polygon_moments(poly):
    """Exact area and piecewise-linear intensity volume of a clipped triangle."""
    area, volume = 0.0, 0.0
    for k in range(1, len(poly) - 1):
        p, q, r = poly[0], poly[k], poly[k + 1]
        triangle_area = abs((q[0] - p[0]) * (r[1] - p[1]) -
                            (q[1] - p[1]) * (r[0] - p[0])) / 2
        area += triangle_area
        volume += triangle_area * (p[2] + q[2] + r[2]) / 3
    return area, volume


def generic_region_integrals(x, ex_axis, em_axis):
    """Split cells into triangles so FRI cuts need not coincide with grid points."""
    areas = [[] for _ in range(5)]
    volumes = [[] for _ in range(5)]
    z = [[max(0.0, x[i][j]) if em > ex else 0.0
          for j, ex in enumerate(ex_axis)] for i, em in enumerate(em_axis)]
    for i in range(len(em_axis) - 1):
        for j in range(len(ex_axis) - 1):
            p00 = (ex_axis[j], em_axis[i], z[i][j])
            p10 = (ex_axis[j + 1], em_axis[i], z[i][j + 1])
            p11 = (ex_axis[j + 1], em_axis[i + 1], z[i + 1][j + 1])
            p01 = (ex_axis[j], em_axis[i + 1], z[i + 1][j])
            for triangle in ((p00, p10, p11), (p00, p11, p01)):
                for region, planes in enumerate(REGION_PLANES):
                    poly = triangle
                    for plane in planes:
                        poly = clip_polygon(poly, plane)
                        if len(poly) < 3:
                            break
                    if len(poly) >= 3:
                        area, volume = polygon_moments(poly)
                        if area:
                            areas[region].append(area)
                            volumes[region].append(volume)
    return [math.fsum(v) for v in volumes], [math.fsum(a) for a in areas]


def calculate_fri(x: list[list[float]], ex_axis=EX, em_axis=EM):
    if len(x) != len(em_axis) or any(len(row) != len(ex_axis) for row in x):
        raise ValueError("强度矩阵与 Ex、Em 波长轴的长度不一致")
    if list(ex_axis) == EX and list(em_axis) == EM:
        # Preserve the already published outputs for the original instrument grid.
        z = [[max(0.0, x[i][j]) if em > ex else 0.0 for j, ex in enumerate(EX)]
             for i, em in enumerate(EM)]
        phi = []
        for cols, rows in REGIONS:
            total = 0.0
            for ri, i in enumerate(rows):
                row_weight = 0.5 if ri in (0, len(rows) - 1) else 1.0
                for cj, j in enumerate(cols):
                    col_weight = 0.5 if cj in (0, len(cols) - 1) else 1.0
                    total += z[i][j] * row_weight * col_weight
            phi.append(total * 10 * 2)
        areas = AREAS
    else:
        phi, areas = generic_region_integrals(x, ex_axis, em_axis)
    if any(a <= 0 for a in areas):
        raise ValueError("扫描范围内至少一个 FRI 区域没有面积")
    mf = [sum(areas) / a for a in areas]
    normalized = [p * m for p, m in zip(phi, mf)]
    total = sum(normalized)
    if total <= 0 or not math.isfinite(total):
        raise ValueError("面积归一化积分总量不为正")
    return phi + normalized + [v / total for v in normalized] + [total], areas


def integrate(x: list[list[float]], ex_axis=EX, em_axis=EM) -> list[float]:
    return calculate_fri(x, ex_axis, em_axis)[0]


def has_full_fri_range(ex_axis: list[float], em_axis: list[float]) -> bool:
    return ex_axis[0] < 250 < ex_axis[-1] and em_axis[0] < 330 < 380 < em_axis[-1]


def _save_workbook_safe(book: Workbook, path: Path) -> None:
    tmp = path.with_name(f".~tmp_{path.name}")
    try:
        book.save(tmp)
        os.replace(tmp, path)
    except PermissionError as exc:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise PermissionError(
            f'无法写入 "{path.name}"，文件可能正在 Excel 中打开。请关闭 Excel 后重新运行。'
        ) from exc
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise


def save_matrix(path: Path, x: list[list[float]], ex_axis=EX, em_axis=EM):
    book = Workbook()
    sheet = book.active
    sheet.title = "Sheet1"
    sheet.append([None] + list(ex_axis))
    for em, row in zip(em_axis, x):
        sheet.append([em] + row)
    _save_workbook_safe(book, path)


def save_summary(path: Path, results, log, area_rows=None, metric_rows=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "积分结果"
    sheet.append(["文件名"] + [f"Phi_{i}" for i in "I II III IV V".split()] +
                 [f"PhiN_{i}" for i in "I II III IV V".split()] +
                 [f"P_{i}" for i in "I II III IV V".split()] + ["PhiN_total"])
    for row in results:
        sheet.append(row)
    sheet = book.create_sheet("荧光指标")
    sheet.append(METRIC_HEADERS)
    for filename, metrics in metric_rows or []:
        sheet.append([filename] + [metrics[key] for key in METRIC_HEADERS[1:]])
    sheet = book.create_sheet("运行记录")
    sheet.append(["文件名", "状态", "说明", "一阶点数", "二阶点数", "插值点数", "饱和点数"])
    for row in log:
        sheet.append(row)
    sheet = book.create_sheet("方法")
    sheet.append(["项目", "规则"])
    for row in [
        ("输入", "标准 XLSX/CSV、三列长表、岛津 CSV、日立 F-4600/F-7000 TXT（含多样本合并）、HORIBA Aqualog/FluoroMax-4、Cary Eclipse、PicoQuant；支持缺失值插值"),
        ("插值", "一阶默认 |Em−Ex|≤12 nm（自动展宽至 ≤25 nm）；二阶自动校准中心并默认 ±20 nm（自动展宽至 ≤35 nm）；同批次默认统一散射半宽"),
        ("积分", "负数及 Em≤Ex 记 0；原仪器网格沿用二维梯形法，其他网格以三角网格线性插值并按边界裁剪积分"),
        ("面积归一化", "PhiN_i=Phi_i×(本文件各区域总面积/本文件区域面积_i)；P_i=PhiN_i/sum(PhiN_i)"),
        ("分区边界", "I: Ex≤250/Em≤330；II: Ex≤250/330–380；III: Ex≤250/Em≥380；IV: Ex≥250/Em≤380；V: Ex≥250/Em≥380"),
        ("荧光指标数据", "在瑞利散射插值后的矩阵计算；负强度记 0；非测量波长在原波长网格内线性插值，不外推"),
        ("BIX", "F(Ex310,Em380)/F(Ex310,Em430)；Huguet et al. 2009"),
        ("FI_470_520", "F(Ex370,Em470)/F(Ex370,Em520)；使用 470/520 nm 版本，不是早期 450/500 nm 版本"),
        ("HIX_Ohno", "Ex254 nm；H=Em435–480 nm 积分，L=Em300–345 nm 积分；HIX=H/(L+H)；Ohno 2002 归一化版本"),
        ("Peak_B、Peak_T", "B=F(Ex275,Em310)，T=F(Ex275,Em340)"),
        ("Peak_A、Peak_M、Peak_C", "固定 Ex 下按 Em 区间取峰值及峰位：A=Ex260/Em380–460；M=Ex312/Em380–420；C=Ex350/Em420–480 nm"),
        ("指标缺值", "所需波长不在扫描范围，或比值分母为 0 时对应单元格留空；具体项见荧光指标的备注列"),
        ("用途", "插值点是估计值；不同扫描范围的 FRI 比例不可直接比较，应先统一波长范围"),
    ]:
        sheet.append(row)
    sheet = book.create_sheet("分区面积")
    sheet.append(["文件名", "区域", "面积_nm2", "MF"])
    if area_rows is None:
        area_rows = [("", AREAS)]
    for filename, areas in area_rows:
        for name, area in zip("I II III IV V".split(), areas):
            sheet.append([filename, name, area, sum(areas) / area])
    _save_workbook_safe(book, path)


def main(input_dir: Path, first_width: float | None = None,
         second_width: float | None = None,
         second_offset: float | None = None,
         auto_first_width: bool = True,
         auto_second_width: bool = True,
         per_file_width: bool = False) -> int:
    if not input_dir.is_dir():
        print(f"输入文件夹不存在：{input_dir}")
        return 2
    files = sorted((p for p in input_dir.iterdir() if p.is_file()
                    and p.suffix.lower() in (".xlsx", ".csv", ".txt", ".dat")
                    and not p.name.startswith("~$")),
                   key=lambda p: p.name)
    if not files:
        print("当前文件夹顶层没有 .xlsx、.csv、.txt 或 .dat 文件")
        return 2
    output = input_dir / "EEM_处理结果"
    matrix_dir = output / "01_插值矩阵"
    matrix_dir.mkdir(parents=True, exist_ok=True)
    results, log, area_rows, metric_rows = [], [], [], []
    loaded_samples = []

    for path in files:
        print(f"读取：{path.name}", flush=True)
        try:
            batch = read_eem_batch(path)
            for sample_name, ex_axis, em_axis, x in batch:
                if sample_name is None:
                    display_name = path.name
                    out_name = path.name if path.suffix.lower() == ".xlsx" else path.name + ".xlsx"
                else:
                    display_name = f"{path.name}::{sample_name}"
                    out_name = f"{path.stem}_{sample_name}.xlsx"
                loaded_samples.append((display_name, out_name, ex_axis, em_axis, x))
        except Exception as exc:
            print(f"  失败：{exc}", flush=True)
            log.append([path.name, "失败", str(exc), None, None, None, None])

    batch_first = first_width
    batch_second = second_width
    if not per_file_width and loaded_samples:
        def _batch_max_width(estimator, default: float) -> float:
            widths = []
            for _, _, ex_a, em_a, x in loaded_samples:
                try:
                    widths.append(estimator(x, ex_a, em_a))
                except Exception:
                    pass
            return max(widths, default=default)

        if batch_first is None:
            batch_first = (_batch_max_width(estimate_first_width, DEFAULT_FIRST_WIDTH)
                           if auto_first_width else DEFAULT_FIRST_WIDTH)
        if batch_second is None:
            batch_second = (_batch_max_width(
                lambda x, ex_a, em_a: estimate_second_window(x, ex_a, em_a, fixed_offset=second_offset)[1],
                DEFAULT_SECOND_WIDTH,
            ) if auto_second_width else DEFAULT_SECOND_WIDTH)

    for display_name, out_name, ex_axis, em_axis, x in loaded_samples:
        print(f"处理：{display_name}", flush=True)
        try:
            diag: dict = {}
            corrected, counts = interpolate(
                x, ex_axis, em_axis,
                first_width=batch_first,
                second_width=batch_second,
                second_offset=second_offset,
                auto_first_width=auto_first_width,
                auto_second_width=auto_second_width,
                diagnostics=diag,
            )
            metrics = calculate_metrics(corrected, ex_axis, em_axis)
            notes = []
            used_f = diag.get("first_width", DEFAULT_FIRST_WIDTH)
            used_s = diag.get("second_width", DEFAULT_SECOND_WIDTH)
            used_off = diag.get("second_offset", DEFAULT_SECOND_OFFSET)
            if used_f > DEFAULT_FIRST_WIDTH:
                prefix = "批次统一" if (not per_file_width and first_width is None and len(loaded_samples) > 1) else "自动展宽"
                notes.append(f"一阶散射窗口{prefix}至 ±{used_f:g} nm")
            if used_s > DEFAULT_SECOND_WIDTH or not math.isclose(used_off, DEFAULT_SECOND_OFFSET, abs_tol=0.5):
                notes.append(f"二阶散射窗口 Em−(2Ex{used_off:+g}) ±{used_s:g} nm")
            if diag.get("missing_count", 0) > 0:
                notes.append(f"矩阵含 {diag['missing_count']} 个缺失值已插值填补")
            if diag.get("plateau_outside", 0) > 0:
                notes.append(
                    f"散射窗口外检测到 {diag['plateau_outside']} 个平顶过曝点"
                    f"（峰值约 {diag['global_max']:,.0f}），特征峰/积分可能偏低，建议稀释重测"
                )
                print(f"  警告：{notes[-1]}", flush=True)
            if has_full_fri_range(ex_axis, em_axis):
                values, areas = calculate_fri(corrected, ex_axis, em_axis)
                status = "成功"
            else:
                values, areas = [None] * 16, None
                status = "部分完成"
                notes.append("扫描波长范围未覆盖全部五区；已输出矩阵和可计算的荧光指标，FRI 留空")
            note = "；".join(notes)
            save_matrix(matrix_dir / out_name, corrected, ex_axis, em_axis)
            results.append([display_name] + values)
            if areas is not None:
                area_rows.append((display_name, areas))
            metric_rows.append((display_name, metrics))
            log.append([display_name, status, note] + counts)
        except PermissionError:
            raise
        except Exception as exc:
            print(f"  失败：{exc}", flush=True)
            log.append([display_name, "失败", str(exc), None, None, None, None])
    save_summary(output / "02_五区积分汇总.xlsx", results, log, area_rows, metric_rows)
    failures = sum(row[1] == "失败" for row in log)
    partial = sum(row[1] == "部分完成" for row in log)
    print(f"完成：{len(results) - partial} 成功，{partial} 部分完成，{failures} 失败。\n输出目录：{output}")
    return 1 if failures else 0


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="三维荧光 EEM 瑞利散射插值与五区积分")
    parser.add_argument("folder", nargs="?", default=None, help="输入数据文件夹路径（默认当前目录）")
    parser.add_argument("--first-width", type=float, default=None,
                        help="手动指定一阶瑞利散射半宽 (nm)；不指定时默认 12 nm 并支持自动展宽")
    parser.add_argument("--second-width", type=float, default=None,
                        help="手动指定二阶瑞利散射半宽 (nm)；不指定时默认 20 nm 并支持自动展宽")
    parser.add_argument("--second-offset", type=float, default=None,
                        help="手动指定二阶瑞利散射中心偏移 (nm)，即 Em-(2Ex+offset)；默认自动校准")
    parser.add_argument("--no-auto-first-width", action="store_true",
                        help="关闭一阶瑞利散射窗口自动展宽")
    parser.add_argument("--no-auto-second-width", action="store_true",
                        help="关闭二阶瑞利散射窗口自动展宽")
    parser.add_argument("--per-file-width", action="store_true",
                        help="按单个文件独立计算散射窗口（默认同批次统一最大窗口）")
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = _parse_args(sys.argv[1:])
        folder = Path(args.folder if args.folder is not None else Path.cwd()).resolve()
        sys.exit(main(
            folder,
            first_width=args.first_width,
            second_width=args.second_width,
            second_offset=args.second_offset,
            auto_first_width=not args.no_auto_first_width,
            auto_second_width=not args.no_auto_second_width,
            per_file_width=args.per_file_width,
        ))
    except Exception as exc:
        print(f"程序错误：{exc}")
        sys.exit(2)
