# BALDACCI Test 7 与 Test 11 的分皮实验

[指标 CSV](comparison.csv) · [Test 7 排料图](test7_comparison.png) · [Test 11 排料图](test11_comparison.png)

两项主实验分别限时 300 秒，种子 3407，未读取老师的坐标、角度和分配结果。采用原 Python/C++ 单张皮料搜索内核，分别优化两例的不同目标。仅对这两例做了开发验证，不能据此推断其他数据集的表现。每次只记录截止前完成的候选，最终绘图与独立验收在计时以外。两例都使用原始连续轮廓和原先质量解释回放，保留局部分区，检查需求、孔洞、越界和正面积重叠。

## Test 7

先比较件数，再比较放入的裁片面积。对每张皮分别改变扫描方向、网格间距、优先放入的类型和分配数量。只允许四个直角朝向。用互补需求引导后续搜索，按四类数量对单张方案去重，组合时删除超出订单的裁片。

3,960 个完成的单张候选中，皮料 0 有 1,479 个不同的数量组合，皮料 1 有 1,549 个。第 68 秒首次达到 278 件，第 287.91 秒得到最后选中方案。只缺两件类型 0。[选中坐标](test7_pool/test7.json) · [每轮记录](test7_pool/trials.csv)

[对同一候选集合重新选解](test7_pool/selection.json)得到以下结果。这是对已生成的数量组合做的事后对照，候选生成过程相同。

| 配对规则 | 完成件数 | 去洞利用率 |
|---|---:|---:|
| 固定皮料 0 面积最大方案，再挑皮料 1 | 267 | 71.53% |
| 只配相邻两轮 | 277 | 77.74% |
| 两张皮的候选允许交叉配对 | 278 | 78.40% |

另选第 1835、2948 轮两张已经放齐大件的方案，用 HiGHS 在局部冲突图中重排 249 × 551 的小矩形，原来的 271 件变为 275 件。多用约 109 秒，独立于五分钟结果。固定大件的解少了 5 件小矩形，所缺总面积小于 2 件类型 0，因而利用率更高。[补充实验坐标](rect7/test7.json)

## Test 11

改变优先填充的皮料、扫描方向、间距、角度组和分阶段投料方式。只有剩余裁片也全部放完的方案才能入选。比较两张皮中利用率较高的那张。原算法为 68.68%，新解为 71.59%，两者整体都是 52.89%。[选中坐标](test11_focus/test11.json)

另量出每张皮料最右侧裁片之外面积最大的连通区域，取两张中的最大值。原算法约 185.90 万，新解约 198.84 万，单位为输入坐标单位的平方。此指标依赖方向。作为补充，最大空白内切圆的估计直径从 1064.89 增至 1131.14，计算容差 0.2。两项均扣除孔洞，未扣除质量分区，不能直接当成适合任意裁片的无缺陷余料。

## 复跑

在真皮仓库根目录运行。请用新输出目录。矩形补排使用本地 .cache/optimization_deps 中的 highspy 1.16.1，轮号对应本次归档。主实验不需要 HiGHS。

```powershell
.\.venv\Scripts\python.exe rust_leather/pool.py .cache/new_pool 300
.\.venv\Scripts\python.exe rust_leather/concentrate.py .cache/new_focus 300
.\.venv\Scripts\python.exe rust_leather/rectangles.py results/deeper/test7_pool .cache/new_rect 1835 2948 120
.\.venv\Scripts\python.exe rust_leather/pair_audit.py
.\.venv\Scripts\python.exe rust_leather/deeper_report.py
```
