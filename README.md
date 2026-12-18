# Prompt2Physics-3D · 语言控制的三维抛体实验

在同一张实验台上提出问题、预测、发射和比较。语言指令和直接操作使用相同的实验条件、轨迹与历史记录。地球、火星和月球可以切换，靶点、接力与越障也在原场景中完成。

## 启动

在仓库根目录使用 Python 3.10 或更高版本以及 npm。安装本地 Three.js 后，无需联网加载三维库。

```bash
python -m pip install -r requirements.txt
npm ci
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 [实验台](http://127.0.0.1:8000/) 或 [仅本地模式](http://127.0.0.1:8000/?offline)。无密钥时自动使用本地指令解析与仿真。浏览器不支持 WebGL 2 时仍可操作平面轨迹、图表和实验面板。

如需模型解析、开放问答和 Prompt-only 估算，可按已有的 `.env.example` 配置未跟踪的 `.env`。保留已有设置。使用 `LLM_PROVIDER` 指定 `gemini` 或 `deepseek`，填写相应的 `GEMINI_API_KEY` 或 `DEEPSEEK_API_KEY`。模型名和服务地址读取项目配置。混合解析优先处理明确的本地指令，遇到未覆盖的表达再请求模型。优先模型模式仍执行本地约束校验。模型请求会发送问题、有关条件与必要的对话或观测。语音转写由浏览器提供，可能需要网络和麦克风授权。

## 一个可以直接复现的实验

1. 选择“棉花 vs 西瓜”。点“先预测”放置落点旗或写下理由，再运行。A、B 是真空对照，C、D 是静止空气对照，物体顺序相同。方向预测比较 D 和 C。
2. 输入“比较 A 和 C”检验空气的影响。点击局部图放大短轨迹，拖动曲线或时间轴，再点“问这一点”。“同一时刻”按实际秒数对齐，“同一进度”按各自飞行时间的百分比对齐。
3. 输入“在地球静风空气中，拆分棉花和西瓜的质量与外形影响”。A 和 D 是原预设，B 和 C 是交叉组合。星号表示假设质量。比较 A 与 B 只改变质量，比较 A 与 C 只改变直径和阻力系数。追问“各自贡献多少”可看到两种改变顺序下的平均边际贡献。
4. 点击一条轨迹再输入“从这条轨迹出发，角度再加五度”。也可以说“B 组最高点的速度是多少”。字母指当前图表的轨迹，`#0` 等编号指已提交的条件。多组对照不会自动覆盖发射条件。
5. “迁移题”使用新的物体、角度或星球。先作答，再用相同的仿真器验证。“实验记录”支持回看、恢复、复盘和导出。记录保留在当前页面会话中，导出的 JSON 包含输入、预测、实验条件和观测，不包含密钥或会话标识。

手动拖动发射杆、调整控制面板或切换物体会先生成草稿。试轨预览不提交实验。锁定初速度或角度可避免误改。实验场和图表可用空格控制回放，方向键前后移动 0.01 秒，配合 Shift 移动 0.1 秒。

## 验证与目录

```bash
python -m pytest -q
python -m eval.inquiry_eval
python -m eval.interaction_eval
```

- `backend/inquiry/` 将语言、手动草稿和选中轨迹解析为受约束的指令，校验后由同一仿真器执行。确定性证据与模型讨论分开显示。模型估算可在“指令”内单独请求，只提供发射前条件与题目。
- `web_demo/` 是唯一的操作界面。旧的挑战地址会回到此实验台。三维运动、图表和问答共享轨迹，用位置和速度做三次 Hermite 插值。
- `eval.inquiry_eval` 检查 32 轮对话。加 `--live` 会请求已配置的模型，默认离线。查看输出中的解析来源即可区分本地、模型与回退。
- `eval.interaction_eval` 对 20 个脚本任务分别传入点击信息、省略点击信息、显式写出轨迹编号。检查 8 个指代修改、4 个物理读数、4 个明确指令与 4 个约束场景。省略指代信息后允许用字母补充一次。记录首轮达标、澄清、补充轮次和错误提交。需要追问的模糊条件以正确追问为达标。该测试使用固定的本地解析器，只检验系统行为，不能证明学习效果或模型泛化能力。

## 原版冻结评测

以下表格及已有论文对应理想抛体的 Prompt-only 与 Typed Command + Trace-Grounded 对照。新增的界面、阻力、质量干预和多轮任务需要单独评估。原始 `backend/physics.py`、`backend/models/` 和 `eval/paraphrases.jsonl` 保留用于复现。原命令 `python -m eval.run_eval --runs 2 --workers 6` 和 `python -m eval.plot_results` 会更新原评测文件或图表，日常验证使用上面的离线命令。

在 **48 条冻结双语评测样本 × 2 轮独立运行**（匹配模型 `deepseek-flash` / DeepSeek v4.1 Flash）下，原版评测记录如下。

| 指标 | Prompt-Only (Baseline) | **Typed + Trace (Ours)** |
| --- | :---: | :---: |
| 预拦截模型自检率 (LLM Self-Validity) | 90.6% ± 1.5% | **100.0% ± 0.0%** |
| 非法指令自拒绝率 (Invalid Self-Rejection) | 43.8% ± 8.8% | **100.0% ± 0.0%** |
| 控制变量隔离率 (Controlled-Var Isolation) | 98.8% ± 1.8% | **100.0% ± 0.0%** |
| 1% 对比差值引用率 (Diff Citation @1%) | 43.8% ± 8.8% | **100.0% ± 0.0%** |
| 跨星球迁移准确率 (Transfer @1%) | 93.8% ± 8.8% | **100.0% ± 0.0%** |
| 射程 / 高度误差 (Range / Height MAPE) | 0.01% / 0.02% | **0.00% / 0.00%** |

完整日志见 `eval/results/eval_report.json` 与 `eval/results/eval_report.md`，课程研究报告（NeurIPS 格式）见 `report/neurips_2024.pdf`（源码：`report/neurips_2024.tex`）。

## 物理假设与参考

- 在三维场景中显示竖直平面内的质点运动。等高起落，初速度大于 0 且不超过 200 m/s，发射角 0° 至 90°。地球、月球、火星的重力加速度依次为 9.81、1.62、3.71 m/s²。月球无空气。顺风为正，逆风为负，风速范围为 −40 至 40 m/s。
- 以相对风速计算二次阻力。根据 [NASA 的阻力方程](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/)，这里采用 $a_D=-k\lVert v-w\rVert(v-w)$，$k=\rho C_D A/(2m)$。密度与阻力系数取常数。六种物体是教学用等效球，参数见 `backend/inquiry/materials.py`。模型未做实物标定，忽略升力、形变和反弹。三维外观经放大，画面中的矢量只表示方向。
- 用 RK4 积分，常规步长为 0.01 s，强阻力时限制每步的相对速度变化。逆向打靶用仿真重新验证数值解。接力会把局部位移换算为场地坐标，越障碰撞在采样点之间定位。
- 交互设计参考了 [PhET 抛体实验](https://github.com/phetsims/projectile-motion/blob/main/doc/model.md) 的物体参数与力矢量、[Tracker](https://opensourcephysics.github.io/tracker-website/help/plotview.html) 的轨迹和图表联动，以及 [Data Formulator 2](https://www.microsoft.com/en-us/research/publication/data-formulator-2-iteratively-creating-rich-visualizations-with-ai/) 的语言与图形混合操作和历史复用。物体模型、纹理及地景由本项目代码生成。保留了可选的 `web_demo/assets/moon.glb` 和 `mars.glb` 场景资源加载入口。
