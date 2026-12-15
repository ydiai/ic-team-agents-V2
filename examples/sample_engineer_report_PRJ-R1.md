<!-- 手寫範例：展示報告長相與細節程度；真實運作時由 Claude 產生 -->
# 🛠️ 工程師 EOD 回報 — PRJ-R1 · 劉雅婷 (Tina Liu) — 2026-12-15（週二）
**RFIC Design Engineer（4 年）**｜NR-TRX-N77 — Sub-6GHz 5G NR 收發機（n77/n78: 3.3–4.2GHz）RX Front-end + Fractional-N PLL + TX

> 數字來源圖例：🧪 = 本次真的執行了 ngspice / Python（可信、可重現；ngspice 為無 PDK 的 behavioral sanity check）｜🎭 = 工程師角色扮演的合理推估（模擬 Spectre/PrimeTime/Calibre 等結果，**非真實 EDA 輸出**）｜📎 = kickoff 基準值

## 摘要
R-502：把 VCO tank 電感改為 EMX 重新擷取後的 4-turn 版本並調整 varactor/cap-bank 比例，LO=3.7GHz 的 PN@1MHz 從 -117.4 改善到 -119.3 dBc/Hz（TT/25C，PSS/PNOISE），已達 -119 spec，但 VCO FoM 只有 181.7（spec 183）且 KVCO 變異仍 17%。Tuning range 25.1%→25.8%，仍差 0.2%。R-503 因 R-502 的 KVCO 變動需重算 loop filter，今天只做完線性模型 sanity。Blocker：EMX license 排隊 3 小時，影響 R-505 重跑。

**工時**：design 4.5h｜sim_wait 2.5h｜debug 2.0h｜meeting 1.0h｜doc 0.5h｜合計 10.5h

## 進度總覽
| Task | 狀態 | 進度（今日） | 到期 |
|---|---|---|---|
| R-502 VCO（6.6–8.4GHz，÷2 → LO 3.3–4.2GHz）：相位雜訊 / 調頻範圍 / KVCO / FoM | in_progress → **in_progress** | 45.0% → **53.0%**（回報 53%） | 2027-01-08 |
| R-503 Fractional-N ΔΣ PLL（ref 38.4MHz，MASH 1-1-1）：jitter / spur / lock time | in_progress → **in_progress** | 35.0% → **37.0%**（回報 37%） | 2027-01-15 |

---
## R-502 VCO（6.6–8.4GHz，÷2 → LO 3.3–4.2GHz）：相位雜訊 / 調頻範圍 / KVCO / FoM
### 工作紀錄
| 時間 | 工具 | 動作 | 細節 |
|---|---|---|---|
| 09:10 | Confluence/Jira | 讀主管回饋 | 回應 Q1：PN 條件標明 LO=3.7GHz(÷2 後)、PSS harms=10、TT/25C；Q2：Tuning range 需含 SS/125C |
| 09:40 | EMX | 重新擷取 VCO tank 電感 L1 | emx -e 3 -t 5 -v 1 --3d=* --sweep 1G 12G --sweep-step 100M vco_tank.gds VCO_TANK PDK_stack.proc → L1_4t.s2p；Q@7.5GHz 由 16.5 → 17.3 |
| 10:30 | Spectre RF | PSS/PNOISE TT/25C | bsub -q rf -n 16 spectre +aps +mt=16 vco_pss.scs；pss fund=7.4G harms=10 errpreset=conservative；pnoise start=1k stop=100M |
| 13:20 | python_calc | FoM 核對 | VCO 輸出 PN = LO PN + 6 dB = -113.3 dBc/Hz @7.4GHz；P=8.8mA×0.9V=7.92mW → FoM=181.7 |
| 15:00 | ADE-XL | SS/125C tuning range sweep | cap-bank code 0~31 × Vtune 0.1~0.8V；最低頻 6.61GHz、最高頻 8.37GHz（SS/125C）→ range 23.5% |
| 17:10 | LSF | SS/125C PN 工作排隊 | license 排隊 (lmstat: Virtuoso_Multi_mode 0 free)，明天 09:00 前才會跑完 |

### 分析 / Root cause
- PN 改善 1.9 dB 主要來自 tank Q 上升（16.5→17.3）；Leeson 估計 ΔPN≈20log(17.3/16.5)=0.4 dB，不足以解釋 1.9 dB，其餘來自 tail current noise 下降（把 tail 電阻 degeneration 加大，gm 噪聲轉換降低）→ 需用 PNOISE contributor summary 驗證。
- FoM 未達 183 的主因是功耗：8.8mA；若把 Idc 提高到 9.0mA，PN 可再改善約 0.2 dB，但 VCO_Idc spec 上限 9.0mA 已無空間 → FoM 要靠 Q 再往上，或接受 spec 微調（需與主管/系統討論）。
- SS/125C tuning range 23.5%，比 TT 低 1.6 個百分點，因為 varactor 與 MoM cap 的 corner 偏移；cap-bank LSB 需要多 1 bit 或調大 overlap。

### 設計變更
| Block | 變更 | 原因 | 預期影響 |
|---|---|---|---|
| VCO tank | L1 由 3.5 turn 改 4 turn（0.62nH→0.68nH），cap-bank 總量減少 6% | 提升 Q 並維持 7.4GHz 中心頻 | PN -1.9dB；面積 +3%；與 LNA 距離縮小，隔離度需重驗（R-505） |
| VCO tail | tail MOS 加 source degeneration 120Ω | 降低 tail noise upconversion | Vdd headroom -40mV，起振餘裕下降，需 startup 模擬 |

### 今日量測 / 結果
| 指標 | 值 | 條件 | 來源 | Run ID / Log |
|---|---|---|---|---|
| PN_1MHz_LO3p7G | **-119.3 dBc/Hz** | LO=3.7GHz (÷2), PSS/PNOISE harms=10, TT/25C, post-layout RC+EMX L1 | 🎭 roleplay | run_20261215_r502_pnoise_tt25 /proj/prj_r1/rf/vco/run_20261215_r502_pnoise_tt25/pnoise.out |
| Tuning_range | **25.8 %** | TT/25C, code 0~31 | 🎭 roleplay | run_20261215_r502_tune_tt25 /proj/prj_r1/rf/vco/run_20261215_r502_tune_tt25/tune.out |
| VCO_FoM | **181.7 dBc/Hz** | f0=7.4GHz, Δf=1MHz, P=7.92mW | 🧪 calc |   |

### Spec 對照（套用今日結果後）
| 狀態 | Spec | 目標 | 目前值 | 來源 | 條件 |
|---|---|---|---|---|---|
| ✅ | PN_1MHz_LO3p7G | <= -119 dBc/Hz | -119.3 dBc/Hz | 🎭 2026-12-15 | ÷2 後 LO=3.7GHz, PSS/PNOISE, TT/25C |
| ❌ | Tuning_range | >= 26 % | 25.8 % | 🎭 2026-12-15 | 6.6~8.4GHz + margin, 全 corner |
| ❌ | KVCO_variation | <= 15 % | 17 % | 📎 2026-12-10 | ±, 整段頻率 |
| ❌ | VCO_FoM | >= 183 dBc/Hz | 181.7 dBc/Hz | 🧪 2026-12-15 | VCO 核心 @1MHz |
| ✅ | VCO_Idc | <= 9.0 mA | 8.8 mA | 📎 2026-12-10 | VDD=0.9V |

**📄 vco_pss.scs** — PSS/PNOISE 設定（節錄）
```spice
simulator lang=spectre
global 0
include "vco_post_layout.scs"
section tt_25 { }
PSS  pss fund=7.4G harms=10 errpreset=conservative tstab=20n \
     maxacfreq=100G saveinit=yes
PN   pnoise (vout_p vout_n) start=1k stop=100M dec=20 \
     maxsideband=10 noisetype=sampled \
     oprobe=vtune_src iprobe=none
save vout_p vout_n vtune
```
---
## R-503 Fractional-N ΔΣ PLL（ref 38.4MHz，MASH 1-1-1）：jitter / spur / lock time
### 工作紀錄
| 時間 | 工具 | 動作 | 細節 |
|---|---|---|---|
| 11:30 | python_calc | loop filter 重算 | KVCO 平均 1.2GHz/V、變異 ±17%；Icp=400µA, N=96.4 (7.4G/76.8M)；PM 58°→52°（KVCO +17% corner） |
| 16:00 | Spectre RF | PLL 線性相位域模型 | MATLAB/Simulink PLL noise model：in-band floor -110 dBc/Hz、VCO 在 600kHz 交叉；integrated jitter 10k~100M = 101 fs |

### 分析 / Root cause
- PM 在 KVCO +17% 時掉到 52°，低於 55° spec → 需降低 Icp 或移動 zero；R-502 的 KVCO 變異是上游根因。

### 今日量測 / 結果
| 指標 | 值 | 條件 | 來源 | Run ID / Log |
|---|---|---|---|---|
| Jitter_rms_10k_100M | **101 fs** | LO=3.7GHz, phase-domain model, TT/25C | 🎭 roleplay | run_20261215_r503_pllmodel /proj/prj_r1/rf/pll/run_20261215_r503_pllmodel/jitter.txt |

### Spec 對照（套用今日結果後）
| 狀態 | Spec | 目標 | 目前值 | 來源 | 條件 |
|---|---|---|---|---|---|
| ❌ | Jitter_rms_10k_100M | <= 90 fs | 101 fs | 🎭 2026-12-15 | 整合 10kHz~100MHz, LO=3.7GHz |
| ❌ | Frac_spur_inband | <= -58 dBc | -55 dBc | 📎 2026-12-11 | ≤1MHz offset |
| ✅ | Lock_time | <= 25 us | 21 us | 📎 2026-12-11 | 跳頻 ±200MHz → 頻差<1kHz |
| ✅ | PLL_PM | >= 55 deg | 58 deg | 📎 2026-12-11 | loop BW≈600kHz |
---
## 🚧 Blockers
| 問題 | 影響 | 需要誰 | Workaround | 需要時間 |
|---|---|---|---|---|
| EMX / Virtuoso Multi-mode license 排隊 3 小時 | R-505 耦合重跑與 R-502 SS/125C PN 延後到明天 | CAD（license 調度） | 把 SS/125C 縮成 5 個 cap-bank code 取樣先跑 | 明天 09:00 |

## 需要主管決策
- VCO FoM 183 目標是否可接受 182？若不可，需要 Idc 預算由 9.0 mA 放寬到 9.5 mA

## 風險
- PLL jitter 101 fs 仍高於 90 fs spec，主因 VCO 在 600kHz 以上的噪聲；若 R-502 無法再降 1 dB，需要提高 loop BW（但 spur 惡化）

## 工具鏈 / 環境問題
- EMX license peak 時段不足；Spectre RF multi-mode 同時只有 4 個 license

## 對主管的請求
- 幫忙跟 CAD 要明天 8:30~12:00 的 EMX license reservation

## ETA 信心
| Task | Due | 信心 | 說明 |
|---|---|---|---|
| R-502 | 2027-01-08 | 65% | PN 已達標，但 FoM/KVCO/Tuning range 仍 3 項未達 |
| R-503 | 2027-01-15 | 50% | 依賴 R-502 的 KVCO 與 PN；jitter 目前 101fs vs 90fs |

## 明日計畫
- **R-502**：09:00 取 SS/125C PN 結果；PNOISE contributor summary 驗證 tail noise 下降；cap-bank 增 1 bit 評估
- **R-503**：重算 loop filter（KVCO ±17%），目標 PM≥55° 且 jitter≤95fs
