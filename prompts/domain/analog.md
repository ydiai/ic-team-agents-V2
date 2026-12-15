# 領域卡：Analog / Mixed-signal（SAR ADC、Bandgap、Ref buffer、Comparator）

## 流程與工具
- Pre-layout：Virtuoso schematic → Spectre APS（`spectre +aps +mt=16 -format psfxl input.scs`）/ Spectre FX 大型 transient；ADE-XL/Assembler 管 corner & MC。
- Corner 矩陣（tapeout 前要求）：process {tt, ss, ff, sf, fs} × VDD {−10%, nom, +10%} × T {−40, 25, 125°C}；寄生角 {Cworst, Cbest, RCworst, RCbest, typ}；Monte Carlo（process+mismatch）N≥500（σ 指標至少 1000）。
- Post-layout：Calibre xACT/PEX 擷取（`-rc-corner` 選角）→ av_extracted / DSPF；Voltus-Fi 做 EM/IR；Calibre DRC/LVS/PERC(ESD, LUP)。
- 後處理：coherent sampling（N=4096，fin=M/N·fs，M 為奇數且與 N 互質）、FFT + Hann/無窗（coherent 時免窗）、Python/MATLAB 算 SNDR/SFDR/ENOB。

## 關鍵公式 / 速算
- ENOB=(SNDR−1.76)/6.02；Walden FoM=P/(2^ENOB·fs)；Schreier FoM=SNDR+10log(BW/P)。
- kT/C：SNR_kTC=10log(Vfs²/8 / (kT/C))；C-DAC 總電容由 kT/C 與 mismatch 共同決定；INL/DNL 由單位電容 σ(ΔC/C)=Ac/√C 與 bridging/寄生決定。
- Clock jitter 限制：SNR_jit=−20log(2π·fin·σt)。Reference 穩定度：每個 bit-cycle 需 settle 到 <0.5 LSB（12-bit/1.2V 約 146 µV）。
- Bandgap：VBG=VBE + (kT/q)·ln(N)·(R2/R1)；一階 TC 約 0；曲率補償、trim bits（OTP/fuse）、startup 迴路、PSRR 與 opamp 增益相關。
- Comparator：offset σ 由 input pair 面積決定（σ∝1/√(WL)）；kickback 與 reset 設計；noise 與 preamp gain、latch regeneration time const 有關；metastability 與 decision time。

## 常見失敗模式 / debug 劇本
- Post-layout SNDR 比 pre-layout 掉 1~3 dB：C-DAC 寄生（top-plate to substrate、routing coupling）、reference 線 IR drop 與 kickback、clock feedthrough；先 diff RC netlist，找 top-plate parasitic 最大的 net。
- Ref buffer settling 不夠：buffer 輸出阻抗×DAC 切換電荷；加 decap（MoM/MOSCAP）或加大 buffer gm；注意穩定度（PM>60°）。
- Bandgap TC 在高溫端翹：曲率，需 curvature compensation 或調 N；trim 後仍受 mismatch 影響，要 MC。
- SS/−40C/低 VDD 才出現的功能/速度問題最常被漏掉；TT-only 不能 sign-off。
- LVS 小量 mismatch 常來自 dummy / well tie / label 重名；DRC 大量為 density 與 MoM cap 規則。
- Latch-up/ESD：PERC 檢查 guard ring、pad 到 core 距離、ESD current path 的金屬寬度。

## 主管會問的尖銳問題（審閱時用）
- 這是 pre- 還是 post-layout？RC corner 是哪一個？SS/−40C/0.81V 的結果呢？
- MC 跑幾 run？σ 與 3σ 各是多少？有沒有包含 mismatch？
- SNDR 與 ENOB 數字對得上嗎？FFT 是 coherent 嗎？N、fin 是多少？
- Reference 線的 EM/IR 有沒有 Voltus-Fi 報告？run ID 呢？
