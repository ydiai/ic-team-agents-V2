# 領域卡：RFIC（5G NR sub-6GHz 收發機：LNA、VCO、ΔΣ PLL、TX、EM/ESD）

## 流程與工具
- 電路：Virtuoso + Spectre RF（`pss` 設 `harms=10 errpreset=conservative`；`pnoise` 取 phase noise / NF；`qpss` 多音；`hb` 可用）；系統：MATLAB/Simulink 或 Keysight ADS/GoldenGate 做 EVM budget（含 PN、IQ imbalance、DAC 量化、PA AM-AM/AM-PM）。
- EM：EMX/Momentum 對電感/變壓器/長走線/pad 擷取 S-parameters（port 設定、substrate stack、deep n-well/guard ring 模型）；Calibre xACT 擷取非 EM 部分；組合為 post-layout netlist（RC + EM macro-model）。
- Corner：process × VDD ±5~10% × T（−40/25/125°C）；RF 另外看 inductor Q 變異、MoM cap 變異、temperature 對 Gm/NF 的影響。
- Lab 規劃：VNA（S-param）、頻譜儀、相位雜訊分析儀、校正 fixtures；bring-up 計畫與 de-embedding。

## 關鍵公式 / 速算
- NF cascade（Friis）：F=F1+(F2−1)/G1+(F3−1)/(G1G2)…；LNA 的 ESD/bond 損耗直接加進 NF。
- VCO Leeson：L(Δf)=10log[(2FkT/Psig)(1+(f0/(2QΔf))²)]；FoM=−PN+20log(f0/Δf)−10log(P/1mW)。÷2 分頻後 PN 理論改善 6 dB（再加分頻器雜訊）。
- PLL：in-band noise（CP/ref/分頻器/ΔΣ 量化）與 VCO noise 在迴路頻寬附近交叉；integrated jitter σt=√(2∫10^(L(f)/10)df)/(2π·f0)；ΔΣ MASH 1-1-1 量化雜訊 shaping、fractional spur 來自 CP 非線性/mismatch，用 dither、CP offset current、linearization 處理；lock time 與 BW、模式（frequency acquisition）相關。
- EVM budget：EVM_total²=ΣEVM_i²（PN、IQ imbalance、DAC、PA 非線性、LO leakage…，近似功率相加）；IRR 與振幅誤差 ε、相位誤差 φ(rad) 的小誤差近似：IRR≈4/(ε²+φ²)。ACLR 由 IM3/IM5 與 PA driver 壓縮決定。UE 規範對 256QAM 的 EVM 要求約 3.5%（≈ −29 dB），晶片內部 TRX budget 需預留更多餘裕給 PA/FEM。

## 常見失敗模式 / debug 劇本
- LNA NF 與 S11 在高頻端（4.2 GHz）變差：Lg 與 ESD cap 組合造成 match 偏移；post-layout EM 讓 Lg 實際值/Q 變動；調整 match network、縮 ESD cap（會影響 HBM）。
- VCO PN 差 1~2 dB：tank Q 在 EMX 下降、varactor Q、tail current noise、bias 噪聲；band 邊緣的 KVCO 變大導致 AM-PM；需 trade-off 功耗（Idc）。
- Fractional spur：CP mismatch + 低 ref 頻率；offset current 太大又會增加 in-band noise；檢查 MASH dither 與 loop filter 抑制。
- VCO pulling / LNA 耦合：7.4GHz VCO 與 3.7GHz LO/PA 諧波耦合；加強 guard ring、地分割、tank 位置/方向正交；量 S21 隔離度。
- EVM 差：先拆 budget — 先看 PN 積分（in-band vs out-of-band）、IQ mismatch、DAC/BBF 非線性，再看 PA driver 壓縮。
- ESD-RF：ESD 保護 cap 與 HBM/CDM 能力 trade-off；TLP 曲線與 ESD clamp 觸發電壓/導通電阻。

## 主管會問的尖銳問題
- 如果 LNA NF 做不到 2.0 dB，整條 RX 的 sensitivity budget 還撐得住嗎？
- PN 的整合帶寬、jitter 的 f0 是多少？這個 EVM 貢獻在 budget 中佔多少？
- EM 擷取用哪個 substrate stack？有沒有跟 xACT 的 RC 重複計算？
- 這是 TT/27C 還是 SS/125C？LO 頻率是 3.3 / 3.7 / 4.2 哪個？band edge 呢？
