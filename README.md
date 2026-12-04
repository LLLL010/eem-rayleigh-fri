# 三维荧光 EEM：瑞利散射插值与五区积分

面向水质/溶解性有机质（DOM）分析的**免代码三维荧光（EEM）批处理工具**。将文件夹中的多型号仪器原始导出数据一键处理为去散射的可绘图矩阵，并自动计算**五区荧光区域积分（FRI）**、**BIX / FI / HIX 荧光指数**和 **Coble A/B/C/M/T 特征峰**。Windows 用户下载工具包、复制到数据文件夹、双击 `启动处理.bat` 即可运行。

## 工具能做什么

1. **多仪器格式与缺失值读取**：自动识别标准行列式 XLSX/CSV、三列长表 `(Ex, Em, Intensity)`、**HORIBA Aqualog / FluoroMax-4**、**Agilent Cary Eclipse**、**日立 F-4600 / F-7000**（含多样本合并导出 TXT）、**岛津 RF 系列**及 **PicoQuant F300**；支持非均匀/倒序波长轴与矩阵空白/`NaN` 缺失值自动插值填补。
2. **自适应瑞利散射插值与批次一致性**：一阶散射默认 `±12 nm`（检测到展宽肩峰时自动放宽至最多 `±35 nm`），二阶散射自动校准中心偏移（默认 `+4 nm`）并支持 `±20–35 nm` 自适应展宽；**同批次默认统一采用全批最大散射窗口**以保证样本间 FRI 可比，也可通过命令行参数手动指定或按单文件独立处理。
3. **过曝/饱和安全检查**：拦截散射带外 `9999.9` 饱和点，并自动识别高量程检测器的**连续平顶过曝**（如 `~2.62×10⁶` 满量程），在运行记录中给出告警与稀释重测提示。
4. **五区积分与荧光指标提取**：针对标准/非标准网格自动切换二维梯形法与三角网格半平面精确裁剪积分，输出各区 `Phi`、`PhiN`、`P`；提取 `BIX`、`FI_470_520`、`HIX_Ohno` 及 `A/B/C/M/T` 特征峰。

![示例 EEM 处理前后及五区占比](examples/example_before_after.png)

图中横轴为发射波长 Em，纵轴为激发波长 Ex。处理前后使用相同色标；绘图时的轻微平滑只改善等高线显示，**输出矩阵和积分均由未经绘图平滑的数据计算**。[查看示例文件与结果](examples/README.md)。

## 三步运行（Windows 64 位）

1. 前往 [GitHub Releases](https://github.com/LLLL010/eem-rayleigh-fri/releases) 下载最新 `eem-rayleigh-fri-win64-v1.8.1.zip`（或打开 [Windows 工具包 v1.8.1](dist/eem-rayleigh-fri-win64-v1.8.1.zip) 点击 **Download raw file**），解压。
2. 将 `eem_tool.exe` 和 `启动处理.bat` 一起复制到存放 EEM 数据的文件夹。该文件夹可同时放多个 `.xlsx`、`.csv`、`.txt` 和 `.dat`。
3. 双击 `启动处理.bat`。处理完毕后打开自动生成的 `EEM_处理结果` 文件夹。（请确保上一次生成的 `02_五区积分汇总.xlsx` 未在 Excel 中打开）。

程序读取所在文件夹顶层的所有 XLSX/CSV/TXT/DAT；输入文件保持原样。程序运行无需安装 Python、R 或 Excel；打开结果 XLSX 需要 Excel 或兼容软件。

> **Git LFS 下载提示**：`dist/*.zip` 以 Git LFS 存储，GitHub 首页的 **Code → Download ZIP** 只包含 LFS 指针。请优先从 [Releases](https://github.com/LLLL010/eem-rayleigh-fri/releases) 或单独的文件页面点击 **Download raw file** 下载。

## 输入格式

| 类型 | 表格排列 | 备注 |
|---|---|---|
| 标准 XLSX / CSV | 首行 Ex；首列 Em；内部为荧光强度 | XLSX 优先读 `Sheet1`；支持空白/`NaN` 缺失值；[下载示例](examples/input/示例数据.xlsx) |
| 三列长表 CSV / TXT | `(Ex, Em, Intensity)` 或 `(Em, Ex, Intensity)` | 自动透视为标准二维矩阵，缺失交叉点自动插值 |
| HORIBA Aqualog (`.dat`) | 首行 Ex（常含 `nm`、`Normalized by` 元数据行）；首列 Em | 自动跳过单位/归一化行并归整倒序与非均匀 CCD 轴；已用真实 `eemR` 样本验证 |
| HORIBA FluoroMax-4 (`.dat`) | 首格为样品名，Tab 分隔；首行 Ex、首列 Em | 已用真实 `eemR` 样本验证 |
| Agilent Cary Eclipse (`.csv`) | 成对列横向拼接（`EX_220.00,,...`）或 Z 轴表格式 | 自动识别两种导出结构并跳过尾部参数块；已用真实 `eemR` 样本验证 |
| 岛津 RF 系列 CSV | 第一行 Em；第一列 Ex；内部为荧光强度 | 自动识别并转为标准方向；已用真实岛津 CSV 验证 |
| 日立 F-4600 / F-7000 TXT | `Data Points` 后第一行 Ex、第一列 Em | 支持单样本及多 `Data Points` 合并导出 TXT；已用真实日立 TXT 验证 |
| PicoQuant F300 CSV/TXT/DAT | 第一行 Em；第一列 Ex；波长以米记录 | 自动换算为 nm 并转为标准方向 |

程序依据文件内容识别 CSV/TXT/DAT 的数据结构。输入波长轴可以有不同点数、不等间隔，或整体倒序。五区积分需要 Ex 范围跨过 **250 nm**，Em 范围跨过 **330 nm 和 380 nm**。扫描范围不足时，仍输出插值矩阵及能计算的荧光指标；五区积分留空，运行记录标记为“部分完成”。每条轴须按波长单调排列，且每个位置都有数值。日立须使用仪器导出的文本 `.TXT`，不是二进制 `.FD3`。

## 输出文件怎么读

运行后会得到：

```text
EEM_处理结果/
├─ 01_插值矩阵/          每个输入对应一个可绘图 XLSX
└─ 02_五区积分汇总.xlsx  所有样本的积分、荧光指标及处理记录
```

`01_插值矩阵` 中的 XLSX 与标准输入方向相同：**第一行 Ex、第一列 Em**，其余为处理后的强度。CSV/TXT/DAT 的结果文件名会保留原后缀，再加 `.xlsx`，便于对应原文件。

汇总工作簿中的 `积分结果` 包含：

| 列 | 含义 |
|---|---|
| `Phi_I`～`Phi_V` | 五个区域各自的原始积分 |
| `PhiN_I`～`PhiN_V` | 按区域面积修正后的积分 |
| `P_I`～`P_V` | 面积修正后各区占总量的比例；五区之和为 1 |
| `PhiN_total` | 五区面积修正积分之和 |

`荧光指标` 工作表给出 BIX、FI、HIX 和 A/B/C/M/T 峰强度；`运行记录` 说明每个文件的处理状态和插值点数；`分区面积` 列出每个样本各区域的面积及倍增系数。某个文件失败时，在 `运行记录` 的“说明”列查看原因。

## 处理和计算方法

**散射插值。** 一阶窗口为 `|Em − Ex| ≤ 12 nm`，二阶窗口为 `|Em − (2Ex + 4)| ≤ 20 nm`。程序沿 Em、Ex 两个方向，利用窗口外数据分别线性插值，再取两方向均值；仅替换窗口内数据。窗口外测量值保持原值。

**五区划分。** 在 Em–Ex 平面上按下表积分；`Em ≤ Ex` 处以及负强度按 0 计入。

| 区域 | Ex | Em |
|---|---|---|
| I | ≤ 250 nm | ≤ 330 nm |
| II | ≤ 250 nm | 330–380 nm |
| III | ≤ 250 nm | ≥ 380 nm |
| IV | ≥ 250 nm | ≤ 380 nm |
| V | ≥ 250 nm | ≥ 380 nm |

对于示例仪器的原始网格，积分使用二维梯形法；对于其他波长网格，按照真实坐标拆分网格、沿分区边界裁剪并积分。每区的面积修正系数为 `MF_i = 五区总面积 / 第 i 区面积`，因此 `PhiN_i = Phi_i × MF_i`，`P_i = PhiN_i / ΣPhiN_i`。**原始积分大小与占比排序可以不同**，因为五区面积不同。[使用说明](使用说明.md)包含更多输入与计算细节。

**荧光指标。** 在散射插值后的矩阵上计算；缺少精确波长点时，按原网格线性插值。BIX = `F(310,380)/F(310,430)`；FI 采用 `F(370,470)/F(370,520)` 版本；HIX 采用 Ex 254 nm 时 Em 435–480 nm 积分除以 Em 300–345 nm 与 435–480 nm 两段积分之和。A/M/C 峰在固定 Ex 下的指定 Em 范围取最大值，B/T 峰取固定波长点。完整峰位、公式和指标缺值规则见[使用说明](使用说明.md)。定义参考 [Huguet 等的 BIX](https://www.sciencedirect.com/science/article/pii/S0146638009000655)、[Ohno 的 HIX](https://pubs.acs.org/doi/10.1021/es0155276)及 [USGS 荧光指标与特征峰汇总](https://pubs.usgs.gov/publication/tm1D11/full)。

本工具执行散射窗口插值和 FRI；比较不同仪器或扫描设置的结果时，先使用相同波长范围。空白扣除、内滤效应等实验预处理应在输入前完成。

## 源码

入口为 [`eem_tool.py`](eem_tool.py)，CSV/TXT/DAT 解析在 [`eem_readers.py`](eem_readers.py)，荧光指标计算在 [`eem_metrics.py`](eem_metrics.py)。使用源码需要 Python 3.10 或更新版本，以及 [`requirements.txt`](requirements.txt) 中的依赖；例如在数据文件夹运行 `python /path/to/eem_tool.py`，也可以把数据文件夹路径作为第一个参数传入。示例结果可用 [`scripts/build_example.py`](scripts/build_example.py) 重建。
