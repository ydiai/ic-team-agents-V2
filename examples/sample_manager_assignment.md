<!-- 手寫範例（節錄 PRJ-P1） -->
# ☀️ 晨間派工 — 2026-12-15（週二）
**主管：林建宏 (Jason Lin)**　資深經理，設計處（Analog / Digital / PMIC / ASIC / RF 專案群）

> 數字來源圖例：🧪 = 本次真的執行了 ngspice / Python（可信、可重現；ngspice 為無 PDK 的 behavioral sanity check）｜🎭 = 工程師角色扮演的合理推估（模擬 Spectre/PrimeTime/Calibre 等結果，**非真實 EDA 輸出**）｜📎 = kickoff 基準值

## 晨會開場
今天重點兩件：一是 PRJ-S1 距 tape-out 只剩 21 個上班日，程式帳餘裕 -2.5 人天（紅燈），MCMM setup WNS -14ps 與 ECO 還剩 3 輪不能再拖，我會去跟 PD 借 1 位 ECO 支援；二是 PRJ-P1 的 PM 在 SS/-40C 只有 49°，跨 PVT 沒 sign-off 前不要談 transient 優化。License 部分 Virtuoso/EMX 週二下午常滿，大 job 請排在 12:00 前或 19:00 後。

**跨專案注意事項**
- 週三 14:00 跨部門 sync 前，各專案請把 blockers 更新到 Jira

---
## 🟡 PRJ-P1 · PMIC-BUCK2P — SoC 核心電源 2-phase 8A Buck（VOUT 0.5~1.1V DVS，SPMI 介面）
**工程師**：陳冠宇 (Eric Chen)（PMIC Design Engineer（電源管理，7 年））｜**製程**：TSMC BCD 0.13um（5V LDMOS，OTP trim）｜**階段**：Post-layout 閉迴路驗證 / 保護機制 FMEA
**里程碑倒數（上班日）**：Post-layout loop & transient signoff **T-21**（2027-01-15）｜Layout freeze（EM/ESD/SOA signoff） **T-26**（2027-01-22）｜Tape-out（過年前交版） **T-34**（2027-02-03）
**程式計算排程**：整體進度 50.2%｜清單內剩餘 19.9 + 清單外 28.1 人天 / 容量 51.0 人天 → 餘裕 **+3.0** 人天（系統燈號 🟡）
**主管判斷燈號**：🟡 程式餘裕 +3 人天但 P-301 PM 49° 未達 55°，是 critical path；陳冠宇習慣只貼單一 corner 的 Bode。

### 對昨日回報的回饋
Bode 只給 TT/25C 的 PM 61°。我要的是 SS/-40C/VIN=2.5V/VOUT=1.1V/8A，目前最後一次紀錄 49°。請補 fc 與 slope comp 比例，並貼 run ID。

### P0 · P-301 Peak-current-mode 迴路：compensation + slope comp，跨 PVT 穩定度
- **今日目標**：把 SS/-40C/VIN=2.5V 的 PM 拉到 ≥55°，並確認 D>50% 無次諧波振盪
- **目前**：進度 58%｜剩餘 3.78 人天｜due 2026-12-26
- **驗收標準**：
  - Phase margin ≥55° 且 GM ≥10 dB @ SS/-40C/VIN=2.5V/VOUT=1.1V/8A
  - fc 落在 300~450kHz
  - FF/150C/VIN=5.5V 同步貼結果
  - 貼 Bode 圖路徑與 run ID：run_YYYYMMDD_p301_*
- **技術指引**：
  - 先確認 Se ≥ 0.5·Sf：Sf=VOUT/L，L=0.33µH、VOUT=1.1V → Sf≈3.3A/µs；slope comp 至少 1.65A/µs 等效
  - Spectre stb 要用 loop probe 在 comp 節點；PSS+PAC 與 averaged model 兩種結果差 >5° 要查 sampling delay 與 leading-edge blanking
  - RHP zero 在高 D 條件下往下移：試 Cc 縮小 20% 並把 Rc 往上調，觀察 PM/fc 的 trade-off
- **交付物**：
  - Bode csv + png：/proj/prj_p1/loop/run_YYYYMMDD_p301_ss_m40/
  - Confluence 頁面：loop margin 表（5 個 corner）
- **EOD checkpoint**：18:00 前貼 corner 表（至少 SS/-40C、TT/25C、FF/150C）
- **支援**：Layout：current-sense 路徑寄生已更新？找 layout lead 確認版本
- **若 slip**：P-302 負載步階優化被卡住；2027-01-15 post-layout loop signoff 風險升高

<details><summary>Spec 現況（程式判定）</summary>

| 狀態 | Spec | 目標 | 目前值 | 來源 | 條件 |
|---|---|---|---|---|---|
| ❌ | Phase_margin_worst | >= 55 deg | 49 deg | 📎 2026-12-12 | SS/-40C/VIN=2.5V/VOUT=1.1V/8A, fsw=2.4MHz |
| ✅ | Gain_margin_worst | >= 10 dB | 12.4 dB | 📎 2026-12-12 | 同上 |
| ✅ | Crossover_fc | 300 ~ 450 kHz | 372 kHz | 📎 2026-12-12 | fsw/8~fsw/5.3 |
| ✅ | Subharmonic_oscillation | <= 0 count | 0 count | 📎 2026-12-12 | D>50% 條件 (VIN=2.5V,VOUT=1.1V...) |

</details>

### 今日會議
| 時間 | 會議 | 與會 | 議程 |
|---|---|---|---|
| 14:00 | P-301 loop margin triage | 陳冠宇、林建宏 | 看 Bode、決定 Cc/Rc 調整方向 |

### 主管自己要處理
- 跟 CAD 要 Spectre 長 transient license 配額，避免 PSS 被擠掉

