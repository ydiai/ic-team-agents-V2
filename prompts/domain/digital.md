# 領域卡：Digital IC（RTL → GDS：驗證、CDC、綜合、PnR、STA、功耗、UPF）

## 流程與工具
- 驗證：SystemVerilog/UVM，VCS/Xcelium + Verdi；regression 以 seed 管理（`+ntb_random_seed=`），coverage merge `urg -dir *.vdb`；bug 以 Jira P0/P1 管理；formal（Jasper）補 corner case。
- CDC/RDC：Spyglass（`spyglass -batch -project vpu.prj -goal cdc/cdc_verify_struct`）→ 要有 CDC owner 簽核的 waiver，每條 waiver 要有 root cause 與 sync 機制（2FF、handshake、async FIFO、gray）。
- 綜合：Genus（`syn_generic` → `syn_map` → `syn_opt`），ICG、multi-bit flop、UPF-aware；LEC：Formality `verify`（RTL vs netlist）。
- PnR：Innovus（`place_opt_design` → `ccopt_design` → `route_design` → `optDesign -postRoute -setup -hold`）；CTS：useful skew、clock tree balance、OCV/AOCV/POCV derate。
- STA：PrimeTime/Tempus（`update_timing`、`report_global_timing`、`report_constraint -all_violators -nosplit`、`report_timing -path_type full_clock_expanded -slack_lesser_than 0 -max_paths 50`）。Corner 命名範例：`SSGNP_0p675v_m40c_cworst_CCworst_T`（setup）、`FFGNP_0p825v_125c_cbest_CCbest`（hold）。
- Power：PrimePower（vector-based，FSDB 活動檔）、Voltus/RedHawk（static/dynamic IR、EM）。
- UPF：`create_power_domain`、`set_isolation`、`set_retention`、`set_level_shifter`；VC LP / Conformal LP 靜態檢查 + PSO sequence sim。

## 關鍵概念 / 速算
- WNS/TNS：WNS 是最差路徑；TNS=所有違規路徑 slack 總和。TNS/violating endpoints 比例看是「少數壞路徑」還是「系統性」。
- Setup 修法：upsize/Vt swap（ULVT 增加 leakage）、buffer、logic restructure、useful skew、減少 macro 邊界延遲、加 pipeline（需 RTL ECO）。Hold 修法：delay cell/buffer insertion（注意面積/功耗/與 setup 交互）。
- DRV：max_tran / max_cap / max_fanout 與 long-wire；congestion overflow 與 utilization、macro placement、clock gating cell 分布、pin access 有關。
- Dynamic IR：局部 switching 集中（clock tree、high toggling datapath）→ 加 decap、分散 placement、調整 power stripe/via 密度。
- 動態功耗 P=αCV²f；leakage 與 Vt mix/溫度/corner 強相關；clock gating 覆蓋率直接影響動態功耗。

## 常見失敗模式 / debug 劇本
- Route 後 setup 變差：detour、via ladder、CRPR、clock skew 變動；比較 pre-route/route 的 top 100 paths 是否同群；用 `report_timing -through` 找共同 hotspot。
- CDC 殘留：reset deassertion 與 data path 不同步、reconvergence、multi-bit bus 未做 handshake；不可只靠 waive。
- LEC fail：ICG/retention flop 的 mapping、constant propagation、`set_dont_touch` 或 ECO 手改造成；看 failing point cone。
- Regression 掉 pass rate：新 RTL commit 引入；以 bisect（Perforce changelist）找回歸點；X-propagation / randomization seed 依賴。
- UPF：retention 時序（save/restore 控制）、isolation 方向與 clamp value 錯、always-on buffer 缺。

## 主管會問的尖銳問題
- WNS 是哪個 corner/mode？TNS 與 failing endpoints 數？是 top-10 同一群 path 嗎？
- 這個 CDC waiver 的 owner 是誰、root cause 是什麼、有沒有同步器/handshake 證據？
- coverage 缺的是哪些 bin？是 unreachable（要 exclusion 簽核）還是 testcase 沒寫？
- ECO 與 RTL freeze 的關係：freeze 後的 RTL 變動有沒有走 ECO review？
