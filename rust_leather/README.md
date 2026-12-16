# BALDACCI 双皮料求解实验

本目录是独立的 Rust 原型，沿用上一级仓库中的 BALDACCI 输入和 Python 几何复核。仅面向 Test 7、Test 11。依赖 [jagua-rs 与 LBF](https://github.com/JeroenGar/jagua-rs/tree/95ed1800e67793b18fd37b40468cb9eeab8a7588)，版本由 build.ps1 和 Cargo.lock 固定。

## 复跑

在 nesting-with-defects-repro 根目录用 PowerShell 运行。需要项目现有的 Python 环境、Rust stable 与 MSVC，build.ps1 会优先使用项目缓存内的 Rust 工具链。选一个尚不存在的输出路径。完整 D 组还需要本地已解码的教师文件；没有该文件时可用 `--modes B C` 单独对照。

```powershell
.\rust_leather\build.ps1
.\.venv\Scripts\python.exe rust_leather/test_pilot.py -v
.\.venv\Scripts\python.exe rust_leather/run.py --budget 300 --seed 3407 --jobs 6 --output .cache/new_run
```

每项实验用一个搜索进程。默认串行，示例中同时启动 6 个进程，各进程的 Rayon 线程数为 1。并行会影响限时内能完成的轮数。计时从读入 Rust 输入开始，包含导入和搜索，不含 Python 格式转换、独立验收、编译和绘图。按完整迭代结束的时间筛选候选，最后一轮可能在截止后才返回，超时结果不计。相同种子可以比较前若干轮，不能保证限时搜索每次的最终轮数都相同。

## 实验设置

- A 沿用原论文复现。单独运行 `benchmark_leather_time.py --test 7 --seconds 300 --output .cache/A7`，Test 11 同理。两张皮只有两种顺序，穷尽后提前停止。A 保留原有栅格目标和四个直角朝向。
- B 采用上游多箱 LBF，每次用新的随机种子重新构造，使用连续旋转和 5000 次采样配置。
- C 与 D 从 B 的同一初始搜索起步。自适应大邻域搜索按空间邻域、随机抽取、同类邻域、边缘四种策略删除一组裁片，按质量要求或面积等顺序补入。根据改善、接受情况更新权重。每 24 轮回到最好布局，每 72 轮重建。允许少量退步以离开局部最优。
- C 的补排在直角、15° 角度集合、连续角度之间切换。D 只把中间一组换成同一算例教师 DXF 中各类裁片的去重角度（四舍五入至 0.001°）。输入来自 `.cache/teacher_dxf_review/test7_teacher.json` 和 `test11_teacher.json`。不传入教师坐标、分配方案或放置次序。D 是样例内引导，不能视为独立测试集成绩。
- E 单独测试 Test 7。从 A 的 276 件合法布局起步，移走局部矩形，尝试插入弯形裁片，再补回矩形。只适用于还缺 4 件类型 2 的这个初始状态。限时按本轮 A 用时 22.29 秒扣减。起点由原算法生成，不读教师文件。

```powershell
.\.venv\Scripts\python.exe rust_leather/warm.py results/rust_pilot/A7/test7.json .cache/start7.json
.\.cache\rust-target\release\refill.exe .cache/start7.json 277.7 .cache/new_run/E7
.\.venv\Scripts\python.exe rust_leather/audit.py .cache/new_run/E7
```

## 验收和限制

- Rust 侧为减小浮点接触误差，将裁片轮廓向外偏移 0.08 个输入单位。Test 7 未标等级的类型 0、1 延续要求无缺陷材质的解释。Test 11 的类型 0 局部需要 4 级材质，Rust 侧按整件 4 级保守处理，原算法可按局部分区搜索。
- 排序依次考虑放入件数、少用皮、去洞总利用率，再以较满那张的利用率打破平局。允许缺件，故应同时看缺件类别和面积。Test 11 全部放完且都用两张皮时，总利用率相同。
- 保存每次刷新最优的候选，不保存所有中间布局。audit.py 对这些候选按原始未膨胀轮廓重算越界、孔洞、质量、需求和重叠，选取通过者。原始输入数据、教师文件和构建产物不随源码发布。report.py 从 A7、A11、B7 至 D11、E7 的已校验目录生成比较表和排料图。
