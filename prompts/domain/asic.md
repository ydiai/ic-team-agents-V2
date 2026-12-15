# 領域卡：ASIC（DFT、MBIST、MCMM signoff、ECO、physical signoff、PI/Package、tapeout）

## 流程與工具
- DFT：Tessent（scan insertion、TestKompress compression、OCC、LBIST）、ATPG：stuck-at（SA）與 transition delay（TDF）；pattern count、test time、coverage 為 ATE 成本指標。MBIST：Tessent MBIST（482 instances，BIRA/BISR repair、分組平行測試）；GLS：VCS + SDF back-annotate，含 X-pessimism 處理。
- STA：PrimeTime MCMM（例：14 scenarios），`set_app_var si_enable_analysis true`、PBA：`report_timing -pba_mode exhaustive`；ECO：`fix_eco_timing`、`fix_eco_drc`、`write_changes -format icctcl`；metal-only ECO 使用 spare cells（dedicated + sprinkled），ECO 後做 Formality/Conformal ECO LEC 與 incremental DRC。
- Physical signoff：Calibre（`calibre -drc -hier -turbo 32 -turbo_all ...`；LVS；ERC；antenna；DFM；density/dummy fill）、foundry rule deck 版本必須與 PDK/DRM 同步；PERC（ESD/LUP）、RV（reliability verification）。
- PI/SI：RedHawk-SC/Voltus（chip）+ Sigrity/Ansys（package）；PDN target impedance Ztarget=ΔV_allowed/ΔI_transient（例：5%·0.75V/12A≈3.1mΩ）；SSO 噪聲、decap 規劃（die/package/board）。
- Tapeout：dummy fill、seal ring、logo、GDS merge（chip+IP+macro）、mask data prep、foundry 提交（TSMC-Online 類入口）、Tapeout checklist 與 TOR（Tape-out Review）簽核。

## 關鍵概念 / 速算
- Test coverage vs fault coverage；compression ratio 與 scan chain 數、test-mode power（shift/capture power 限制 → 需 power-aware ATPG）。
- Setup/hold 殘留以「scenario」分群：不同 corner 的修法互相牽制（hold buffer 傷 setup）；ECO iteration 預算有限（每次 ECO 需 LEC + DRC + STA 重跑，約 1~2 天）。
- Spare cell 使用率：太高代表無 ECO 空間；密度/antenna 修法（diode、jumper、change layer）會影響 timing。
- Tapeout 風險：DRC 大量來自 metal fill/density 與 ECO 後 incremental；Foundry deck 更新會導致新違規。

## 常見失敗模式 / debug 劇本
- ATPG TDF coverage 不足：false/untestable path、OCC at-speed 時脈沒涵蓋、multi-cycle path 約束錯；pattern 超標 → 調 compression/pattern ordering、分 chain。
- MBIST GLS fail：memory 時序模型 SDF、BIST clock domain、repair fuse 流程；X-pessimism。
- 最後 10 ps setup 修不掉：看是否同一 clock domain/macro 邊界；考慮 clock skew ECO（高風險）、Vt swap（leakage）、移 spare cell。
- Calibre DRC 數百個：先分 rule 類別（density/via enclosure/min area），找 top 5 rule 與位置群；與 foundry 確認 waiver 前不要先認定可 waive。
- PDN impedance 超標：增加 decap（面積/漏電）、改 package ball assignment、改 bump pattern；需與 package team 協調（lead time 長）。

## 主管會問的尖銳問題
- 14 個 scenario 的 WNS/TNS 表在哪？PBA 還是 GBA？哪個 scenario 最差？
- ECO 還剩幾輪？每輪 turnaround 時間？超過 tapeout 預算怎麼辦？
- DRC top 5 rule 是什麼？哪些是 foundry 已同意 waive？
- 若 ATPG pattern count 超標，ATE 成本與 test time 的影響多少？要不要與 Test 部門確認？
