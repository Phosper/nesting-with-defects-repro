# BALDACCI 表 4 复现记录

[主实验明细 CSV](separate_ph/comparison.csv) · [论文表 4 转录](../../reference/paper_table4.csv) · [固定输入](../../data/baldacci) · [作者上传的论文全文](https://www.researchgate.net/publication/259099164_Algorithms_for_nesting_with_defects)

11 组都使用同一套参数。**9 组放完，合计 956/966 件，用皮 67 张**。与固定步长 50 的旧实现相比，多放 26 件、少用 6 张皮料。论文表 4 合计放入 937 件，用皮 65 张。主实验和论文都只在 Test 7、9 未放完，缺件数不同。Test 5、6 各比论文多用一张皮料。

## 逐例结果

点击编号查看坐标、配置和逐轮记录。利用率为 Util₁，按放入裁片面积除以已用皮料扣孔后的面积计算。CSV 还列出剔除覆盖率最低一张后的 Util₀。仅用一张时 Util₀ 留空。

| Test | 放入 / 需求 | 用皮 | 利用率 | 论文放入 | 论文用皮 | 论文利用率 | 布局 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [1](separate_ph/test1.json) | 54 / 54 | 6 | 59.38% | 54 | 6 | 61.4% | [排样图](separate_ph/test1.png) |
| [2](separate_ph/test2.json) | 34 / 34 | 5 | 52.06% | 34 | 5 | 54.1% | [排样图](separate_ph/test2.png) |
| [3](separate_ph/test3.json) | 39 / 39 | 5 | 53.85% | 39 | 5 | 49.7% | [排样图](separate_ph/test3.png) |
| [4](separate_ph/test4.json) | 42 / 42 | 6 | 48.40% | 42 | 6 | 47.5% | [排样图](separate_ph/test4.png) |
| [5](separate_ph/test5.json) | 58 / 58 | 11 | 54.59% | 58 | 10 | 57.7% | [排样图](separate_ph/test5.png) |
| [6](separate_ph/test6.json) | 43 / 43 | 14 | 46.23% | 43 | 13 | 48.0% | [排样图](separate_ph/test6.png) |
| [7](separate_ph/test7.json) | 276 / 280 | 2 | 77.11% | 258 | 2 | 75.6% | [排样图](separate_ph/test7.png) |
| [8](separate_ph/test8.json) | 79 / 79 | 1 | 72.89% | 79 | 1 | 66.8% | [排样图](separate_ph/test8.png) |
| [9](separate_ph/test9.json) | 37 / 43 | 11 | 40.17% | 36 | 11 | 42.9% | [排样图](separate_ph/test9.png) |
| [10](separate_ph/test10.json) | 54 / 54 | 4 | 57.75% | 54 | 4 | 57.2% | [排样图](separate_ph/test10.png) |
| [11](separate_ph/test11.json) | 240 / 240 | 2 | 52.89% | 240 | 2 | 52.4% | [排样图](separate_ph/test11.png) |

### Test 1 的六张皮料

初始栅格排入 51 件，在后两级分别补进 2 件、1 件。六张皮料各放 16、16、8、6、5、3 件。用皮张数与论文图 11 相同，利用率低 2.02 个百分点，具体布局也有差异。

![Test 1 的 54 件布局](separate_ph/test1.png)

## 从论文到代码

参照 Baldacci 等人 [Algorithms for nesting with defects](https://doi.org/10.1016/j.dam.2012.03.026) 第 3–7 节。单张搜索见 [C++ 实现](../../paper_search.cpp)，多张调度和参数见 [Python 入口](../../paper_leather.py)。表 4 只在验收和对照时读入。

| 论文步骤 | 实现与取值 |
| --- | --- |
| §3–4 栅格与质量 | 皮料向内取整，裁片和缺陷向外取整。裁片质量分区随裁片旋转。沿用[旧版输入处理](../../README.md#求解和验收口径)，包括对自交分区的修复。 |
| §5 式 (12) | 密度、包围盒内阻挡、左侧与上方或下方空隙、覆盖像素权重，系数均为 1。空隙用水平和竖直可见空格的并集估算。相同得分优先保留先扫描的位置，浮点运算顺序可能影响同分选择。 |
| §5.1 PH1、PH2、PH3 | PH1 从左上开始找首个可行位置。PH2 比较每列最上方的可行位置。PH3 比较横、纵及相邻角度共六个方向，严格上升。补排时从每个朝向的首个可行位置启动，压紧时从原位置启动。另测试了对不可行起点按冲突像素数惩罚的处理。 |
| §5.2 SNH1、SNH2 | 默认 SNH1 逐件选最高分。独立 SNH2 初始化枚举各类型各方向的可行位姿，保留前 K 个，重算可行性和得分后构造布局。SNH2 的补排和 PH3 压紧交替执行，偶数轮向左上，奇数轮向左下。能补入裁片时重置轮数，每次压紧持续到稳定或布局重复。 |
| §5.2.3 SNH3 | 对每组取所有皮料包围盒的最长边向上取整，再分别除以 512、1024、2048 得到每格的物理长度。保持纵横比，裁去无用边缘。主实验以 SNH1 起排，后两级把网格坐标翻倍并验证旧布局，再进入 SNH2 第 2 步。 |
| §5.3 SNCPH | 每张皮料分别运行 PH2、PH1、PH3。各自从全 1 权重开始，独立运行 3 轮，每级记录自己的覆盖历史。已覆盖格减 1，其余格加 1。按最终覆盖的质量和择优，同分取件数较多者。 |
| §6 MCH | 以细网格质量和初始化皮料成本及优先级，按未覆盖质量和与随机系数更新顺序。最多 6 种顺序，种子 0，优先级上限是最大成本的 2 倍，连续 50 次未找到新顺序则结束。按缺件数、已用皮料成本、未覆盖质量和依次择优。 |

**适用边界。** 论文没有逐例给出全部角度、起点、搜索预算和同分规则。表中具体参数以及 K=8、MaxIt=2、90° 角度步长属于复现设置。主实验不调用 SNH2 第 1 步，论文允许 SNH3 以 SNH1 或 SNH2 初始化。清洗后的几何、缺失质量标记的解释和未放完时的排序规则也可能影响结果。不能据此声称逐例还原作者代码或证明算法优于论文。

## 验收与补充实验

- 主实验最终选中的各张皮料合计在 512 级放入 902 件，1024 级补 39 件，2048 级再补 15 件。各级都检查继承位姿、需求、越界、质量与重叠。保存后按连续多边形重新回放最终坐标，核对孔洞、边界、质量、重叠、件数和面积。
- [混合策略对照](comparison.csv)在一个权重序列中依次用 PH2、PH1、PH3，各一次，11 组合计放入 947 件，用 68 张皮料。两种配置的搜索次数也不同，不能把变化全部归因于权重重置。
- [SNH2 初始化对照](snh2_start/comparison.csv)以混合策略为基准，在 Test 7、11 改用前 K 个位姿初始化，分别放入 269、240 件。两组件数均与混合策略相同，布局有所变化。
- [角度对照](angle15/comparison.csv)只把 Test 8 的步长改成 15°，仍然放完 79 件，用皮从 1 张增至 2 张。贪心搜索的第一次落位会影响后续可用空间。
- 上述实验全部独立保存。主表没有按样本跨配置挑选结果。Test 1 和 8 用主配置从头复跑，除耗时外，所有搜索记录、坐标及指标均一致。运行时有多任务并行，时间不宜与论文直接比较。

## 复跑与审计

在仓库根目录使用 Python 3.10 以上。实测 Windows x64，Python 3.13.5、NumPy 2.5.5、Shapely 2.2.0、OpenCV 5.1.0、Matplotlib 3.11.2、Zig 0.13.0。首次运行自动编译 C++17 动态库并缓存到 `.cache`，也可用环境变量 `CXX` 指定支持 GNU 参数的编译器。无需 GPU 或外部数据下载。

```bash
python -m pip install -r requirements-paper.txt
python -m unittest -v
python verify_paper_leather.py
python paper_leather.py --tests 1 8 --output .cache/recheck
python paper_leather.py --output .cache/full
python verify_paper_leather.py --directory .cache/full
```

第一条验收命令只回放已存档的主实验并重建 CSV。求解时省略 `--tests` 即跑全套。单独复跑补充实验可使用以下命令。

```bash
python paper_leather.py --repeats 0 --output .cache/mixed
python paper_leather.py --tests 7 11 --initial 2 --repeats 0 --output .cache/shortlist
python paper_leather.py --tests 8 --angle-step 15 --output .cache/angle15
python verify_paper_leather.py --directory .cache/mixed
python verify_paper_leather.py --directory .cache/shortlist --tests 7 11
python verify_paper_leather.py --directory .cache/angle15 --tests 8
```

JSON 中 `winner` 是从 0 开始的下标。外层指向选中的 MCH 顺序，各张皮料的 `winner` 对应选中的单张方案。每个方案的 `stages` 记录继承件数、补入件数、PH3 移动步数和压紧轮次。只保存获选布局的完整坐标。初版混合策略记录没有 `repeats` 字段，验收时按 0 处理。
