# Prompt2Physics-3D: 用语言控制的 3D 物理实验（NLP 课程项目）

本项目研究如何让学习者通过自然语言控制 3D 抛体物理实验，并对比两种范式：
1. **仅提示词基线（Prompt-only）**：大模型直接解读请求并凭自身知识估算结果与解释。
2. **类型化命令 + 轨迹接地（Typed Command + Trace-Grounded）**：大模型输出严格 Pydantic Schema 命令，经 RK4 物理仿真器执行后，再基于真实轨迹摘要生成教学解释。

## 目录结构

- `backend/`：FastAPI 服务、RK4 物理仿真引擎（`physics.py`）、Pydantic Schema（`schemas.py`）及双模型实现（`models/`）。
- `web_demo/`：Three.js 3D 交互前端（支持同屏对比上一轮轨迹与 NASA 迁移场景）。
- `eval/`：改写评估集（`paraphrases.jsonl`）与自动化评测脚本（`run_eval.py`）。
- `tests/`：物理引擎单元测试。

## 快速启动

1. 克隆仓库并进入项目目录：
   ```bash
   git clone https://github.com/HirasawaNiji/prompt2physics-3d.git
   cd prompt2physics-3d
   ```
2. 安装依赖：
   ```bash
   pip install -r requirements.txt
   ```
3. 配置 API 密钥：
   复制根目录的 `.env.example` 为 `.env`（`.env` 已加入 `.gitignore`，不会上传到 GitHub）：
   - **macOS / Linux**：`cp .env.example .env`
   - **Windows (PowerShell)**：`Copy-Item .env.example .env`

   然后编辑 `.env`，按你使用的模型服务填写对应密钥：
   - **使用 Gemini**：填写 `GEMINI_API_KEY=你的密钥`（可选设置 `GEMINI_MODEL=gemini-3.6-flash`）。
   - **使用 DeepSeek**：填写 `DEEPSEEK_API_KEY=你的密钥`（可选设置 `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL`）。
   - 如同时配置了两者，可通过 `LLM_PROVIDER=gemini` 或 `LLM_PROVIDER=deepseek` 显式指定。
4. 运行物理引擎单元测试：
   ```bash
   python -m pytest -q
   ```
5. 启动 Web Demo：
   ```bash
   python -m uvicorn backend.main:app --reload --port 8000
   ```
   浏览器打开 `http://127.0.0.1:8000` 即可体验。
6. 运行自动化对比评测：
   ```bash
   python -m eval.run_eval --runs 2 --workers 6
   ```
7. 重新生成论文图表：
   ```bash
   python -m eval.plot_results
   ```

## 核心实验结论（Headline Results）

在 **48 条冻结双语评测样本 × 2 轮独立运行**（匹配模型 `deepseek-flash` / DeepSeek v4.1 Flash）下，解耦架构相比单步 Prompt-only 基线取得以下核心结果：

| 指标 | Prompt-Only (Baseline) | **Typed + Trace (Ours)** |
| --- | :---: | :---: |
| 预拦截模型自检率 (LLM Self-Validity) | 90.6% ± 1.5% | **100.0% ± 0.0%** |
| 非法指令自拒绝率 (Invalid Self-Rejection) | 43.8% ± 8.8% | **100.0% ± 0.0%** |
| 控制变量隔离率 (Controlled-Var Isolation) | 98.8% ± 1.8% | **100.0% ± 0.0%** |
| 1% 对比差值引用率 (Diff Citation @1%) | 43.8% ± 8.8% | **100.0% ± 0.0%** |
| 跨星球迁移准确率 (Transfer @1%) | 93.8% ± 8.8% | **100.0% ± 0.0%** |
| 射程 / 高度误差 (Range / Height MAPE) | 0.01% / 0.02% | **0.00% / 0.00%** |

完整日志见 `eval/results/eval_report.json` 与 `eval/results/eval_report.md`，课程研究报告（NeurIPS 格式）见 `report/neurips_2024.pdf`（源码：`report/neurips_2024.tex`）。

## 素材来源与课程假设

- **3D 素材来源**：迁移场景（月球 / 火星）支持加载来自 [NASA 3D Resources](https://science.nasa.gov/3d-resources/) 的 `.glb` 模型（将下载的 `.glb` 命名为 `moon.glb` 或 `mars.glb` 放入 `web_demo/assets/` 即可自动加载；若未放置则显示内置程序化航天器占位模型）。
- **物理与课程假设**：
  - 抛体运动在理想无空气阻力、平坦地面条件下进行，采用步长 $\Delta t = 0.01\text{ s}$ 的四阶龙格-库塔（RK4）积分器。
  - 默认重力加速度：地球 $g = 9.81\text{ m/s}^2$，月球 $g = 1.62\text{ m/s}^2$，火星 $g = 3.71\text{ m/s}^2$。
  - 合法参数范围：初速度 $v_0 \in (0, 200]\text{ m/s}$，发射角 $\theta \in [0^\circ, 90^\circ]$。
