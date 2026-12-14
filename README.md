# Algorithms for nesting with defects · 论文复现

本仓库按 Baldacci、Boschetti、Ganovelli 和 Maniezzo 的论文实现了小规模栅格排样求解器，并复跑了表 2 中 Class I、每例 20 件的全部 10 个公开算例。使用 SNH2 压紧后，10 例共用 67 个箱，平均 6.7 个，与论文该行的平均箱数一致。[原论文，Discrete Applied Mathematics 163 (2014), 17–33](https://doi.org/10.1016/j.dam.2012.03.026)

## 表 4 真实皮料实验

[逐例结果、算法对应与复跑说明](results/paper/README.md) · [主实验 CSV](results/paper/separate_ph/comparison.csv) · [Test 1 排样图](results/paper/separate_ph/test1.png)

在相同的 11 组输入上，三档栅格逐级补排与压紧后，9 组放完，共放入 **956/966 件，使用 67 张皮料**。Test 7 缺 4 件，Test 9 缺 6 件。9 组用皮张数与表 4 相同，Test 5 和 6 各多用 1 张。作者未逐例披露搜索参数，数据清洗、角度与评分实现也会影响比较。

## 基线实验结果

| 实验 | 求解配置 | 实测结果 | 论文对照 |
| --- | --- | --- | --- |
| 表 2，Class I，20 件 × 10 例 | SNH1 + PH2，3 轮像素权重 | 200/200 件，69 箱，平均 6.9 | 平均 6.7 箱 |
| 同一组输入 | SNH2 + PH2 补排 + PH3 压紧，3 轮像素权重 | 200/200 件，67 箱，平均 6.7 | 平均 6.7 箱 |
| 自建带缺陷样例 | SNH2，多皮料 MCH | 17/17 件，使用 2 张皮料，Util₁ 为 76.92%，Util₀ 为 85.29% | 用于验证质量等级、孔洞和旋转约束 |
| [表 4，Leather Test 1–11](#baldacci-真实皮料) | 真实轮廓，PH2 + SNH1 + SNCPH + MCH，网格步长 50 | 8/11 组放完，共 930/966 件 | 9/11 组放完，共 937/966 件 |

表 2 的两种配置只在第 3 和第 8 个公开算例上得到了不同的箱数，SNH2 各少用一箱。每个布局都从原始栅格按输出位姿重新计算覆盖区域，检查边界、重叠、质量和需求。论文表 2 给出 10 例均值及其中达到最优的例数，未逐例公布箱数。本次验证范围是平均箱数和布局可行性，未认证最优解个数。[SNH1 逐例结果](results/class01_020.csv) · [SNH2 逐例结果](results/class01_020_snh2.csv) · [带缺陷样例布局](results/graded-leather.json)

## 本地复跑

表 2 与合成样例在仓库根目录使用 Python 3.10 或以上版本，仅用标准库。运行公开算例时，脚本首次从固定的上游提交下载 10 份 JSON，随后复用本地缓存。矩形的每个整数长度单位对应一格，保持 10 × 10 箱体尺寸，可旋转 90°。CSV 中的时间只统计本机求解，论文使用了不同硬件、语言和分辨率。[公开算例来源及固定版本](https://github.com/ktnr/BinPacking2D/tree/b2994e1a12670354008cce02bf48513dfc974a38/data/input/BPP/CLASS)

```bash
python -m unittest -v
python nesting.py examples/graded-leather.json --constructor snh2 --output layout.json
python benchmark_class01.py --constructor snh1 --output class01_snh1.csv
python benchmark_class01.py --constructor snh2 --output class01_snh2.csv
```

## 算法与复现约定

- **打分，式 (12)**。四项权重均取 1。依次计算左侧已展开区域内的密度、包围盒内已有占用或处于皮料外部的面积、左侧与上方的空隙、被覆盖像素的当前价值。按图 8，把空隙具体化为各行、列从零件边缘到最近障碍或边界之间的空闲像素并集。向下压紧时从下边缘量取垂直空隙。
- **单张排样，第 5.1–5.2 节**。PH1 按列从左到右、列内从上到下寻找首个可行位姿。PH2 比较各列首个可行位姿。两者都按允许的不同朝向搜索。SNH1 在剩余零件类型中选得分最高的一件。SNH2 为每类零件保留起始得分最高的 8 个位姿，随后补排、交替向左上和左下压紧。PH3 从已放置的可行位姿开始，在水平、垂直和相邻朝向中严格爬升。压紧按论文的 `MaxIt=2` 循环形式执行，这里的 2 和候选数 8 均为本实现选值。同一方向重现旧布局时结束该轮压紧。
- **多方案，第 5.3 节**。SNCPH 初始像素价值为 1，每轮给已覆盖像素减 1、未覆盖像素加 1，保留覆盖质量总和最大的方案。默认最多生成 3 个方案。在覆盖质量相同时优先件数，再按生成顺序破平。
- **多张皮料，第 6 节**。MCH 按像素质量和初始化皮料成本与优先级，按未覆盖像素的质量和及带种子的随机数更新顺序。本实现取 `Hmax=2×最大皮料成本`，最多尝试 50 次更新以得到新顺序。默认最多试 4 种顺序，完全相同的箱体只需一种。原文允许需求未满的实验，本实现先比较未放件数，再比较已使用皮料的总成本，最后比较剩余材料质量和。
- **基础求解器范围**。nesting.py 的输入是已离散化的小栅格，代码预枚举可行位姿。这个小栅格入口限定直角旋转、单一分辨率，PH3 仅用于压紧已有布局。表 1、表 2 其余行和表 3 仍待验证。下文的原始皮料基线也使用单档网格。多分辨率版本见 [paper_leather.py](paper_leather.py)。

## 输入、输出与表 4

每张皮料与每类零件使用等宽字符串行。从上向下写行，从左向右写列。`.` 在皮料上表示外部或孔洞，在零件上表示空白。数字 `1`–`9` 在皮料上表示可用质量，在零件上表示该格所需的最低质量。质量随零件旋转。每类零件给出需求数、贴紧轮廓的包围盒以及允许的逆时针旋转角度（0、90、180、270 的子集）。[完整输入示例](examples/graded-leather.json)

布局中的 `x, y` 是旋转后包围盒左上角的零基坐标。Util₁ 按所有已使用皮料的总覆盖格数除以总材料格数计算。缺陷中仍有质量等级的格子计入材料面积，孔洞和外部不计入。Util₀ 剔除覆盖率最低的一张后重新汇总；只用一张时输出 `null`。

### BALDACCI 真实皮料

以下为保留的单档网格基线，使用 `leather_test1.py`。新实验采用独立入口，见[表 4 复现报告](results/paper/README.md)。

[11 份输入 JSON](data/baldacci) · [22 组实测与论文对照 CSV](results/baldacci.csv) · [论文表 4](reference/paper_table4.csv)

步长 100 放完 5/11 组，合计 871/966 件。步长 50 放完 8/11 组，合计 930/966 件。每档都从头求解，未放入的裁片照实计入缺件数。比较利用率时应同时看放入件数和用皮张数。

表格每格按 **放入件数 / 用皮张数 / Util₁** 排列。点击 Test 查看输入，点击实测数字查看布局 JSON 和每轮记录，点击“图”查看排样。CSV 另列未放件数、Util₀、输入 SHA256 和文件路径。

| 输入 | 需求件数 | 步长 100 | 步长 50 | 论文表 4 |
| --- | ---: | --- | --- | --- |
| [Test 1](data/baldacci/Test1.json) | 54 | [54 / 7 / 52.68%](results/baldacci-test1.json) · [图](results/figures/baldacci-test1.png) | [54 / 7 / 55.18%](results/baldacci-test1-step50.json) · [图](results/figures/baldacci-test1-step50.png) | 54 / 6 / 61.4% |
| [Test 2](data/baldacci/Test2.json) | 34 | [34 / 6 / 46.77%](results/baldacci-test2.json) · [图](results/figures/baldacci-test2.png) | [34 / 5 / 52.06%](results/baldacci-test2-step50.json) · [图](results/figures/baldacci-test2-step50.png) | 34 / 5 / 54.1% |
| [Test 3](data/baldacci/Test3.json) | 39 | [39 / 5 / 50.55%](results/baldacci-test3.json) · [图](results/figures/baldacci-test3.png) | [39 / 5 / 50.55%](results/baldacci-test3-step50.json) · [图](results/figures/baldacci-test3-step50.png) | 39 / 5 / 49.7% |
| [Test 4](data/baldacci/Test4.json) | 42 | [42 / 6 / 48.40%](results/baldacci-test4.json) · [图](results/figures/baldacci-test4.png) | [42 / 7 / 42.74%](results/baldacci-test4-step50.json) · [图](results/figures/baldacci-test4-step50.png) | 42 / 6 / 47.5% |
| [Test 5](data/baldacci/Test5.json) | 58 | [57 / 12 / 47.84%](results/baldacci-test5.json) · [图](results/figures/baldacci-test5.png) | [58 / 12 / 49.84%](results/baldacci-test5-step50.json) · [图](results/figures/baldacci-test5-step50.png) | 58 / 10 / 57.7% |
| [Test 6](data/baldacci/Test6.json) | 43 | [42 / 15 / 41.38%](results/baldacci-test6.json) · [图](results/figures/baldacci-test6.png) | [43 / 15 / 43.03%](results/baldacci-test6-step50.json) · [图](results/figures/baldacci-test6-step50.png) | 43 / 13 / 48.0% |
| [Test 7](data/baldacci/Test7.json) | 280 | [253 / 2 / 62.61%](results/baldacci-test7.json) · [图](results/figures/baldacci-test7.png) | [268 / 2 / 72.04%](results/baldacci-test7-step50.json) · [图](results/figures/baldacci-test7-step50.png) | 258 / 2 / 75.6% |
| [Test 8](data/baldacci/Test8.json) | 79 | [71 / 2 / 29.70%](results/baldacci-test8.json) · [图](results/figures/baldacci-test8.png) | [79 / 2 / 36.45%](results/baldacci-test8-step50.json) · [图](results/figures/baldacci-test8-step50.png) | 79 / 1 / 66.8% |
| [Test 9](data/baldacci/Test9.json) | 43 | [34 / 10 / 38.22%](results/baldacci-test9.json) · [图](results/figures/baldacci-test9.png) | [36 / 11 / 38.20%](results/baldacci-test9-step50.json) · [图](results/figures/baldacci-test9-step50.png) | 36 / 11 / 42.9% |
| [Test 10](data/baldacci/Test10.json) | 54 | [54 / 6 / 38.16%](results/baldacci-test10.json) · [图](results/figures/baldacci-test10.png) | [54 / 5 / 45.33%](results/baldacci-test10-step50.json) · [图](results/figures/baldacci-test10-step50.png) | 54 / 4 / 57.2% |
| [Test 11](data/baldacci/Test11.json) | 240 | [191 / 2 / 42.51%](results/baldacci-test11.json) · [图](results/figures/baldacci-test11.png) | [223 / 2 / 47.77%](results/baldacci-test11-step50.json) · [图](results/figures/baldacci-test11-step50.png) | 240 / 2 / 52.4% |

#### 数据与复跑

输入采用 [OR-Datasets 的 BALDACCI 清洗版 JSON](https://github.com/Oscar-Oliveira/OR-Datasets/tree/e2e151cf241ab97d860f657cbfe515232e7096d7/Cutting-and-Packing/2D-Irregular/Datasets/BALDACCI/json)，保留[上游许可](data/baldacci/LICENSE)。11 个文件均按上游 Git 对象哈希核对。Test 11 的上游文件 Scarpa.json 在本仓库命名为 Test11.json，内容不变。Test 1 的 41 条裁片记录按需求量展开后共 54 件。每组需求件数和候选皮料数均与表 4 对应。

```bash
python -m pip install -r requirements-leather.txt
python leather_test1.py --test 7 --step 50
python verify_baldacci.py
```

`--test` 取 1–11，默认 1。步长以原始坐标单位计，默认 100。上例重跑 Test 7 并写入对应的布局和图片。只需复核已有结果时，安装依赖后直接运行 `python verify_baldacci.py`，它会逐个回读 22 份布局，检查各项指标并重建 CSV。

#### 求解和验收口径

- 使用 PH2/SNH1，按式 (12) 比较各列首个可行位置。SNCPH 每张最多生成 3 个方案，MCH 以种子 0 尝试最多 6 种顺序，优先减少未放入件数，再降低质量加权成本。仅使用 0°、90°、180°、270°，这组基线不调用 SNH2 压紧或 SNH3 逐级细化。
- 皮料仅取完全在材料内的网格，外轮廓扣除孔洞并集。裁片取与其内部相交的网格。皮料分区重叠处取最低质量，未标注区比该组最高缺陷等级高一级。裁片未标最低质量时，局部分区以外按需要无缺陷材料处理。
- Test 8、10、11 的裁片分区随裁片旋转和平移，重叠处取最高要求，并遵守整件显式最低质量。Test 8 的 0 级区域仍须落在皮料内。Test 10 有 4 个自交的分区轮廓，计算时使用 Shapely 的 `make_valid` 保留有面积的部分，裁至裁片内部，输入文件不变。
- 布局坐标是裁片逆时针旋转后包围盒的左下角，皮料和裁片均使用输入 JSON 的 ID。验收按连续多边形复核边界、孔洞、重叠、质量和需求。Util₁ 按实际裁片面积除以已用皮料扣孔后的总面积计算，Util₀ 先剔除覆盖率最低的一张。仅有一张时 Util₀ 留空。
