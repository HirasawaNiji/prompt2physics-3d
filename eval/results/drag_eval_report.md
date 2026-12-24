# Aerodynamic Drag & Wind Grounding Evaluation (16 Non-Analytic Cases)

Model: `deepseek-v4.1-flash-1017`

| Metric | Prompt-Only Estimator | Adaptive-RK4 Grounded (Ours) |
| --- | :---: | :---: |
| Joint Range+Height (@1%) | 0.0% | 100.0% |
| Joint Range+Height (@5%) | 18.8% | 100.0% |
| Joint Range+Height (@20%) | 31.2% | 100.0% |
| Range MAPE / Median (%) | 357.51% / 20.42% | 0.0045% |
| Height MAPE / Median (%) | 154.61% / 13.91% | 0.0000% |
| Flight Time MAPE (%) | 52.49% | 0.0000% |
| Direction / Sign Accuracy | 100.0% | 100.0% |

## Per-Case Details

| Case | Category | k (m^-1) | RK4 R (m) | LLM R (m) | R Err (%) | RK4 H (m) | LLM H (m) | H Err (%) |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| drag_01 | still_air | 1.539 | 1.548 | 2.5 | 61.5 | 0.840 | 1.2 | 42.86 |
| drag_02 | still_air | 0.134 | 9.856 | 8.0 | 18.83 | 3.959 | 3.0 | 24.22 |
| drag_03 | still_air | 0.006188 | 80.893 | 95.0 | 17.44 | 20.286 | 22.0 | 8.45 |
| drag_04 | still_air | 0.002261 | 38.064 | 39.5 | 3.77 | 9.819 | 9.8 | 0.19 |
| wind_01 | wind | 0.01 | 22.028 | 18.0 | 18.29 | 8.278 | 6.0 | 27.52 |
| wind_02 | wind | 0.01 | 37.588 | 45.0 | 19.72 | 9.215 | 11.0 | 19.37 |
| wind_03 | wind | 1.539 | -6.023 | -1.5 | 75.1 | 0.614 | 1.2 | 95.44 |
| wind_04 | wind | 0.02235 | 4.246 | 18.0 | 323.93 | 10.515 | 10.5 | 0.14 |
| cf_01 | counterfactual | 0.00077 | 39.801 | 40.8 | 2.51 | 10.062 | 10.2 | 1.37 |
| cf_02 | counterfactual | 4.522 | 0.622 | 1.2 | 92.93 | 0.368 | 0.35 | 4.89 |
| cf_03 | counterfactual | 0.002495 | 53.928 | 55.0 | 1.99 | 14.794 | 15.0 | 1.39 |
| cf_04 | counterfactual | 5.131 | 0.392 | 19.9 | 4976.53 | 0.383 | 8.6 | 2145.43 |
| atm_01 | atmosphere_high_v | 0.02309 | 41.740 | 20.0 | 52.08 | 14.829 | 5.5 | 62.91 |
| atm_02 | atmosphere_high_v | 3.4e-05 | 227.577 | 300.0 | 31.82 | 39.837 | 40.0 | 0.41 |
| atm_03 | atmosphere_high_v | 0.01 | 146.307 | 150.0 | 2.52 | 41.778 | 55.0 | 31.65 |
| atm_04 | atmosphere_high_v | 0.006188 | 78.431 | 95.0 | 21.13 | 22.323 | 24.0 | 7.51 |
