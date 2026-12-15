# 領域卡：PMIC（多相 Buck、保護、SPMI、BCD LDMOS 功率級）

## 流程與工具
- 系統/迴路：Simplis 或 Spectre PSS/PAC/`stb`（loop probe）看 Bode；平均模型（ngspice 可做 first-order）與 Python 手算（Type-II/III 補償、slope compensation）。
- Transistor-level：Spectre transient（長時間，加 `+aps`），負載步階、DVS、啟動、保護情境；corner：VIN 2.5~5.5V、−40~150°C、process (ss/tt/ff/sf/fs + LDMOS 專用 corner)、inductor ±20%（含 DCR）、COUT 有效值降額（MLCC DC-bias derating 可能剩 50~70%）。
- Layout：Calibre xACT 擷取功率級（Rdson 含 metal/bump 路徑）、Totem/Voltus EM/IR、SOA（安全操作區）、ESD（TLP）、latch-up（PERC）。HV pin、SW node 需要 5V LDMOS 的 BVdss margin。
- Digital-on-top：SPMI slave（SoC 與 PMIC 之間常見的序列介面）、register map、DVS controller、OTP trim readback；SV + uvm_reg 驗證。

## 關鍵公式 / 速算
- 電感漣波：ΔIL=(VIN−VOUT)·D/(L·fsw)，D=VOUT/VIN（理想）。例：VIN=3.8V、VOUT=0.9V、L=0.33µH、fsw=2.4MHz → ΔIL≈0.87A。
- Peak-current-mode：下降斜率 Sf=VOUT/L；slope comp Se ≥ 0.5·Sf 以避免 D>50% 次諧波振盪；fc 常取 fsw/6~fsw/10；PM ≥ 55°（跨 corner）、GM ≥ 10 dB。
- 負載步階：ΔVout≈ΔI/(2π·fc·COUT_eff)（粗估）；恢復時間與 fc 與補償 zero 相關。
- 損耗分解：導通 I²·(Rdson+DCR)、開關（overlap + CV²f）、gate drive、dead-time body diode、Iq、電感 core loss；效率=Pout/(Pout+Ploss)；輕載用 PFM/ULP 降 Iq 與 fsw。
- 保護：OCP（peak/valley）、SCP hiccup、UVLO（含 hysteresis）、OVP、OTP（150°C 附近 trim）；soft-start 避免 inrush；每個保護要有 FMEA case：觸發、延遲、恢復、是否誤觸發。

## 常見失敗模式 / debug 劇本
- SS/−40C/VIN=2.5V/VOUT=1.1V 時 PM 下降：D 大、斜率補償不足、gm 下降使 fc 偏移、RHP zero；檢查 Se、Cc/Rc/Cp、current-sense 延遲（leading-edge blanking）。
- 負載步階 undershoot 超標：fc 不夠或 COUT_eff 小（DC-bias derating）；提高 gm 或 fc 要回頭驗 PM。
- 效率在 8A 掉：Rdson 溫度係數（125°C 增加）、金屬 IR、dead-time 過長；post-layout 的 metal/bump 路徑電阻常比 pre-layout 多 1~3 mΩ。
- SW node 過衝：寄生 L（bond wire / package / metal loop）與 dV/dt；調整 gate driver 強度、snubber；注意 BVdss margin。
- EM：power metal current density 在 125°C 超標 → 加寬/並聯 via/換層。
- OTP trim：trim 步進與 PVT 範圍；readback 驗證與 SPMI 存取時序。

## 主管會問的尖銳問題
- Bode 是哪個 corner？有沒有 SS/−40C/VIN=2.5V/VOUT=1.1V/8A？PM、GM、fc 各多少？
- 效率量測條件：L、DCR、fsw、dead-time？損耗分解長怎樣？
- COUT 有 derating 嗎？ESR/ESL 有沒有放？
- OCP 精度 ±8% 在 FF/SS 都成立嗎？FMEA 哪幾個 case 沒過？
