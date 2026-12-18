# Denali 电池待机：免挂起审计和下一轮测试

2026-12-09，目标是修复**持续睡着仍耗电**，不重新调查已验收的独立磁吸拔下/接回边沿。保留 ACWake 与 Gen 30 回退。机主不在机器旁时，只复用已留数据、读取清醒系统状态和审查源代码；不挂起、不拔插、不在线写电源设置、不挂着跟踪等待。

**12 月 16 日更新：** [Gen 52 电池夜与整机验收路线](denali-platform-qualification.md)。带 DP-2 和 SanDisk 时，实体键唤醒前连续实睡 9 小时 54 分钟，BAT1 区间均值约 2.00 W。同一 boot 的[裸机短测](denali-platform-qualification.md#12-月-16-日晚裸机筛查)实睡 39 分 32 秒，BAT1 下降 0.310 Wh，读表窗平均 0.457 W，含约 70 秒清醒。不能据此拆算坞或 U 盘的功耗；机主只在这次仅内屏的条件下确认正常、没看到红闪，外接场景未验。下表是早期 ACWake 栈的证据，不代表当前 GMU 绑定和供电状态。

**12 月 17 日更新：** [USB 主控与直连设备分开回放](denali-usb-standby.md)。Gen 52 两轮均有 HS-PHY 告警，带外设那次另有直连设备复位，两轮都没匹配到根 hub 掉电通知。不能从复位反推 VBUS。[Gen 55 已正常启动，八个 PMIC 温区均可读](denali-kernel-config.md#gen-55-boot-verification)。机主已确认清醒时触屏、键盘、触控板和扬声器正常。下一步是两晚独立裸机测量；下面较早的短测和唤醒策略不作为当前操作指令。

**12 月 18 日更新：** [Gen 55 上口 DP-2 夜](denali-platform-qualification.md#gen-55-外屏电池夜)不带 U 盘，实睡 32,578.053 s，电源键唤醒。BAT1 / Qualcomm 分别下降 16.510 / 16.338 Wh，读表窗约 1.824 / 1.805 W。约 12.41 s 清醒开销不能合理解释差额。高耗电不依赖 U 盘、USB 复位或提前醒；仍缺同代无坞长测，不按两代带坞夜的差值归因。接下来只在机主选定的时间做[裸机夜](denali-platform-qualification.md#gen-55-裸机夜先核对再由机主启动)，保留当前策略。

[两份闭合计数的离线复核](denali-platform-qualification.md#驻留时间和次数能解释多少耗电)：外屏夜的 CXSD、DDR、ADSP 每秒新增次数约为 Gen 52 裸机短测的两倍，AOSD 接近不变。即使加上整窗次数，按固定非负单价也难以解释两次 BAT1 降幅之比。计数含清醒边界，跨代短测的[表计误差](denali-platform-qualification.md#双表的台阶和功率读数)没有校准；不据此更改固件、唤醒或端口策略。

## 已掌握的证据

| 对象 | 观测 | 不能从中推出 |
| --- | --- | --- |
| ACWake 电池夜 | 22:29:23 → 08:27:59，实睡 35,913.638 s，一次 `gpio_keys` 主动醒。恢复首样仍离电；BAT1 36.660 → 10.710 Wh，约 2.60 W。 | 不能归因于 ACWake 或某个外设，不能用后来的充电读数重算。 |
| 固件驻留 | 电池夜 APSS +1 / 689,541,656,771 ticks（19.2 MHz 下约 35,913.628 s），与 OS 实睡相符；DDR 有驻留，**CXSD/AOSD 为零**。S2 是第二个同方向样本。 | 固件后快照较晚且已接电，DDR/ADSP 总数混有清醒时间，不能算睡中事件频率；APSS 短测有一次开放区间补算，已在读回工具标注。 |
| 清醒电量计 | 约 85.5 s 离电，SAM BAT1 报值不动，PMIC 在边沿跳变 0.966 Wh 后立即回跳；两者不能混算。 | 不解释整夜 25.950 Wh；用同一 BAT1 比较，PMIC 仅作诊断。 |
| DP-2 / eDP / NVMe | S3 无丢失：显示回调成功，三条 MDSS 自有路径请求归零。共享节点当时仍有峰值；系统盘所在 PCIe 在两次醒来时重新训练至 Gen4 ×4，源码支持其进入停链分支，且未见 ICC/NVMe 失败。L2 timeout 是另一路 WLAN，随后也重训。内屏猛烈红闪一下单记。 | 不是实际轨电压或固件最终聚合读回。没有证据支持先拔 DP-2、改根盘或为红闪加挂起轮次。 |
| Linux RPMh / ICC | 当前 19 个 X1E ICC provider 与 RPMh 电源域均 `state_synced=1`；GCC/GPUCC 为 0、仍关联 GMU。旧 Next24 曾在最后一次 flush 见 8 个 `apps_rsc` BCM sleep 命令无效且归零。当前 ACWake 的 `--arm-check --rpmh-votes` 返回成功，未挂起、未留下持续跟踪。 | `state_synced` 不是 sleep vote；旧 trace 不是当前内核；无新 TCS 写入可能只是复用缓存；Linux TCS 不是所有固件客户端的仲裁结果。 |
| 音频 / ADSP | 当前 ADSP running，CDSP offline，`APPS_ADSP_PWR_LMTS_GLINK_PORT` 未绑定。旧 `deep` 中 Q6PRM 1/2 主机侧 unvote 成功，仍没有 CXSD/AOSD；当前固件统计不能定位哪类 ADSP 活动。锁定源码 RX/TX 已在 runtime suspend 调用 `pm_clk_suspend()`。 | 通道存在不是 PLD 因果证据；主机 ACK 不证明固件物理撤票，也不覆盖所有 LPASS 客户。禁止发试探性的 QMP/PLD 消息、拔 ADSP 或绕过 FullIO 保护。 |
| 蓝牙串口 / GPU 参考线索 | 本机 `hci0` 对应 `a98000.serial` 下 `serial0-0` / `hci_uart_qca`，清醒 runtime active、未被 rfkill；锁定 GENI 源码的系统挂起路径已执行 `pm_runtime_force_suspend()`（非休眠控制台例外只适用于 console）。锁定 GMU 源码有正确的 `test_and_clear_bit(GMU_STATUS_FW_START)` 方向；旧运行 trace 已见 `a6xx_rpmh_stop()`。 | 清醒 active 不是睡中未释放；不能原样套其他机器的串口/GPU 修复。若新 trace 明确指向其中一个，再单独验证。 |

只读盘点：同 boot `67e68800…`、`7.4.0-rc4-Surface-ACWake`、UEFI `175.449.235`、AC 两路在线、DP-2 保持；前后 suspend success/fail 都是 `3/0`。旧长测/显示服务均停止；各私有回执 SHA-256 重新验证通过。清醒盘点私有路径 `~/.local/state/denali-sleep/acwake-awake-audit.x6b9hM6b/`；预检回执 `acwake-rpmh-check.V7WKuydC/preflight.log`，睡眠和边沿回执见[计划主文](denali-long-sleep-plan.md)。随后完成当前 ACWake 平台边界的 TCS 采样，见下文。

## 12 月 9 日下午意外重启（独立事件）

后续只读审计和[清醒复位取证方案](denali-awake-reset-diagnostics.md)单列，不混进 `deep` 短测。

旧 boot `67e68800…` 最后落盘的日志是 **17:29:31.658** 的 Fcitx 自动保存结束；末尾为普通用户态活动，最后一对 `deep` 仍是昨夜 22:29 → 今早 08:27，下午未见新的挂起入口或正常关机/重启序列。新 boot `9fc676d0…` 仍是相同 ACWake 系统；本次开机约 **17:30**，阶段二日志和 ZFS 挂载完成标为 17:30:04，`wtmp` 标的 **18:34:46** 接近桌面启动，不当作复位时刻。新 boot 记录约 **1 h 4 min 的 initrd**，墙钟在早期日志另有回跳／跳转，不能精确定位断点或断言这段时间全在等 Key。上次系统日志被 journald 标为 `corrupted or uncleanly shut down`；未留 panic、watchdog 触发或严重 NVMe 错误，pstore 为空且无归档。现象支持非正常中断，不证明掉电、watchdog、ZFS 或 ACWake 引起；新 boot 已完成 ZFS 挂载和进入桌面，不可直接等同此前卡在 ZFS 挂载的启动异常。原始回执 `~/.local/state/denali-sleep/dec09-unexpected-reboot.Cv5ynpYr/evidence/`，SHA-256 已核验；后续测试的 boot ID 和计数需重新预检，不再使用上午基线作实时判断。

## 公开对照与取舍

- 同型 Denali OLED 公共档案 [geocausa `0376e25`](https://github.com/geocausa/sp11-suspend-resume-public/blob/0376e25/docs/01-standby-power-cxsd-aosd-pld.md) 报告过 QCE 初始 BW、WSA 时钟票，以及在已进 CXSD/AOSD 后的约 13.73 Hz ADSP 活动。约 **0.178 W** 的样本是它自己的组合和 2 h 25 min 实测，不是本机 `deep` 的直接 A/B。我们的 ICC 已同步，历史 WSA unvote 成功，当前模式尚未进深驻留，不能据此把三个补丁捆一起部署。
- [ASUS X1E `4e84b60`](https://github.com/justririll/x1e-sleep/blob/4e84b60eb073e76f8f7190a168c90c0d869b1326/README.md) 的 UART、GPU、RX/TX 和 OLED 线路提示应查**实际客户端**，但它是不同机器的 `s2idle`。该报告还出现过 AOSD 期间约 61 min 复位，后来在 CXSD-only 下仍可低耗电；因此不强行把 AOSD 单项非零当作最终验收，功耗和可靠性比单一计数更重要。不复制其电源覆盖或固件消息。
- 锁定源码中 `qcom_stats` 的 `qcom,rpmh-stats` 不公开 owner-attributed `Client Votes`；AOSS QMP 发送 trace 也不是 AOP 仲裁结果。若主机侧未找到可归属者，整理 [固件诊断案](denali-standby-firmware-case.md)，优先找受支持的 owner/vote 读回，而不是写 `prevent_*` 或猜固件命令。

## 当前 ACWake 的 RPMh 短测 A：已完成

12 月 9 日同 boot `9fc676d0…`，原拓扑、纯电池、DP-2 保持；实睡 **140.049 s**，`1/0 → 2/0`，IRQ205，PSCI 返回 0。独立观察服务自动保存并退出，结束不依赖 Rex。共 **54/54** 条，缓冲零丢失；invalidate **4/0**、flush return **10/0**（命中/遗漏），最终重建在 `systemd-sleep` / CPU0，flush 返回 0。边界解析确认最后 **16** 条都是 `apps_rsc` BCM：8 条 wake（不计入睡眠）、8 条 sleep（`MC0/SH1/SH0/SN0/CN0/QUP0/QUP1/ACV` 均 `valid=false`、X/Y=0），未观察到 ARC 更新。DDR +3,764，CXSD/AOSD 仍零，和历史 Next24 最后一批 BCM 编程一致。未观测到可归属的非零 sleep 请求，不代表全 TCS、其他处理器和固件仲裁均归零。**不重复采同一组，也不据此启用 PLD、改 IRQ 或停用设备。** 下一步转查有支持的固件侧状态与可独立论证的候选。私有原始数据 `~/.local/state/denali-sleep/acwake-rpmh-passive.vDfQ31BV/collected/`，哈希已核验。

## 固件读回审计（免挂起）

- live DT `c3f0000.sram` 仍用 `qcom,rpmh-stats`。锁定 `qcom_stats.c` 对此匹配只有三项 SoC 记录且 `.appended_stats_avail=false`；因此 `Client Votes` 不只是权限不足，而是该匹配没有该 ABI。`qcom_aoss` debugfs 的四项按 `0200` 创建并走 QMP 写入，不是最终仲裁读回；`aop-config`／`aop-image` 等 reserved-memory 不能当公开的寄存器接口。
- 本机 ADSP 确实公布 `sleepmonglink-apps-adsp`，当前**未绑定**；锁定内核没有该端点消费者，`qcom_sysmon` 匹配的是另一个 `sys_mon` 通道，不提供这个诊断。[公开 Android downstream Kalama DT](https://android.googlesource.com/kernel/msm-extra/devicetree/+/refs/heads/android-msm-p11-5.15-tm-wear-kr3-dr-p11-qpr2/qcom/kalama.dtsi) 确有该端点和 `qcom,msm-adspsleepmon-rpmsg`，只能验证命名用途，不能把手机的协议或共享内存格式视为 Denali 已验证 ABI，也不是 `APPS_ADSP_PWR_LMTS_GLINK_PORT`。不绑定、不通过 RPMSG_CHAR 试发，不读物理内存。
- 目前支持且已验证的本机接口只够做按状态/子系统计数，不够确认是哪一个 owner 拦住 CXSD/AOSD。若继续在 Linux 侧选窄观测，优先审计当前 FullIO 栈所有 LPASS 时钟请求的调用者（特别是 RX/TX 与 VA，不只历史已测的 WSA 两票），对照运行时和系统 PM 的异同。只有确定一个真实请求跨越挂起且现有手段能区分其调用者才加探针；不要用未绑定通道、清醒统计频率或公开同型机的数据直接产出补丁。清醒只读检查保持同 boot `9fc676d0…`，PM 计数 `2/0`、两路外电在线。

## LPASS 持票归属审计（清醒，无改动）

- 按 **live DT phandle + `#clock-cells`** 解码，而不是从宏名称猜测：`6aa0000` WSA2 → MCLK index 68，`6ac0000` RX → 64，`6ae0000` TX **与** `6d44000` VA 都用 57，`6b00000` WSA → 66。五者 `macro/dcodec` 都是同一个 Q6PRM provider 的 index **102/103**（对应 Q6PRM core **1/2**），且四个非 VA 宏的 `fsgen` 指向 VA。同一个 `q6prm_unvote_lpass_core_hw(..., 1/2)` 不能当作单独某个 codec 的撤票；仅追这两个 ID 也看不到 MCLK 57/64/66/68。
- 清醒时 WSA2/RX/TX 已是 runtime `suspended`，WSA/VA 是 `active`；`pcm0p` 运行在正常 FullIO holder 图，独立 `pcm2c` 为 `closed`。锁定源码有 `of_pm_clk_add_clks()` 和相应的 `pm_clk_suspend()`，本地 fsgen patch 是 `DL_FLAG_STATELESS` 依赖顺序，不单独加 runtime-PM vote。现行 `systemd-suspend.service` 的 `ExecStartPre` 确有 FullIO helper，遇到 holder 活跃须先成功关 PCM 才让 `deep` 继续。路由器已保存最近测试前的 `GRAPH_CLOSE acknowledged` 及 `6b00000` 的 `TX0-TX3 ... off` 读回；这是图和采样时钟证据，不是所有 LPASS MCLK 或 VA fsgen 的最终状态。不能据清醒 WSA/VA active 就关服务，也无需重做 holder-off 试验。
- 若需加一轮真机短测，**新的问题是睡前独立 MCLK 和 VA supplier 有没有真的释放**，不是再数 Q6PRM 1/2。优先仅用窄化 PM 回调、普通 CCF 事件及已核实的时钟名称；记录每条释放/重建相对 `machine_suspend` 的顺序，读少量 CCF prepare/enable 文件，不读会 runtime-get 的全局 `clk_summary`。共享 57 要同时核对 TX 和 VA，CCF 最后引用的事件不能归给未观测的单独消费者；仅在证实保留后再考虑单变量对照。当前无证据值得改 LPASS、暂停服务或发 DSP 指令。已加入 `--lpass-clocks`，实机 VA `clock-output-names=fsgen` 已核对；该模式要求确认 7 个专用 CCF 计数节点，限定 5 个 codec 的 PM 事件，关掉通用 RPMh 高频探针，保留 trace 丢失统计和实睡边界。`bash -n`、diff 检查及真机 `--arm-check` 通过。

### LPASS 短测结果（12 月 9 日）

同 boot `9fc676d0…`，DP-2 不变、首尾离电、计数 `2/0 → 3/0`；实睡 **239.722 s**，IRQ205，PSCI 返回 0。DDR **+6,163**，CXSD/AOSD 仍零。捕获 **120/120** 条、逐 CPU 36 条丢失读数均零。五个 codec 的通用/总线 PM 边界回调返回 0，但所选时钟 **没有任何 CCF 完成事件**，首尾 prepare/enable 恒为：TX/VA 共享 MCLK **2/2**、WSA MCLK **2/2**、fsgen **1/1**、共享 MACRO/DCODEC 各 **3/3**；RX 和 WSA2 MCLK 均 **0/0**。没有本轮 CCF 事件正控或机内睡前计数直接快照，因此这是针对已选 Linux 引用的**未见释放**，不是电气状态、固件 ACK 或已证明的因果。当前宏驱动只注册 runtime-PM 操作；系统总线回调的 `err=0` 不等于执行过 `pm_clk_suspend()`。跟上游旧配置的 Q6PRM 1/2 成功撤票结果分别陈述，不合并。

下一步先在清醒时对匹配时钟做一次**正常音频图关闭／恢复的正控**，确认能记录到真实 CCF 首尾事件；同时审查为何播放 PCM 关闭后 VA/WSA 仍持引用（不停止 keeper，不改增益、保护或时钟策略）。只有正控通过且归属可验证，才设计保持 VA→WSA 恢复顺序及独立 MicArray 的候选。不重跑同配置挂起来重复一份零事件。原始回执 `~/.local/state/denali-sleep/acwake-lpass-check.UuCCtjAW/collected/`，哈希已通过。

### 清醒播放图控制（12 月 9 日 23:15）

实际复用部署的 FullIO helper，正常关闭空闲 holder：PCM `RUNNING → closed → RUNNING`，关后隔 3 s 再读一次；keeper 始终不停止，挂起计数不变 `3/0`。**七个时钟的 prepare/enable 四次读数全部相同**，包括 `fsgen=1/1`、WSA MCLK 和 TX/VA MCLK 各 `2/2`，MACRO/DCODEC 各 `3/3`。仅凭四份快照只能证实关闭 PCM **不立即**撤票。随后完整读回 **13/13、36 个丢失字段均零**：WSA `6b00000` 在 **20671.215095** 开始 runtime suspend，同 worker 释放 `fsgen` 和 **WSA MCLK**（disable/unprepare 各一次），约 **44 ms** 后 PipeWire 恢复时又重新建立，因此四份快照都漏掉短暂下降。**跟踪正控通过**，证明正常运行时路径已经能撤两条，不需要直接改 codec 时钟；该短窗口没观察到 VA/TX 共用 MCLK 或 MACRO/DCODEC 撤销。归档 `~/.local/state/denali-sleep/acwake-lpass-awake.AuCGd0q9/readback/` 哈希已核验，`rc=0`；holder/keeper 都 active。

锁定 VA/WSA `dev_pm_ops` 只有 runtime 回调；该路径的 suspend 才会设 regcache cache-only 再 `pm_clk_suspend()`，resume 要恢复时钟后 sync。live links 有 `VA → WSA`（供应关系，系统恢复 VA 在前）、两者均依赖 ADSP 并给 `sound` 提供资源。先验证更小的候选：`surface.devices.denali.power.fullioDeepWaitForWsaIdle`（默认关闭），复用已经启用的 PCM 关闭/恢复及 keeper 安全门，在 PCM 关闭后最多额外 **6 s** 观察 WSA 自然达到 `runtime_status=suspended`，再次核对 graph/keeper/PCM 和 WSA 状态，不强制时钟或 runtime PM。未等到则在进入睡眠前报错，按既有 ownership 恢复 holder，不能把失败当有效样本。不改 VA→WSA 顺序、不发新 DSP 指令、不改内核。19 项 host fixtures（含自然进入、超时恢复一次、客户端竞态）加 Nix 语法检查通过；Surface 硬件 `a0bb3b4` / 主机 `13a80b1` 已同步，实际 `.#surface` 离线求值及整机构建通过（只构建 unit/配置的 5 个 derivation）；候选与运行栈的 kernel、DTB、模块树和 initrd 路径完全相同，候选 ExecStartPre 确有 `--wait-wsa-idle`。已开普通 switch 授权页，尚未实机部署或验证驻留。下一轮若真机证明 `fsgen`/WSA MCLK 在边界前释放，再据 CXSD/AOSD 或其他独立证据判断值不值得跑一夜；仍不能从两个 CCF 边沿断言功耗改善。

### WSA 自然空闲候选：撤票成功，驻留仍未改善

`13a80b1` 正常 switch 后保持 boot `9fc676d0…`。同拓扑纯电池一次 `deep`，实睡 **211.608 s**，`3/0 → 4/0`，IRQ205，PSCI 返回 0，trace **148/148** 且 36 条丢失字段均零。WSA 自然进 `RPM_SUSPENDED`，`fsgen` 和 WSA MCLK 完成 disable/unprepare；约 122 ms 后 VA 也自然挂起，随后 **TX/VA 共用 MCLK、共享 MACRO 和 DCODEC** 均完成释放。最后一个 unprepare 在 `machine_suspend` 前约 **0.536 s**，这些已观测时钟直到平台返回后才重新建立：VA runtime active 在 fsgen 重新开启之前。DDR +8,190，**CXSD/AOSD 仍 0**；这排除了这组 Linux 时钟未撤销是唯一阻塞者，不排除 ADSP 固件本地活动或其他资源。触摸有新帧且无新增恢复失败；FullIO 两服务 active，不代替听感。BAT1 45.000→44.780 Wh；短样、边缘时间及和旧 100% 样本不可比，不做瓦数或改善主张。

`flakes` `6bf66c8` 已撤掉候选开关并在 Surface 原生构建，普通 `switch` 已在同 boot 成功，实际 `ExecStartPre` 不再带 `--wait-wsa-idle`；保留 ACWake 与原有 FullIO 安全门。unit 日志补收并校验：23:24:45 确认 `Denali WSA runtime suspended before deep`，23:28:19 正常请求一次恢复 holder。不为该候选跑电池夜，也不再加 VA/WSA 强制关时钟。回执 `~/.local/state/denali-sleep/wsa-idle-cycle.vGovGf6E/collected/`。后续只在有独立证据指向 DSP/其他资源时设计下一轮。

**复核同 boot 三组数据，免再挂起：** RPMh 取证／LPASS 基线／WSA 等待三组 OS 实睡分别 140.049／239.722／211.608 s，成对采样窗 153／252／227 s。ADSP 条目分别 +4,140／+6,549／+8,908，DDR +3,764／+6,163／+8,190；WSA 候选释放已证实，但两组计数都没有随之下降，CXSD/AOSD 均零。区间含约 13–15 s 清醒尾部，三个窗口及起始电量不同：不能由这些数推断精确周期、WSA 等待使耗电上升或 PLD 是因。可确认的是已知 host BCM 和已选 LPASS 释放都不是充分条件。暂不针对历史 `1c08000.pcie` L2 timeout 改 WoWLAN；它是非致命路径，已经看到链路重训，没有可定责的睡中 rail 或 vote 读回。保留公开固件诊断案作为下一步，只有拿到可信的 owner/拒绝原因或可逆的单变量候选才排新睡眠轮次。

## 独立面板供电路径（免挂起审计）

- live DT 逐 phandle 核对：OLED `panel/power-supply` 是 `regulator-edp-3p3`（`VREG_EDP_3P3`），它是该 phandle 唯一的直接 `*-supply` 消费者；DT 为 `regulator-boot-on`、**没有** `regulator-always-on`，不能套用 ASUS 删除 `always-on` 的修复。清醒只有 1 个 regulator user；这不是睡中电压观测。实际绑定 `samsung_atana33xc20`，不是通用 `panel-edp`。锁定源码在 unprepare 同步 runtime suspend，系统挂起也走 `pm_runtime_force_suspend`；真正 runtime suspend 在规定延时后 `regulator_disable()`，恢复保留最短断电间隔。此前 DP trace 无此面板设备/供电事件，不能说已验证轨关闭。
- 同时核对共用轨：L12B 为两只 WSA 的 `vdd-io`（清醒 2 users），L15B 为两只 WSA 加 WCN7850 的 1.8 V（3 users）；不能在不破坏音频/Wi-Fi 前提下随便关。某些其他板子讨论的 L1C/L2C/L1I/L2I/L8B 本机 sysfs 为 `state=unknown`、用户数 0，设定 `microvolts` 不是测得供电值；锁定 RPMh regulator 的请求为 `ACTIVE_ONLY`，不能从 BCM sleep trace 判断这批轨的实际状态。
- **清醒 OLED 正控通过（12 月 9 日 23:47）：** 初次预检因 DP-2 combo PHY 设备实例从 `.7` 变成 `.8` 而结束，未关屏；修正 `scripts/denali-dp-pm-observe.sh` 由 live supplier 链接查找实例。随后 `--awake-panel` 的 eDP-1 `enabled → disabled → enabled`，DP-2 始终 enabled，挂起计数仍 `4/0`。trace **1,989/1,989**、36 条丢失字段为零：面板进 `RPM_SUSPENDING` 后，`VREG_EDP_3P3` 在 **21839.603992** 完成 disable，随即 `RPM_SUSPENDED`；开屏时 **21843.505434** 完成 enable，随后 `RPM_ACTIVE`。关电记录间隔约 **3.90 s**。这验证真实 Samsung 面板到 Linux regulator 的关／开路径和过滤器，不是实测轨电压，也不证明 `deep` 中已关。原始回执 `~/.local/state/denali-sleep/oled-awake.iED8rX8U/record/`，哈希已核对、服务已停止。先不为它专门再挂起；已有理由做下一轮电池短测时，可合并窄范围面板事件验证它在 `machine_suspend` 前完成 disable、到平台返回后才 enable；不为此改面板时序、共享电源或重跑整夜。

- 进一步核对 `VREG_EDP_3P3` 是 GPIO 控制的 **fixed regulator**，不是 `apps_rsc` 的 BCM/VRM 项；原 RPMh 抓取无法证明这条轨关闭。锁定 DPU `.prepare` 走 `msm_kms_pm_prepare()` → `drm_mode_config_helper_suspend()`，`.complete` 走对应恢复；结合 Samsung 面板自身的 `pm_runtime_force_suspend`，代码明确预期系统挂起也走关轨。这比「关屏之后仍一定带电」的假设更弱，但仍欠睡眠边界事件。已把专名 regulator 事件做成 `denali-suspend-trace.sh deep ... --passive-once --panel-rail` 的可组合参数；下次有实质变化的试验可同一轮记录 `machine_suspend` 和实际驻留，不再需要另跑 DP/面板基线。此组合经 bash 语法与参数拒绝检查，13 项读回和 7 项 RPMh fixtures 通过；尚未在真机开启组合跟踪。实机同 boot `9fc676d0…`，`4/0`，两路 AC 在线，双屏保持启用。

## RPMh 观测缺口：active-only 轨请求

锁定 `rpmh.c` 中 `ACTIVE_ONLY` 更新缓存的 `wake_val`、不是 `sleep_val`；单条资源只有 sleep/wake 两边都已知且不同，才由 `rpmh_flush()` 重放一对。`qcom-rpmh-regulator.c` 给 LDO 的 enable/voltage/mode 请求走 `ACTIVE_ONLY`，`rpmhpd` 没有 peer 的域也只发 active 请求。因而 16 条已取证的 BCM 不能回答共享供电轨是否在临入睡时收到下调。反过来，**active-only 不等于一定在睡中持续供电**，也不能从没有新写入推断轨已开或已关。

现有私有 Command DB 中可唯一解析本板 `cx.lvl`、`xo.lvl`、`ldob12`、`ldob15`；live PMIC ID 为 `b`，设备树已核对两条 LDO 的消费者。加入独立 `--active-rails`，只记录这四项的 active 集（两条 VRM 各依锁定源码捕获 +0/+4/+8 电压/使能/模式地址），和 `--panel-rail` 可组合；与使用同一个 tracepoint 的 `--rpmh-votes` / `--xo-votes` 互斥。用 live Command DB 解析并保存地址映射，无匹配、多匹配或重叠则不启用。记录的 `complete` 字段是该命令是否要求等待，不是完成 ACK，更不是物理测量。选项拒绝用例、Bash 语法、13 个驻留和 7 个 RPMh fixtures 通过；尚未运行真机组合，也未发送请求或修改任何供电。若下一轮已有有意义的变化，可同看 OLED 关轨和这几项是在哪个边界变化；没有新请求则保留既有缺口，不以此关闭共享音频或 Wi-Fi 供电。

## 可逆候选：单独区分 WCN7850 蓝牙分支

live `wcn7850-pmu` 同时服务 WLAN PCIe 和 UART `serial0-0` / `hci0`，有独立的 active-high `bt-enable`（TLMM 116）和 `wlan-enable`（117），但共用 WCN 电源及 L15B。读回时蓝牙 Powered=yes、无连接、未搜寻；PCIe WLAN wake 为 disabled，Wi-Fi 与 SSH 保持在线。锁定 HCI `qca_hci_shutdown()` 经 `qca_power_off()` 可触发 `pwrseq_disable()`（必须用实机函数事件证实），独立 `pwrseq_qcom_wcn_bt_disable()` 只撤 BT_EN；WLAN 有单独步骤，不能把蓝牙关闭解释成整颗 WCN 断电。`ath12k_core_suspend_late()` 则有 `ATH12K_HW_STATE_OFF` 前提，回调成功不必然表示走了 HIF power-down；此前重训和 WLAN L2 warning 本身也不是证明。

下一次先在**清醒、有人确认且没有蓝牙外设依赖时**切一次正常蓝牙电源 off/on（不操作 WLAN、共享 LDO 或串口），核对是否确实进 BT power-sequence、没有 WLAN 分支切换或掉 SSH、恢复原状态。若只改变 UI 状态，或原挂起已撤相同 BT 分支且没有资源差异，不安排盲目短测。若能建立可分离的实际状态差，候选一次短 `deep` 保持 DP-2、FullIO、WLAN；同时记录 BT/WLAN 函数、OLED、共享轨和 CXSD/AOSD，最后恢复蓝牙。`denali-suspend-trace.sh --wcn-power` 只抓四个 power-sequence 函数入口及 `ath12k_pci_power_down` 的 suspend 标志，实际符号均从当前 `/proc/kallsyms` 确认；可与 `--panel-rail --active-rails` 同轮取证。函数入口不是测得 GPIO/电压，不将无命中当作未发生（须先做正控、核对探针及丢失）。清醒正控在 12 月 10 日通过：普通 BlueZ off/on 间隔约 2 s，trace 4/4、36 条丢失字段为零，BT disable/enable 各命中 1 且零 miss，WLAN enable/disable 均 0；Wi-Fi 路由、外电、挂起计数 4/0 未变，BT 恢复 Powered=yes。私有回执 `~/.local/state/denali-sleep/wcn-awake.5D0doD0N/record/`，哈希已核对。另核对锁定 `hci_suspend_sync()` 暂停扫描与广播、`qca_suspend()` 走串口 in-band sleep，并非清醒 BlueZ power-off 的 `qca_power_off()`；这是软件路径差异，不是睡眠时 GPIO 读回。随后完成了单次 BT-off 电池对照，详见下一节。

### BT-off 单变量短测（12 月 10 日，驻留未改善）

- 同 boot `9fc676d0…`、原 DP-2 拓扑、首尾两路 AC 均 0。BlueZ 入睡前确认 off，Wi-Fi 路由未变；实睡 **215.428 s**，`4/0 → 5/0`，PSCI `0`、IRQ205。原始跟踪 **114/114**、36 条丢失字段零；BT enable/disable 在跟踪窗口无命中且无 miss（入睡前主动关闭发生在开启 trace 之前，清醒正控已验证它走单独 BT 电源回调）；WLAN `ath12k_pci_power_down(suspend=1)` 和 WLAN disable 分别在平台入口前出现，WLAN enable 在返回后。未检测到这组窄范围 active 轨命令，**不是轨状态读回**。围绕 `machine_suspend` 已有软件证据，不把 BT 关闭外推成整个 WCN 轨关断。
- OLED 的 `VREG_EDP_3P3` **在平台入口前约 0.291 s 完成 disable**，wake IRQ 后约 1.56 s 才完成 enable；这次实测 `deep` 也走完全关/开路径（Linux 关轨完成，不代替电压实测）。DDR **+4,034**，**CXSD/AOSD 仍为零**。BAT1 **48.040→47.850 Wh**，近满电且带清醒边沿，不估瓦、不与其他短测直接比较。
- 内层采集自动写出 `Saved trace and readout`，外层最终返回 **1**：脚本将采集状态和醒后 `Powered/route` 复核合并记录，未单列哪一项非零，不能断言原因或把它当完全合格的 A/B 匹配。之后独立读回确认 BT 已恢复 `Powered=yes`、同一 Wi-Fi 路由重新可用、FullIO 已请求一次恢复。已有关屏和 WLAN 回调的正向事件仍可用；只说「这次关闭蓝牙没有观察到驻留改善」，不排除更广的无线固件因素、不重跑或安排长测。保留原配置。原始回执 `~/.local/state/denali-sleep/wcn-off-cycle.aRp5K0yt/collected/`，哈希核对通过。

## 离线交叉核对：ADSP 有长驻留，但浅睡反复退出

四次同 boot 短测（RPMh、LPASS 基线、WSA 等待、BT-off）的 OS 实睡 **140.049 / 239.722 / 211.608 / 215.428 s**，`qcom_stats/adsp` 累计增量按 19.2 MHz 换算 **133.586 / 227.039 / 197.965 / 206.151 s**，首尾均无开放区间补算；DDR 累计增量 **127.877 / 219.351 / 186.001 / 200.201 s**。成对首尾间隔多含约 12–15 s 的清醒时间，不能直接算精确的睡中百分比，但不符合「ADSP 从来没睡」；同时 ADSP 条目增加数千、`adsp_island` 全无增长，不能把浅态累计时长视作完全低功耗，也不能据此给某定时器定责。BT-off 的 ADSP 条目数比 WSA 等待低，但干预与窗口不同，且 **CXSD/AOSD 均未变化**，不作因果或功耗比较。

再核对当前 SoC X1E80100 rev 2.1（ID 555）、UEFI `175.449.235`，ADSP 当期报告 Denali `qcadsp8380.mbn` 且 running，CDSP offline。公开同型机资料仓库的 HEAD 仍为 `0376e25`，无更新可直接补上 Denali 专用只读仲裁接口；文件名/UEFI 不等于 AOP 内部构建或 per-DRV owner。应带[已更新的简报](denali-standby-firmware-case.md)找受支持的固件观测，不贸然切换 EL、改计时器、移植 PLD 或遍历未记录寄存器。此轮只重放已有数据和读取实机身份，PM 计数仍 `5/0`、外电保持在线。

## USB 外设：尚未配对的独立变量（12 月 10 日，只读）

- 清醒设备树实时拓扑：`0b05:1ace`（ROG OMNI RECEIVER）是 `a800000.usb → xhci-hcd.1.auto → usb3 → 3-1` 上的 USB HID 接收器，不是 DP-2 本身。接收器 `power/control=on`、runtime active、自己的 `power/wakeup=disabled`；DWC3 父控制器的 wakeup 为 enabled，而 xHCI 子设备为 disabled。这些分别是运行时与唤醒策略，不是系统挂起后 PHY 或 VBUS 已开/已关的读回。描述符 `bMaxPower=500mA` 是申报上限，不能拿来算 2.5 W 或归因。DWC3 和 DP-2 指向同一 combo PHY 控制器的不同子 PHY（此 boot `.7` / `.8`），不能通过关闭整个控制器来做单变量对照。
- 既有高耗电过夜和最新 BT-off 回执未留足 USB 枚举清单，不能证明该接收器当时也插着；早期仅 eDP／USB 最小化的 `deep` 已有 CXSD/AOSD 不进，因此不会把它当作已知必要阻塞者。若机主确认它当晚也插着、且能用机身输入或其他不涉及拓扑变化的输入方式，可考虑**只移除这只接收器**，保持 DP-2、ACWake、Wi-Fi、蓝牙及 FullIO 不变。清醒先证实只消失 `0b05:1ace`、无 DP/网络变化；有受控 A/B 才采 USB 设备/父控制器 PM 和驻留。若当晚没有插，或它与需要保留的设备不能单独操作，不为它追加电池短测。不得改 `power/control`、USB 或 GPIO 唤醒策略。此次未拔外设、未挂起，计数仍 `5/0`。
- 已重读保存的 12 月 9 日意外重启材料：ROG 在 **18:34:50** 的新 boot 明确重新枚举；旧 boot 尾部唯一匹配的 USB disconnect 是另一个总线口 `1-1`，不能用来推断电池夜的 ROG 在／不在。已在 `denali-power-snapshot.sh` 加非 root 的 USB VID/PID/拓扑、控制状态和 Type-C 角色快照，不捕获序号或产品字串；`denali-suspend-readout.py` 将成对拓扑分为 `unchanged`、`changed`、`incomplete` 或老档案 `unrecorded`，首尾一致也不证明期间没有瞬时变化。真机清醒快照已实测识别 `3-1` 的 `0b05:1ace`；14 项解析测试和语法检查通过。机主随后确认 75%→22% 的电池夜插着 ROG，第一次较短的离电测试未插。历史两轮时长、起始电量和拓扑不同，不当作因果 A/B；若较短无 ROG 的轮次也未进深驻留，尤其不能把它当唯一阻塞。单次 ROG-off 取证页已准备：清醒先存 USB 清单，确证只移除 0b05:1ace、Wi-Fi 路由与 BT 电源不变且 DP-2 继续启用；原配置做一次手动 `deep`，由独立服务自动存档，含新 USB 首尾读回和已正控的 OLED 路径。已完成，见下文。

### ROG-off 短测结果（12 月 10 日）

同 boot `9fc676d0…`、两路外电首尾均 0、DP-2 保持；清醒清单证实只移除 `0b05:1ace`，睡前及醒后 USB 均只有同一组四个 root hub。成功计数 `5/0 → 6/0`，只有一次 **1,661.810 s（27 min 41.810 s）** `deep`，PSCI 返回 0、IRQ205。trace **165/165**，36 条逐 CPU 丢失字段均零；OLED 3.3 V Linux disable 完成后约 0.287 s 进入平台边界，返回后才 enable。DDR +22,768 / 约 1,559.341 s，APSS 约 1,661.887 s，ADSP +23,146 / 约 1,580.181 s，**CXSD/AOSD 仍零**；移除 ROG 不是打开深驻留的充分条件。

BAT1 首尾均报 **46.680 Wh / 100%**，但 PMIC 从 **46.680→46.213 Wh（100%→98%）**；两套计量不同步，靠近满电且没有同窗有 ROG 的功耗 A/B，不把 100% 持平当零耗电，也不从 PMIC 短窗口外推整夜。此轮不排除该外设有独立耗电，只排除移除它能在此配置恢复 CXSD/AOSD；不单独为它重跑整夜。真机触摸有新帧、无新增失败，不代替手指反馈。采集自动结束，私有回执 `~/.local/state/denali-sleep/rog-off-cycle.qPczofnT/collected/`，哈希通过。

### 电量计复核：不把满电平台当零耗电

锁定 `surface_battery.c` 的 BAT1 `energy_now` 来自 SAM `BST.remaining_cap`，百分比由余量和 last-full 换算；`qcom_battmgr.c` 暴露 PMIC 自报的 capacity/percent。ROG-off 的 BAT1 卡在与 last-full 相同的 **46.680 Wh**，不是只有整数百分比没变；这一轮两套计的 last-full 都为 46.680 Wh，电池夜记录是 48.310 Wh。固件容量参考在跨轮次变化，不应当作电池突然损失这些 Wh，也不能用跨轮次的百分比反推瓦数。满电平台不能抹掉那晚中段起始的 25.950 Wh 观测，不能证明它全是校表。

`scripts/denali-suspend-readout.py` 现在分列两个 meter 的首尾状态、容量和 ΔWh（原始单位 µWh），标记近满电、参考变化、读数持平、未放电或缺失。不用一套替换另一套、不估瓦。ROG 原始快照重放得到 BAT1 `at_or_near_full + no_reported_energy_change`，PMIC `at_or_near_full` 及 `467000 µWh`；15 项解析测试通过。将来有物理候选时优先选择自然使用后的中段、离电已稳定、固定拓扑和首尾边界；不为校表强制放电、重复高耗电电池夜或改充电策略。

## 同型机 PLD 候选的部署门（源码审计，未试发）

复核 [同型机实现 `0376e252`](https://github.com/geocausa/sp11-suspend-resume-public/tree/0376e252eef2480dff550e1421e40e3e46ff9e02) 的 PLD 模块（源 SHA-256 `c3531e02baadb1f9f695801f25881137747d623d4a4eab1c7ddf7b14289d356a`）与其 companion PAS/DT patch。它不是只读诊断：`suspend_late` / `resume_early` 各经 `rpmsg_send()` 提交状态，并靠固定延时继续；接收回调只数消息/打印元数据，未验证固件进入或退出。发送成功即置 `sleep_notified`，退出失败保持该状态并会阻止下一次进入，移除路径试发退出仍无独立的固件恢复确认。它的注释还预期 PAS 的 `sleepstate` 位配合；那来自同参考的一组额外 DT/PAS 修改，**当前锁定 PAS 没有该挂起路径**。现行 ACWake 则在 `noirq` 才暂屏蔽 LPASS，不能从回调名称推断两组实现组合仍能在正确时间完结。

锁定 `qcom_glink_native.c` 在 TX 空间不足时的 `wait_event_timeout(... 10 * HZ)` 是 `while` 内单轮等待，超时不结束外层；intent 另有等待。不能把这当作整次 PM 命令的上限，或拿 GLINK 收件代表 DSP 执行/复原。Surface 实机该 PLD 通道仍未绑定，flake 的 `denali-adsp-pld-candidate` 只是构建产物。结论：不加载、不绑定、不跑参考固件/镜像。只有确认本机固件版本的协议与职责、可验证的有效完成信号、整个传输有界、错误/挂起取消/远端重启/唤醒均有恢复合同，再决定是否值得写候选；不为这个审计安排新短测。下一步仍是找受支持的只读固件证据，不把公开的结果当本机成功或已证明的阻塞原因。

## 重新检查 GMU 同步状态修复（上游已集成到 Next，未部署）

- 明确的当前缺口仍是 GCC/GPUCC 各等 `3d6a000.gmu`，而 ICC／RPMhPD 已同步。重新核对 [上游 GMU 绑定提交 `0d5461dd40f0`](https://github.com/torvalds/linux/commit/0d5461dd40f0)（v2 6/8，落地提交不等于已进入当前 tag）：实际 `v7.4-rc6` 与此次取到的 Torvalds `master` 文件仍是旧 `a6xx_gmu_remove(struct a6xx_gpu *)`，未见新平台驱动；官方 `next-20261208` 的实际 `a6xx_gmu.c` 已有 `adreno_gmu_driver` 和 GMU 当 DRM component。Next 文件 SHA-256 前缀 `ed02124d0662`（GMU）、`4156c0111fbb`（Adreno）、`c885f777694d`（MSM）。异机 v1 “deep 恢复正常”并不是本机 Denali 待机瓦数证据。
- 不能直接以整版 Next 或未审查 v2 替换：该 Next 快照中 `msm_drm_uninit()` 的退出可在 `adreno_system_suspend()` 返回失败后继续 `component_unbind_all()`；`adreno_unbind()` 仍可能再调用挂起，失败路径未证明 GMU MMIO/IRQ/DMA 已静默。12 月 9 日 [独立 devfreq unwind 讨论](https://lore-kernel.gnuweeb.org/dri-devel/20261209021204.3741704-1-sashal%40kernel.org/) 是 `msm_drm_init()` 失败清理；不把邮件视作已合入当前 Next，也不把修一个错误路径当完整生命周期证明。与[项目此前 build-only 审计](denali-power-touch-no-reboot.md)一致，须先与本地保护补丁做逐项冲突和语义核查，才能考虑单变量内核候选。这个方向有可明确证伪的指标——先检查真实 GMU binding、两控制器 `state_synced` 和 GPU 正常，再看已保留的计数能否在不动 ACWake/FullIO/时钟保护时改善——**机主指出 ZFS 根盘不便升级内核，当前挂起调查冻结 ACWake 内核及其 OpenZFS ABI；GMU 路线停留在离线证据，不为待机跟踪换 Next、回移植到启动栈或强制关域。** 若未来确有独立收益再单列讨论，先满足 ZFS/LUKS 首启、回退和恢复门槛。本阶段只推进当前内核下能给出新证据的观测或可逆对照。

1. **短测 A：当前 ACWake 的最后一批 Linux 请求，约 3–5 分钟。** 不换内核、不改 DP/音频/网络。若方便，清醒拔磁吸后稳定进入和电池夜相同的拓扑；只做一次手动 `deep`，Mac 记开盖。用已预检的 `scripts/denali-suspend-trace.sh deep NEW_DIR --rpmh-votes`，**不传任何 `--request*`**；留 BOOTTIME 边界、唤醒 IRQ、两份 `qcom_stats`、ICC/Command DB 和 trace 丢失统计。短测的输出是原因线索，不算睡眠平均瓦数。用户看到触摸或恢复异常先留证据，不做下一项。
   - 逐 CPU 核对紧贴 `machine_suspend` 的 invalidate、flush 返回和 TCS 写入：`python3 scripts/denali-rpmh-votes.py CAPTURE --final-window` 会拒绝重复或缺失深睡边界、缓冲丢包、探针 miss／命中数不符、缓存复用或最终写入夹杂的片段。只解析观察到的最终重建，和 `readout.json` 的同 boot 单次睡眠证据一起审查，不把单组写入当完整表。7 项合成测试（含同时间戳顺序、早期非零票、丢包和重复 flush）通过；真机捕获尚未做。映射命令到 BCM/ARC，注明资源是否聚合、是否 `valid`、另有无其他请求者。看到有效非零 sleep 请求，并能将其连到可验证的消费者，才进入 B。
   - 清醒重启后实机基线改为 `9fc676d0…`、`0/0`、两路外电在线。正式采样应确认当前 boot，不能拿上午预检计数直接作对照。已部署的 Wi-Fi 内核日志副本不是睡眠探针：没有周期性心跳；在接下来的匹配测试保持服务状态一致，避免把启停服务混入 A/B。
   - 若只复用缓存，不能说已经全撤；需要从已捕获的上次编程/受支持读回补证。若最后明确编程的 `apps_rsc` 又跟旧例一样全零或 invalid，但 CXSD/AOSD 仍零，停止重复同类挂起，继续查未覆盖的固件/远端请求。若有效请求只能定位到共享资源，不猜具体设备。
2. **短测 B：仅有明确候选才安排，一次单变量。** 可逆软件隔离或单独候选修复；选一个由 A 或其他独立证据指向的消费者。预先写下应变化的请求、挂起回调或驻留，同时固定固件、外设与 ACWake。验证主动唤醒、触摸实测、网络、受保护 FullIO / 麦克风及根盘。若候选没改变它声称影响的计数或恢复退化，撤回，不进入长测。不要把蓝牙或 DP-2 清醒 active 当作直接隔离理由，不碰系统盘或者全局时钟策略。
3. **长测 C：睡觉时直接约 8 小时纯电池，不加 2–3 小时。** 仅在短测看到有意义改善或有新的独立问题要检验、机主确认、工作已保存且电量有恢复余量时做。保持 A/B 拓扑、同一 BAT1 读数源。睡前离电稳定；记录器回到用户态即采首样，早上能安全等待再补稳定样，并记录实际开盖时刻。低电或不能恢复请先接电，不为采样等待。不要在 Surface 上设闹钟、轮询或自动再睡。早醒、补电或重启不算功耗验收。初门槛 **8 h ≤2.4 Wh**、目标 **≤1.6 Wh**，并确认恢复链；不要用一次短时驻留代替整夜功耗，也不在当前约 2.60 W 的未变基线上重复电池夜。

## PS8830 Type-C retimer：扩展坞与电源引用（12 月 10 日观察，12 月 16 日复核）

- **更正（12 月 16 日）：** 锁定 rc4 的 `ps883x_reset()` 在 probe 和空闲复位时都能释放六个供电句柄，并非只在 `.remove` 关闭。驱动没有独立 suspend / resume 回调、`runtime_status=unsupported`，不能由此断言挂起时有电。保留到退出的是 XO 参考时钟引用；见[四阶段源码回放与 Gen 52 裸机读数](denali-ps883x.md)。
- 清醒时两个端口的软件状态不同：**port0 的 RTMR0 三条轨全 `disabled`、users=0**（该口当前无设备），而 **port1 的 RTMR1 三条轨全 `enabled`**：`VREG_RTMR1_1P15`（3 users）、`VREG_RTMR1_1P8`（1）、`VREG_RTMR1_3P3`（2）。RTMR1 正是 DP-2 / Ugreen 底座那一路。
- `port1: power_role=[source] sink`：Surface 在该口是 source（向底座/外设供电），AC 仍来自磁吸 Surface Connect（ADP1 online）。故拔掉 USB-C 底座**不会断 AC**，但仍会同时拿掉 DP-2、底座内 USB 设备、RTMR1 轨与底座自身耗电——**不是纯单变量**。若结果改善只能先归到“底座/DP-2/retimer 整条路径”，再细分。
- [Denali 的六组供电](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi#L162-L262)是 GPIO 控制的 `regulator-fixed`，不是 RPMh BCM，也不能把参考时钟的 VRM enable 请求当成这六路供电请求。先前观察的 BCM sleep 字不能判定这些轨的电压或是否阻塞 CXSD/AOSD。下文是已经完成的磁吸供电拔坞对照，不再重复。

### 接线澄清（12 月 10 日，机主口述确认）

Surface 实际接线：**USB-C 扩展坞（Ugreen）**上挂 ① USB-A 口的 **ROG 接收器**、② HDMI 口的 **无头 dummy plug**（形似小 U 盘，仅给 Sunshine 认外屏，**不是真实显示器**）；扩展坞经 PS8830 转接压着 RTMR1 三条轨。另接 **磁吸键盘** 与 **磁吸充电器**（Surface Connect = ADP1）。

DP-2 是扩展坞 HDMI 口上的 **dummy plug**，不是带面板的外接屏。关闭该输出不等于 Type-C 断连；也没有证据表明挂起期间三条供电始终打开。物理拔坞会同时移除转接、显示和 ROG 路径，结果只能先归到整条路径。

### 拔扩展坞短测结果（12 月 10 日）

拔掉 USB-C 扩展坞后 **RTMR1 三组 regulator 报告停用且使用数归零**（`disabled/0u`，与空置 RTMR0 一致）、dummy 屏 DP-2 与 ROG 消失，一次 `deep` **191.83 s**、`6/0 → 7/0`、IRQ205、PSCI 0，触摸正常。结果：**CXSD/AOSD 仍 `unchanged`（0）**，DDR +2438 / APSS +4 / ADSP +3139，`adsp_island` 仍 0。OLED 3.3 V 仍在入睡前 disable、返回后 enable。此轮保持磁吸 AC，BAT1/PMIC 读数标 `full_reference_changed`/`not_both_discharging`，本就不用于瓦数。trace 无 `rpmh_send_msg`（本轮只开 `--panel-rail`，未开 active-rail 过滤），丢失字段全零。

**观测汇总**：这些干预或驱动侧关闭路径未恢复 CXSD/AOSD。回调、软件引用和调节器事件不是实际电压或固件投票读数：

| 候选 | 挂起释放证据 | CXSD/AOSD |
|---|---|---|
| LPASS 时钟（fsgen/WSA/VA/MACRO/DCODEC） | 平台入口前 disable/unprepare | 0 |
| WCN 蓝牙（单独 BlueZ off） | BT 电源回调命中 | 0 |
| WCN Wi-Fi（ath12k + WLAN power-down） | ath12k/WLAN 关电回调 | 0 |
| OLED 3.3 V（VREG_EDP_3P3） | 入睡前 ~0.29s disable 完成 | 0 |
| ROG USB 接收器 | 拔除 | 0 |
| USB-C 扩展坞 + dummy 屏 + RTMR1 retimer 轨 | 拔除，regulator 报告 disabled、users=0 | **0** |

**判断**：拔坞在这次外电测试条件下不足以恢复驻留，不代表扩展坞不耗电，也不能排除其他 Linux 请求或多个条件共同阻塞。没有证据将根因定为 AOP 固件或 PLD。ZFS 内核冻结照旧；未改 retimer 驱动、未关保护、未排整夜。

### 同型号成功样本：先定位恢复驻留的差异

重读 `0376e252eef2480dff550e1421e40e3e46ff9e02` 的[实验分解](https://github.com/geocausa/sp11-suspend-resume-public/blob/0376e252eef2480dff550e1421e40e3e46ff9e02/docs/01-standby-power-cxsd-aosd-pld.md)和[证据复核](https://github.com/geocausa/sp11-suspend-resume-public/blob/0376e252eef2480dff550e1421e40e3e46ff9e02/docs/08-evidence-verification.md)：**未加 PLD** 的 restricted-QCE + WSA 对照实睡 8,721 s、BAT1 37.100→36.670 Wh、约 0.178 W，已达 CXSD 93.47% / AOSD 91.95%。加 PLD 的另一次 4,846 s 为约 0.163 W；约 14 mW 是跨两场次的点估计，不是本机 2.60 W 的解释。短试里 `adsp_island` 仍为 0，却已达 CXSD/AOSD 约 99.96%，所以不能拿 island=0 当成阻塞证据。公开复核未提供原始私有 witness，术语 `deep sleep` 也不能单独证明 Linux 使用 `mem_sleep=deep` 和与本机相同的 PSCI 路径。

原机 ACWake 不重启只读复查：`[deep]` / `pm_test=[none]`，本 boot `0/0`；19 个已绑定的 `qnoc-x1e80100` 实例均报 `state_synced=1`。参考机“QCE 未绑定导致 ICC 未完成同步”的原始前提这里未复现；这不排除同步后仍有有效请求。参考的 WSA 补丁是系统 PM 回调；我们当前负对照先走自然 runtime idle，记录的是所选 CCF 最后引用释放，不能跨轮挪用历史 Q6PRM 成功，也不能当作同一试次的最终 RPMh 状态。已验哈希并重放 WSA 负对照：fsgen、WSA MCLK、TX/VA MCLK、DCODEC、MACRO 的 `clk_unprepare_complete` 均在 `machine_suspend` 前约 0.54–0.66 s；本轮 trace 没有可用于确认 Q6PRM 返回或 `apps_rsc` 最终请求的记录，不能把其他轮的结果拼成同轮因果链。

新增 `scripts/denali-suspend-trace.sh deep NEW_DIR --lpass-rpmh`，只允许 `--arm-check` 或 `--passive-once`、且限定当前 ACWake AArch64 ABI。锁定源码 `q6dsp-lpass-clocks.c` 的 MCLK 与 core unprepare 都是 `void` 并丢弃 Q6PRM 返回值，故 CCF 的完成事件不能排除撤票失败。组合模式记录同轮 CCF、core 1/2、四个 MCLK 的 Q6PRM 原始返回（wire ID `0x30c/0x312/0x314/0x316`，不是 DT index，`rate=0` 为释放），以及常规 RPMh sleep/wake 和 flush/cache 边界。它不触发任何音频操作或挂起。`bash -n`、四条参数拒绝检查、RPMh/readout 共 22 项解析测试已通过；还未做实机 `--arm-check` 或安排挂起。后续先做无挂起注册/过滤和自然时钟转换的正控；若参加一次短测，必须能区分是未调到撤票、已调但返回失败，还是返回成功而可见 RPMh 状态仍不同。无命中、丢失或缓存复用须据实标注，不当作最终票归零。

清醒 45 s 被动试采已通过实机注册与回执校验（`lpass-rpmh-awake.ug7JAhSu/collected`，挂起计数 `0/0` 不变、36 个丢失字段零）：**全部相关探针零命中**，不能验证撤票捕获。当时 FullIO 保活服务仍运行，WSA/VA runtime 状态为 active。准备了显式 `--awake-holder-control` 正控：无其他播放/录音流时调用已部署的 FullIO 守卫，短暂闭合并恢复闲置保活图，保留受保护路径；不挂起，不发送额外固件指令。原先还额外等待输入 `CONTROL`，两次都没有执行回执；随后仍为同 boot `0/0`、FullIO 保活 active。按机主要求去掉该重复交互，显式启用正控后只需 sudo 认证，仍保留音频流、PM 状态和恢复守卫。不能把任一清醒试采当成实测撤票。补核锁定 `q6prm.c` / `audioreach.c`：驱动同步等匹配的响应 opcode，响应为正错误状态映射到 `-EINVAL`、未收到响应是 `-ETIMEDOUT`，返回 `0` 代表驱动接受了匹配响应，不代表测得物理掉电或读到 AOP 最终票。

显式正控首次自动运行被 Sunshine 后台采集（不是用户播放）拦住。核对 PipeWire stream 与 `sunshine.service` PID 后，只暂停该服务、结束恢复。本轮 `lpass-rpmh-control.gXrx9nhy/collected` 已验哈希：FullIO playback PCM 确实关闭，3 s 后仍关闭，随后恢复 `RUNNING`，Sunshine 和 holder 均恢复 active；未挂起（`0/0`）。但所选 CCF 引用在所有快照不变，trace `286/286`、零损失、全是 RPMh 事件；没有 LPASS runtime 状态边沿或 Q6PRM 命中。历史清醒正控看见的 WSA 释放只约 44 ms、发生在最后的 closed 快照之后，不能把历史单次结果当当前可重复正控。先补观察缺口：组合 trace 给音频设备加入过滤后的 RPM usage/depth/child 与返回码，清醒控制快照增加 runtime 状态；不能以没有命中判断撤票成功/失败，不因此关更多设备或安排电池夜。

更新后的清醒回执 `lpass-rpmh-runtime.UD92FoeN/collected` 已验哈希：`303/303`、36 个丢失字段为零，PCM 关闭并恢复、WSA/VA 在关闭及 3 s 后仍 active，FullIO/Sunshine 服务恢复，挂起计数 `0/0`。关闭期 WSA `rpm_usage` 最低看到 `cnt-2`（`dep-0`、`child-0`、`auto-1`），无 WSA 的 `rpm_suspend` 或 LPASS 撤票；后续 `rpm_resume ret=1` 是已 active，不是挂起拒绝。`rpm_usage` 不是每一次引用变化的完整日志，因此不能只凭它认定剩余两个引用的 owner，或外推到实际 `deep`。优先离线核对 ALSA/ASoC 与 device-link 对 WSA 的 runtime-get/put 对称性。锁定 ASoC 源码可对支持该设置的 playback 路径延迟 DAPM 停止；实机 `MultiMedia1 Playback`/`WSA Playback` 的 `pmdown_time` 都是 5000 ms，WSA/VA runtime autosuspend 为 100 ms。配置值本身不证明这两条实时路径都用到延迟，但旧 3 s 窗不足以区分。仅清醒正控扩到 6.5 s，加同 trace clock 的 PCM 阶段标记与限定 WSA/VA `rpm_usage` 的调用栈；它们只归属本窗内的变化，不识别长期持有者。未改任何延时设置。`lpass-rpmh-window.z5VrUdsB` 实际因 Chrome 的 PipeWire 播放流被守卫拒绝，未关闭 PCM、没有数据；备用 `lpass-rpmh-window.HPoIgmF6` 的 sudo 标签过期，未执行。实机仍 `[deep]`、`pm_test=[none]`、计数 `0/0`，Sunshine/FullIO active。补查锁定 `soc-core.c`：系统 suspend 路径在 DAPM suspend 事件前会 `snd_soc_flush_all_delayed_work(card)`，所以即使未来清醒实测发现约 5 s 才释放，也不能把该延迟直接当成深睡高耗电原因。`soc-dapm.c` 在符合条件的 bias OFF 进出点另有 get/put，属于待调用栈证实的候选，并非已归属的引用。

重新验哈希并重放同内核的两轮 `deep`，常规 FullIO 那轮没有 WSA/VA runtime-suspended 事件；加 WSA 自然 idle 等待那轮，两者分别在平台入口前约 0.660 s / 0.538 s runtime-suspended，所选 CCF 撤引用完成，依旧无 CXSD/AOSD。这比继续延长清醒试窗更直接：已知真实 `deep` 可以做到 Linux 侧释放，但该轮未采 Q6PRM 返回。为下一次有条件的单轮取证，`denali-rpmh-votes.py CAPTURE --final-window --with-lpass` 现在分开核验 RPMh 最终重建与 LPASS 边界/返回：记录进入前与恢复后，标出未命中、失败返回、trace 丢失和探针 miss；不将恢复后成功归给入睡前。解析 9+15 项通过，未部署候选。

随后经授权准备外电手动单轮联合取证；`/var/log/denali-lpass-rpmh.bGLiNE7Y/streams.txt` 证实除 holder 外仍有 Chrome PID 7181 的活动输出流，守卫在 trace 启动前以状态 2 退出，未挂起。清醒下对已核对的 Chrome MPRIS 会话调用 `Pause` 后，只读观察 3 s，状态仍是 `Playing`、原 PipeWire 流持续 running；未杀浏览器或绕过守卫。这个状态与用户是否听见音频不同。保留 FullIO/Sunshine active；改进临时启动器的失败说明，下次不必靠状态码猜原因。

再次试验前终止匹配的 Chrome AudioService 后它重生、原流恢复；按机主允许退出冲突的 Chrome 进程，核对只剩 FullIO 保活。联合外电样本 `/var/log/denali-lpass-rpmh.3nOpkeWH/` 已核验 SHA-256：同 boot `99a85961…`、两路外电首尾均 1、`0/0 → 1/0`、实际 `deep` **410.908 s**，PSCI 0、IRQ205；FullIO/Sunshine active。trace `99/99`、分析器丢失/探针检查通过。入睡前 WSA 最后可见 `rpm_usage cnt-3`（不是完整引用账）；WSA/VA 没有 runtime-suspended、所选 CCF 无重建边沿、Q6PRM 三个返回探针均 `0/0` 命中/遗漏，故不是已证实撤票失败。最后一次同上下文 `apps_rsc` 重建再次是 8 wake + 8 sleep BCM，后八个均 invalid、X/Y 为 0；不是全 TCS 或固件最终仲裁。DDR +14,584、APSS +1、CXSD/AOSD 均 0。该外电样本不估耗电。常规配置不会稳定触发想观察的撤票，不能再重复；若继续沿音频方向，只有复用之前已验过的自然 WSA idle 状态（原 opt-in 仅等、不强制）再做联合采集，才可能补上返回证据。不要将等待本身称为功耗修复。

有等待的联合外电短测 `/var/log/denali-lpass-rpmh.SofFdOun/` 已验哈希：同一 ACWake boot、`1/0 → 2/0`、实睡 **450.694 s**、PSCI 0、IRQ205，FullIO/Sunshine 恢复 active。WSA/VA 分别在 `machine_suspend` 前约 0.514/0.389 s 进入 runtime suspended；Q6PRM 在边界前对 WSA MCLK `0x314`、TX/VA MCLK `0x30c`、共享 core 2/1 **都返回 0**，返回后四项 request 也均为 0。trace `359/359`；三个 LPASS 返回探针合计 8 hit、零 miss。最终同上下文 `apps_rsc` 8 wake + 8 sleep，后 8 个 BCM invalid、X/Y 均 0；DDR +24,458，**CXSD/AOSD 仍 0**。这是已观察的撤票成功而非未发/失败；不证明物理关轨、所有 DSP 客户或固件仲裁。已覆盖的 WSA/VA 撤票不足以恢复驻留，不再为它追加短测或长夜。常规配置已在本地与对端恢复、离线求值等待选项为 false；正常 switch 已核对实际恢复到 `xh54ccw…`；有效 `ExecStartPre` 不再含 `--wait-wsa-idle`，PM 计数仍 `2/0`、FullIO/Sunshine active。不改内核、initrd、OpenZFS 或 SSH。

### 音频之后：已保存样本里的非音频差异

只读重放以上两轮的 genpd 首尾快照：GPU CX/GX 四对都报 `off-0`、有软件 idle 累计，因此不能把 `GPUCC state_synced=0` 等同为 GPU 域一直开着；也不能证明整个睡眠中的电气状态。与旧审计一致，**`gcc_ufs_phy_gdsc` 在两轮全部首尾都报 `on`、无附着设备、idle 计数和时间为 0**，而相邻 `gcc_ufs_mem_phy_gdsc` 均为 `off-0`。当前 GCC/GPUCC 均 `state_synced=0`，`3d6a000.gmu` 仍是未独立绑定的 consumer，链路 `available`。锁定源码初始化对已开启的普通 genpd 设置 `stay_on`，正常 provider sync 会清除；这能解释为什么未用域可能保留初始化的 Linux 状态，不证明它在睡眠中实际耗电或阻塞 CXSD。保持内核冻结和禁止强制关域；此线索目前没有可安全验证的单变量开关。

另核对同型号参考 `0376e25` 的完整公共导出：明确标为 `s2idle` 的是短唤醒实验；约 0.178 W 的低耗电轮未公开 `mem_sleep` 读回或 `PM: suspend entry`/PSCI 原始证据。不可把一个实验的模式挪给另一个。历史本机 `s2idle` 的 DDR/APSS 无持续驻留已多次对照，不因该参考重换默认模式。参考 PLD 补丁的回调本身只在 `PM_SUSPEND_MEM` 执行，因此它若实际生效，带 PLD 的试验应走 `deep`；这个源码约束不能反推不带 PLD 的对照使用哪种模式，也不替代运行回执。

UFS 线索只读核查：锁定 GCC 驱动把 `gcc_ufs_phy_gdsc` 定义为可开关域（`PWRSTS_OFF_ON`），GDSC 驱动初始化和状态切换时会读硬件状态；已用的 genpd `current_state` 只报告软件状态。本轮没有找到可用于整段睡眠的受支持硬件回执，也没有在公开同型号档案找到该域首尾读数，不能拿启动或清醒读数外推到睡中，不做裸 MMIO。实机运行 `scripts/denali-ufs-domain-check.py` 证实索引 12/13 的消费者只有 disabled UFS PHY 和 UFS host；早期参考树还有 disabled ICE 引用，当前 DT 没有，已修正检查器允许已知旧布局、仍拒绝新增或启用的消费者；单元与真机只读检查通过。

功耗不要只用 CXSD/AOSD 判因：同一台设备更早的电池/eDP-only 36 min `deep` 调查中，CXSD/AOSD 也为零，但 BAT1 首对样本只下降 0.230 Wh（带清醒边界约 0.38 W），且 APSS 时长与 OS 实睡相符。那次内核、USB/DP 和起始电量均不同，又只有一次短样，不是达标或匹配 A/B；它说明目前无法用两个驻留计数解释 2.60 W 的量级。下一步离线对表旧短样、两次高耗电电池夜的边界及已知拓扑；尤其不要把外电拔坞的零驻留改善当作拔坞不省电的证据。没有新候选或有区分力的电量对照，就不新增短测或长夜。

### 电池实耗对照：先分清拓扑和计量窗口

| 样本 | 配置与外设证据 | 电量边界与限制 |
|---|---|---|
| Next24 36 min 摸底 | 更早内核/存储栈，eDP-only，唯一外接 USB key 已拔，受保护 PCM 已关闭；不是当前 ACWake。 | OS 2,173.268 s；BAT1 25.690→25.460 Wh（首对样本约 0.38 W）。醒后约 30/60 s 又读 25.340/25.210 Wh；后两点混有清醒耗电和表计更新，不能补进睡眠。CXSD/AOSD 0。 |
| 11 月 30 日高耗电夜 | `7.4.0-rc4-Surface` + ZFS，正常 FullIO 关闭，非 ACWake；机主确认没插 ROG。现有记录不足以确认当时 DP-2 dummy／扩展坞的实际状态，标未知。 | OS 24,300.862 s、BAT1 47.520→30.990 Wh（100→65%，约 2.45 W）。不拿满电读数和不同启动组合做外设 A/B。 |
| 12 月 8–9 日 ACWake 高耗电夜 | 哈希原件回放：eDP enabled、DP-2 connected、两路 AC 均离线，机主确认 ROG 插着。 | OS 35,913.638 s，BAT1 36.660→10.710 Wh（75→22%）。采样距内核入口约 13.68 s、首次醒后约 56 ms；PMIC 首样 47.344 Wh、醒后 11.111 Wh。两个起点不同，不能用 PMIC 计算或校正 BAT1 的瓦数；但 BAT1 用的是同源且两边均放电。 |

清醒只读预检仍 100%（BAT1 和 PMIC 均 48.110 Wh，磁吸两路 online）、DP-2 connected、ROG 和 FIDO key 枚举。此时重做短样会再碰满电平台；不主动放电或改变拓扑。若要测量此前外电试验没回答的「移除整坞是否降低整机功耗」，可在机主正常用到中段电量后、同一 ACWake 且电量计离电稳定时，做约 20–30 min 的一次电池 eDP-only 筛查：只把 hub + dummy + ROG 作为一组拿掉，其他恢复条件不变，记录实际 USB/DP、两路外电、BAT1 睡前与第一份醒后样、后续稳定样分别保留。20 min 时 2.60 W 与 0.38 W 的预期能量差约 0.74 Wh，3 min 时仅 0.11 Wh；需排除满电、AC 边沿和多源误拼，且单次筛查不是匹配 A/B 或整夜达标。若仍是高耗电量级，停止继续拆分这一组；若确实下降，再做等条件单变量复核，不以 CXSD/AOSD 是否增加作为该实验的唯一门槛。

第一次纯电拔坞试采由机主在睡中拔了 FIDO Key 后返回；`/var/log/denali-battery-screen.qkkv1Qjl/` 哈希通过，实睡 681.962 s，首尾 USB `1-1` 消失，wake IRQ 137（PDC 61 `dp_hs_phy_irq`），不是记录到的开盖 IRQ。锁定内核 `drivers/usb/dwc3/dwc3-qcom.c` 明确在 host suspend 处理 USB2 断开/远程唤醒：对 HS/FS 在 D+ 配下降沿唤醒，控制器 suspend 同时关闭其一组时钟。实机两组 glue `a600000.usb`/`a800000.usb` 的 `power/wakeup=enabled`，xHCI 和根 hub 目前为 `disabled`。因此 `dp_hs_phy_irq` 的 DP 是 USB2 D+，不是 DisplayPort；回执符合保留 PHY 唤醒检测，不能从它推导 xHCI/整个 USB 栈睡中一直运行或证明瓦数来源。该轮不算功耗筛查，也不重开 ACWake 的磁吸验收项。重测守卫要求认证后在清醒态拔 Key、仅根集线器时才报 ready，睡眠中不再插拔。

**无 USB 外设的纯电 eDP 筛查通过取证**：`/var/log/denali-battery-screen.0eIofjD9/` 哈希通过，同 boot 一次 `deep`、`3/0 → 4/0`，实睡 **1,849.123 s（30 min 49.123 s）**，首样距 exit 约 0.275 s，首尾两路 AC=0、DP-1/2 disconnected，四个 USB 根集线器相同。开盖 IRQ205，FullIO/Sunshine active。首对采样窗 1,862.32 s，清醒边界约 13.20 s；BAT1 **41.500→41.280 Wh（−0.220 Wh，区间约 0.43 W）**，PMIC 单独记为 **41.856→41.375 Wh（−0.481 Wh，区间约 0.93 W）**，不得拼接或平均两套。醒后 30/60 s BAT1 41.160/41.020 Wh，PMIC 同报 41.375 Wh；均仍离电，后两点带清醒耗电，不补计到睡眠。APSS 累计 +35,503,908,857 ticks（19.2 MHz 下约 1,849.162 s），DDR +18,714，CXSD/AOSD 仍零。结果复现同配置下可以同时『零 CXSD/AOSD + 较低短样耗电』，但不可把它与此前不同电量/时长的 2.60 W 直接算成拔坞省电量，更不等同于整夜过关。机主接受已实测的两个结果：有坞长测高耗电，无外围设备时短窗耗电下降。不再追加有坞/无坞瓦数基线，不追查 USB 唤醒。**后续先以 CXSD/AOSD 实际进入为门槛**：没有能解释或改变驻留的具体候选，不重复挂起；有候选时，短试优先验证两项累计驻留是否有实质、可复现增长（不是只看计数 +1），同时核对 APSS、同一 boot 和正常恢复。达到这一步才重新安排电池长测；0.43 W 不替代驻留验收，公开同型号无 PLD 约 93%/92% 是参照，不是要求立即达到的硬阈值。

下一步只读区分两种 Linux 侧约束：一是类似公开对照机的 ICC 启动保底，二是即使同步后仍存在的实际请求。实机 19 个 ICC provider 及 `17500000.rsc:power-controller` 均为 `state_synced=1`；锁定 `rpmhpd.c` 中 `rpmhpd_sync_state()` 单独清除每个 ARC domain 的未同步钳位，这既不是 GCC/GPUCC 的 genpd 同步，也不是 ICC floor。锁定 `rpmh.c` 的 `rpmh_flush()` 明确分两步：`flush_batch()`（包含现有回执中的 BCM 批次），随后才遍历单资源 cache，按有效条目提交 sleep/wake。因此不能让现有 8 个空 sleep BCM 替代对 ARC 和其他单资源请求的核查。先离线对照旧正常/WSA-wait 两份完整 RPMh 时间线、可读的 `interconnect_summary` 和 RPMh domain 快照，找可指名的保底或持有者；未见写入区分为『未观测』而非『零票』。若缺 debugfs 权限则等下一次真实需要 sudo 的采集，不为静态快照安排一轮睡眠，也不强关域或改 USB wake 配置。

两份私有回执已离线复验哈希，并把整个 `rpmh_send_msg` 时间线按 CMD DB 地址组和 `machine_suspend` 边界分开：正常 `3nOpkeWH` 是 11 sleep + 11 wake，等 WSA `SofFdOun` 是 69 + 69，全部是 `apps_rsc` 的 BCM (`0x5xxxx`)，**两个窗口都没有 ARC (`0x3xxxx`) 指令**；采集器本来就筛掉 active-only 指令。两份确实出现非零 SH1 sleep 字，但 `0x607bc753` 在正常试验恢复后，`0x60128753` 在 wait 试验入睡前的普通 CPU idle 刷新，最后一次同上下文重写里 SH1 和其余七个 BCM 都是零/无效。不能按日志里出现的最大 sleep 数判因。首尾 ICC summary 确认残留的四个大 `*.pmu` 请求绑定 `qcom-bwmon`（LLCC 和 CPU 带宽采样），HAMOA DT 四者均是 `QCOM_ICC_TAG_ACTIVE_ONLY`（实测 tag 3，AMC+WAKE，不是包含 SLEEP 的 tag 7）；不能当成最终 sleep 票，也没有依据解绑。历史快照保存 CPU/GDSC 状态，却没保存逐个 RPMh ARC genpd 的 `current_state`、性能状态和设备成员。锁定 `rpmh.c:is_req_valid()` 仅提交 sleep/wake 两者均有值且不同的单资源条目；相等或一侧缺省会跳过，所以『完整 trace 没写 ARC』也不能推出没有有效约束。下一次有真实授权时，用**不挂起**的只读 RPMh domain 清单查有无具体 Linux 消费者/启动钳位；若只有清醒态状态而无法建立入睡时序，不能据此启用干预。

实机只读快照 `~/.local/state/denali-sleep/rpmh-domains.c0upbyeD/` 双哈希通过（boot `99a85961…`，`4/0` 首尾不变）。`lcx/lmx`、ADSP 的两个代理设备及 offline CDSP 的 `cx/mxc/nsp` 代理没有显示为活跃持有：`lcx/lmx/mxc/nsp` 为 `off-0`，五个代理设备为 suspended/0。`mx` `on/0` 有 OLED DP PHY `aec5a00.phy`（unsupported RPM），`mmcx` `on/320` 的活跃消费者包括显示。`cx` 清醒 `on/256`，串口消费者是 128/64，其根域还确实挂着整组 GCC 子域。**新的可指名链路：** 无消费者的 `gcc_ufs_phy_gdsc` 确是 `cx` 的直接子域，清醒态 `on/0`；此前两次挂起的首尾同样 `on` 且无 idle 记账。锁定 `gdsc_register()` 接到 GCC 的父 PM domain；`genpd_sync_power_off()` 当 `sd_count > 0` 会在调用 `rpmhpd_power_off()` 之前返回，后者本会 `rpmhpd_aggregate_corner(pd, 0)`。因此如果该子域的软件 on 在 noirq 持续，它本身就足以挡住 Linux 的 CX 关域调用，**但还不是硬件 CXSD 的因果证明**：清醒态还有 USB/PCIe 兄弟域为 on，固件实际票和状态不在快照中。后续重点是定位未同步的 provider/子域和系统休眠边界，区分哪些子域实际走了关域、哪些只是启动遗留；不强关任何域，不解绑 GCC/USB/存储。

继续核查全量 GCC 子域：并非 UFS 单点。快照有 15 个 GCC 子域 `on`，其中 **7 个无设备成员**。按锁定 `gcc-x1e80100.c` 的 onecell 表、`qcom,x1e80100-gcc.h` 的编号和实机 DT 三方核对，七域的唯一引用均为 `disabled`：13 `gcc_ufs_phy_gdsc`（UFS host；相邻 12 `gcc_ufs_mem_phy_gdsc` 才是 UFS PHY 节点且为 off），14/15/18 `gcc_usb20_prim_gdsc`/`gcc_usb30_mp_gdsc`/`gcc_usb30_tert_gdsc`，19/20 `gcc_usb3_mp_ss0/1_phy_gdsc`，26 `gcc_usb_2_phy_gdsc`。当前 GCC/GPUCC 均 `state_synced=0`；两者唯一非 active 的消费者链接均是 `3d6a000.gmu` (`available`、无独立 driver，`waiting_for_supplier=0`)。锁定 `of_genpd_add_provider_onecell()` 会在已有 platform device 上注册通用 callback，不是 GCC 驱动忘写 `.sync_state`；driver core 的 managed link 未 active 时会推迟同步，回调本会清 `stay_on` 并尝试自然关未使用域。组合证据将方向从『单独关 UFS』改为『对照 GCC provider 同步及七域是否自然释放』。kernel.googlesource 的正式 v7.3 `pmdomain/core.c`（SHA-256 `dd5f8134614f54af96c0d2fba04bc1b8e7e6d04659f124b0a917d089d25f9abe`）已有同样的初始化保留和 `sd_count` 拒绝，不能说是 rc4 新引入；公开 unified13 低功耗回执没有可比的七域、GCC sync 或 CX noirq 数据。因此仍不能排除相同 Linux 状态却能由固件进入 CXSD，也没有由此得到可在冻结内核上安全启用的修复。不要用全局 sync timeout、强制删 link 或直接关域来冒充上游 GMU 生命周期修复。

进一步核准：同版源码语义、`pd_ignore_unused` 和没有独立 GMU driver 都不能证明参考机的 `state_synced` 或七域状态与本机相同。`genpd_sync_power_off(cx)` 在 `sd_count > 0` 时先返回，后面的 `state_idx` 检查不能绕过这条规则。

锁定 `tcs.h` 的状态编号为 **0=SLEEP，1=WAKE，2=ACTIVE_ONLY**。原跟踪覆盖 sleep/wake TCS 重写，但没有 active-only；单资源 cache 的 sleep/wake 等值或不成对也不会重写。`--arc-active` 保留原滤镜并补 ARC active-only TCS 及 `rpmh_write`/`rpmh_write_async` 的单命令请求与返回：可区分本轮 Linux 曾提交哪个 ARC corner、是否写到 TCS，与没有观测到某条请求。`--with-arc` 只报告 `suspend_enter` 至固件交接前的事件并检查 trace/probe 丢失；不是有效票快照、固件 ACK 或驻留验收。旧的 Rex 启动命令漏了 sudo、也漏了配套 snapshot 文件，实机未生成回执，挂起计数仍 `4/0`；不能当作已经跑过的真机试验。修正版经 Bash 检查及 10 个 RPMh 读回单测，从 `arc-attended.Uim73ixs` 等待实机认证，先走 `--arm-check`，再独立保存一次被动诊断（非瓦数试验）；只有终端显示 ready 时才由机主合盖。即使获得 ARC 请求，仍须有候选在实机 `qcom_stats` 首尾令 CXSD/AOSD 累计驻留实质增加、且正常唤醒并复验，才视为目标完成。

### 已完成 ARC 定向采集（当前 ACWake，不改配置）

`/var/log/denali-arc-votes.q1XQ5bDK/` 的 `SHA256SUMS` 验证通过；同 boot `99a85961…`、`4/0→5/0`、外电及 USB 拓扑首尾相同，`deep` **195.937 s**，PSCI wrapper 返回 0、`gpio_keys` IRQ205，FullIO/Sunshine active。Trace `110/110`，两 API 探针 10/27 命中且无 miss（含滤除及边界外调用），flush 探针 5/0。最终 `apps_rsc` 重写仍是 8 sleep + 8 wake BCM，flush 返回 0；CXSD/AOSD 计数和时长仍为零，DDR +7803，APSS 总时长因起点开放而不可差分，但最后一段闭合区间约 195.928 s，与 OS 实睡对应。不据满电表推算功耗。

- `mmcx.lvl` 先报 corner 1，随后在 `dpm_suspend_noirq` 结束前降为 **0**；`mx.lvl` 同一边界也降为 **0**。两者均有 active-only TCS 写、active/wake/sleep 三类 API 返回 0。等值的 sleep/wake 缓存对不另写是已核对的路径，不等于拿到了固件 ACK 或电压实测。先前怀疑『显示/MMCX 最后仍维持高 corner』在这轮未成立。
- **`cx.lvl` (`0x30000`) 在完整 trace 中没有 API 事件，也没有 TCS 写。** 这不是『CX 投了零票』，而是这轮没观测到 Linux 更新它。结合 `gcc_ufs_phy_gdsc` 首尾仍是 `on`、Usage/Rejected 均 0，以及其作为 `cx` 子域的静态规则，优先保留『软件子域阻止 CX 走关域路径』，不把缺失事件解释成读到了入睡前实际票，更不单独归因 UFS。
- 这次诊断已完成，不重复做。若要把 GCC/GMU 路线推进成**修复**，可验证的前提是让真实 GMU 消费者正常绑定、GCC/GPUCC 自然完成同步，并看到闲置子域自然释放，再检验 CX 与两项固件驻留。这需要独立确认内核/恢复栈可变更；冻结约束内没有已验证的等价运行时开关。另一条不改变系统的线索是寻找同型成功样本的 GCC/CX 时序凭证，缺失则明示；不借全局强制 sync 或裸寄存器触碰来填补。

本轮重查公开 archive：HEAD 更新至 `289d4a820760059494134a77af2be3308713d04e`。[新增 Ultimate v2 记录](https://github.com/geocausa/sp11-suspend-resume-public/blob/289d4a820760059494134a77af2be3308713d04e/docs/09-ultimate2-current-baseline.md) 确认**现在运行的** `7.3.0-sp11-ultimate2+` 选 `[deep]`、保留 restricted QCE/WSA/PLD，但明确本次未做全系统挂起或过夜测试；历史低功耗数字仍是另一组合。新归档的 5 个补丁是输入唤醒、Wi-Fi、触控和 lid 唤醒路径，不补历史低功耗样本的 GCC/CX 状态、PSCI 或 ARC 请求回执。`2b5b24608` 把外电约 30 s 的周期描述成 SoC 短退出伴随 PDC70 假开盖边沿，并采取禁用开盖源，不能当作本机 CXSD/AOSD 修复；不牺牲已验收的开盖路径。

### 新上游与异机反证：同步是候选门槛，不是驻留修复

12 月 11 日核对 kernel.org 正式 tags：主线仍 `v7.4-rc6` (`c189fca927b9…`)，新 `next-20261209` (`0e01c5826b37…`)。从官方镜像取实际文件，对比 `next-20261208`：`a6xx_gmu.c`、`adreno_device.c`、`msm_drv.c` 以及 `rpmh.c`、`rpmh-rsc.c`、`qcom_stats.c` 均逐字节相同；未解决已记载的 GMU 拆卸边界，也没有新的拒绝者读回。不从标签日期推断整棵树无变化，未构建。另核查 [GPU stale RPMh 修复 `d9108bfdb746`](https://github.com/torvalds/linux/commit/d9108bfdb746edacdb05bd27959a4ae63c6c7f3f)：锁定 rc4 的 `a6xx_rpmh_stop()` 已有反转后的 `!test_and_clear_bit(GMU_STATUS_FW_START, …)`，普通 GMU shutdown 在该调用前已有 CM3 reset；没有漏掉这两处上游代码，亦不能反推全次运行没有 GPU 固件余票。

[Inspiron 14 Plus 7441 异机实测](https://github.com/omacom/omarchy/discussions/12441#discussioncomment-18581854) 的作者报告让七个 provider 完成同步后，29 分钟纯电约 0.90 W、CDSP 可休眠，但 CXSD/AOSD/DDR **仍是零**。它原本还卡四个 ICC 和 RPMhPD，而本机 ICC/RPMhPD 已同步且 DDR 能进，不能直接移植或推断 Denali 结果；只作为『同步成功并不足以保证 SoC 驻留』的独立反例。不要照抄强制同步。完成审计仍必须是**本机、同一可用配置、明确的手动 `deep` 边界中 cxsd/aosd 两者的累计 ticks 实质增长，且能重复并恢复**；ARC、同步和 watts 均仅用于定位。已完成回执 `q1XQ5bDK` 的两项 ticks 增量均为 0，没有完成证据。

机主随后明确允许测试机继续做内核实验，不再把先前冻结当成阻塞条件。第一候选以**当前 ACWake 源、触摸和 FullIO 补丁为基线**，只追加仓库既有 GMU 绑定与生命周期补丁，不切整版 Next。原生 AArch64 touched-object + 两组故障路径测试通过，回执 `gmu-acwake-build.yfgv4uyY`（两核、54.8°C 峰值）。首次试编的真实内核对象已通过，失败是旧测试桩缺 `GPUBUSYIGNAHB`（锁定 XML 的 bit 23）；补测试桩后已重跑通过，不是删测试或修改 GMU 行为。

独立 release `7.4.0-rc4-Surface-ACWake-GMU` 正在以 `denali-gmu-acwake-payload.service` 在 Surface 做 `--no-link` 全量构建和 payload 检查，私有回执 `gmu-acwake-payload.f5xYeOzm`；不安装、不替换默认内核。新 Nix 选择开关 `surface.devices.denali.power.gmuBindingTrial` 默认关；实验模式使用同 pin 的 OpenZFS 重新匹配模块 ABI（不升级 ZFS 源），并为同一 ABI 生成本来的 native touch/QCE/ICE/温控 DT 组合。选择断言已通过求值，尚未对实际 host 配置构建／验收。下一门槛是 payload、完整实际 host 闭包和恢复预检；后续实机依次检查 GMU bind、GCC/GPUCC 自然同步、七域状态，再看 CX 和 CXSD/AOSD，不以中间门槛当作达标。

测试源码 `178e571c5937924acd284caf59bf4cf89e8de165` 已通过校验过的 Git bundle 同步到 Surface（未 push）；两端从各自现有 Git repo 按同一 rev 取到相同 NAR hash `sha256-MoWIeuh/XwrIzcHTXOJLpjRRrgfDt8gwniE/qjjxAU8=`。`flakes` 只在真实 Surface host 启用试验，`surface` 单个锁节点临时用各端本地同提交的 `git+file` 来源，未改变公开输入声明或其它输入。Surface 已求得真实 `.#surface` toplevel `8lpiqhmg…`（未构建/未部署），dry-run 明确复用正在构建的 kernel drv `lqdggyg…`，OpenZFS 仍 2.4.99、`stateVersion=27.05`、同 OLED DT 名和 ACWake 启动参数。运行态/booted/profile 仍 `xh54ccw…`，Gen 30 profile 仍 `pijyxrdr…`，ESP 剩 426 MiB；还需确认实际 EFI 文件及独立救援可用，不能仅凭 profile symlink 宣告恢复预检已过。旧 host/锁副本在 Surface 私有 `gmu-acwake-source.9LnxLLwK/`。独立 payload 尚在跑，不并发启动整个闭包构建。已注册 Surface 用户侧 `denali-gmu-acwake-host.path`，由 payload 的持久 `SHA256SUMS` 关闭写入触发；`denali-gmu-acwake-host.service` 先验 payload 哈希/退出码、实际 `.#surface` 的精确 toplevel drv、原启动代、外电和温度，再只 `nix build --no-link` 整机闭包。若 payload 失败则不启动编译；不会自动安装、切换或重启。私有回执 `gmu-acwake-host.p9EIm9U2`。回退检查的 Rex 标签独立等机主 sudo，尚无 EFI 文件回执。

随后 payload 和主机闭包均通过；`f5xYeOzm` 的原生 payload 回执验 SHA、exit 0，包含原 ACWake 与候选 OLED DTB 字节对比和 `msm.ko` 的 GMU alias。EFI 只读回执也验 SHA：当时启动菜单仅留 Gen 31–38，Gen 30 profile 虽在却已被 8 项上限挤出菜单。其已验证旧代的五个 boot 组件仍完整；配置上限提高到 10，使下次正常安装能重新生成 Gen 30 并同时保留 Gen 38，ESP 还有 426 MiB。带新上限的实际完整闭包另行构建通过（`4m63yl57…`，私有 `preserved-host.SHA256SUMS`），包含相同候选 ABI 下的 `msm`、ZFS、原生触控和 initrd。普通 `nixos-rebuild switch --flake .#surface` 的认证标签已打开，机主明确不以 Gen 30 或独立救援文件作为本次试验门槛，有需要用 Live CD。安装流程已简化为校验预构建闭包、执行普通 switch、确认新 GMU EFI 启动项存在；随后可直接人工重启，不等 Gen 30 回执，也不为撤回已构建的保留上限增量重新构建。未当作已部署。

**GMU 实机 A/B 已完成，GCC/CX 因果链验证，但对 CXSD/AOSD 不充分。** 安装回执双校验、exit 0；新 boot `a0d71b85…` 的 `booted/current` 均为 `4m63yl57…`，`adreno_gmu` 真实绑定，GCC/GPUCC `0→1`，七个无消费者的域均自然变为 `off-0`（第一次认证后未及时合盖的快照可作为清醒证据，不能作为挂起试验）。正式回执 `/var/log/denali-gmu-residency.wC3YDLLa/` 哈希通过，实睡 **142.776 s**，PSCI wrapper 0、IRQ205 开盖、FullIO/Sunshine active、trace `100/100`。这次入睡前新增观测到 `cx.lvl` active-only corner 0 实际写到 TCS，active/wake/sleep API 全 0，最后一次 flush 返回 0；醒后 corner 5。APSS +2,741,360,943 ticks、DDR +2618 次，**CXSD/AOSD 次数和累计 ticks 都还是 0**。所以『无法提交 Linux CX 释放』确实是测试前的区别，但解除后并不足以进入两项固件状态。下一项有区分力的是**同一 GMU boot 叠加一次已验证的 WSA 自然停钟门槛**，不是单独重做旧 WSA 对照：旧 WSA 成功释放时尚无 CX 释放，本轮有 CX 释放时没启用 WSA 等待。配对时要同时证实 CX 释放、四笔 Q6PRM 释放、两项驻留及恢复；若继续为零，不再尝试这两个单项的重复组合。

GMU+WSA 首个联合实机回执 `/var/log/denali-gmu-wsa.nImKzUba/` SHA 验证通过：同一 GMU boot，在线开启 WSA 等待，CX corner 0 写入及三条 API 返回 0，WSA 两笔 MCLK/两笔 core 释放均返回 0。OS 仅实睡 **52.969 ms** 就提前返回，首 IRQ168（PDC60，USB2 D+ `dp_hs_phy_irq`），其后 137/205 并发；不认定具体物理事件。两项固件计数都从 0 到 1，CXSD +761888 ticks (~39.68 ms)，AOSD +732304 ticks (~38.14 ms)，首次证实进入，但不足以验证持续、可复现驻留。已关闭当时的重试标签，服务 inactive。之后机主手动复现（`oCaOnBhG`，双回执 SHA 均通过）：实睡 32.221 ms，USB 拓扑未变，同样先 IRQ168、再 IRQ137、最后 IRQ205；CXSD +423760、AOSD +394592 ticks。实机 DT 将 PDC60/168 对应 `a800000.usb` 的 USB2 D+，PDC61/137 对应 `a600000.usb`；两者当前是 `runtime_status=active, control=on, wakeup=enabled`。机主重新授权一次远程挂起以对照提前唤醒；试验只通过两个已指名 DWC3 父设备的标准 `power/wakeup` 属性临时关闭其唤醒许可，dmesg/PDC 不直接写、不动 USB 供电或其它源，保留磁吸、键盘开盖及电源键；退出恢复两属性并留回执。USB-only 对照 `/var/log/denali-gmu-wsa-usb-wake.XFHJrwxe/` 验 SHA，两个属性采集时均 disabled、退场均 enabled；USB IRQ 未出现，仍仅实睡 11.451 ms，首 IRQ205 是 TLMM GPIO2 `gpio_keys`，对应 DT `switch-lid`，不是另一个 IRQ229 `pmic_pwrkey`。CXSD +509 ticks、AOSD 不变。由此把 lid 线作为另一个提前唤醒源，尚不能说是物理盖子动作或证实遥测诱发。下一次短暂把 `gpio-keys`（盖子和音量键）加入同轮许可对照，先验证独立 PMIC 电源键仍 enabled，盖子保持打开，由机主用电源键醒后恢复三个属性；不改长期策略。

实机回执 `/var/log/denali-gmu-wsa-input-wake.hBLCOAi5/` SHA 通过，同 boot，`deep` 372.982 s，IRQ229 `pmic_pwrkey`，PSCI 0，363/363。CXSD +23528 / +5,473,831,343 ticks（285.095 s，76.44%），AOSD +3502 / +5,367,363,136 ticks（279.550 s，74.95%），DDR +23557 / 306.214 s；APSS +7,173,453,981 ticks。录得 CX active 写 0 和三类 API 成功，四个 LPASS 释放与醒后四个恢复请求均成功。三个临时 `power/wakeup` 均恢复 enabled，USB 首尾不变，FullIO/Sunshine active。首次有实质驻留，非短瞬间；仍需等条件复现才算持续、可复现验收，临时屏蔽也不是永久唤醒策略。

**仅电源键试验已通过一次有操作的验收。** `/var/log/denali-power-key-only.NugDcHGp/` 哈希通过，同一 GMU+WSA boot `a0d71b85…`；临时 logind 配置令三种 lid 策略均 ignore、短按电源键仍 suspend；USB 双路和 `gpio-keys` 唤醒许可暂关。logind 首尾均为短按电源键，唯一 trace wake IRQ229 `pmic_pwrkey`，实睡 229.884 s；机主确认期间操作 USB、磁吸供电线、Type Cover 都没有唤醒。CXSD 191.511 s（83.31%），AOSD 188.190 s（81.86%），三处许可和 logind 原设置醒后恢复。这与之前 372.982 s 的样本共同复现分钟级驻留，但不代表长期配置已部署。机主同时观察 USB 外设灯仍亮：唤醒许可不切 VBUS；实机清醒态 Type-C port1 显示 `[source]`，port0 显示 `[sink]`（不代表睡中方向或电流）。未测外设是否由 Surface、带电坞或其它电源供电，亦未测对 BAT1 的贡献；机主明确不以功耗为判据：无源坞的灯必须灭，两个 USB-C 睡中只受电、不向外设供电，醒后恢复双角色；睡中可在两路 USB-C 和磁吸之间换充电且不中断。清醒 `dock-vbus.vycH0eDL` 验 SHA，背后的 USB2/SS 伴随端口 `disable=1` 后灯仍亮、Type-C port1 仍报告 source，结束两个 disable 恢复 0。不能用 xHCI PP / 枚举冒充 Type-C 电源切断。

标准只读 UCSI 回执 `ucsi-cap.kp9bT1So`、`ucsi-cc.2vEuIGtN` 验 SHA：全局 attrs `0x4544`（bit0 Disabled 未声明）、optional features `0x0004`；两口能力 `0x7fe7`/`0x7ff7`，均 DRP/source/sink。支持给自己充电并不等于支持在已连接或无 partner 时固定 Rd。USB-IF UCSI 3.2 §6.5.8 / §6.7.1 将 SET_CCOM 单列为可选，并用 optional bit0 表示支持；实机 bit0 为 0，且协议实际版本仍未知，不能默认有该命令。锁定 Linux 只提供 `.pr_set` 的协商换向 (`SET_PDR`)，无 partner 会拒绝，没得到 PD 操作模式还会 reset connector；不能用它替代两口各自的睡眠受电策略。不要猜测命令、把关数据口做成永久设置，或把有线充电端口切换已经验收。尚需证实可逆的固件供电接口；不改变本机配置。

### 双口 VBUS：固件路径调查与验收门槛

机主确认可接受睡眠期间连 USB-C 充电输入也关闭；不要拔插外设来实现关闭、不要用灭灯代替断电。目标是本机两口随 `deep` 关闭供电、睡中插手机不充电且不唤醒、独立电源键唤醒后两口自动恢复。若手机主动反向供电，应关闭它的反向模式再验。已有 `dock-vbus.vycH0eDL/` 是失败的端口断电对照（`disable=1` 但仍 source/亮灯，醒后恢复无关）；`NugDcHGp` 是成功的电源键唤醒回执，**没有证明 VBUS 关闭**。分层验收：可逆实现缺；睡前已插设备实际断电缺；睡中两口分别插手机而不充电、不唤醒缺；正常醒后两口恢复缺。

[Microsoft 官方 USB 端口管理](https://learn.microsoft.com/en-us/surface/manage-usb-ports-on-surface) 的表 1 包含 Snapdragon Surface Pro 11：SEMM USB-C 策略可区分仅禁数据，以及 `USBPortHwDisabled`（禁数据/显示/Power Delivery），说明厂商提供更低层的管理入口；文档是 UEFI 管理策略，未见 Linux 运行时、按睡眠状态切换或无重启恢复的接口。不能据表推定实测 VBUS 为零，也不在本机注册 SEMM 或改 UEFI。核对 kernel.org 最新 `v7.4-rc6` 与 `next-20261210` 实际 `ucsi.c`/`ucsi_glink.c`：两者仍只有 `.dr_set`/`.pr_set`，未加按系统挂起关闭 VBUS 的回调；不因这个问题盲升内核。实机无 `usb_role` class 设备及 DT `vbus-supply`，两颗主机可见 I²C `ps883x` 是信号 retimer。DWC3 `VBUS_VALID` override 是逻辑会话信号，不是外部 5 V 输出开关。UCSI 3.2 `SET_USB` 是数据模式，`SET_POWER_LEVEL` 是可协商功率上限，不是物理断电。固件 Disabled 未声明的情况下不发试探性私有命令，不修改正在运行的有效睡眠配置。

另核对[微软官方 Surface Pro 11 更新历史](https://support.microsoft.com/en-us/surface/updates/surface-pro-11th-edition-update-history)与实机 DMI：本机 `175.449.235` 已等于所查到的 Snapdragon 2026-10-30 版本 `175.449.235.0`。该发布说修复睡眠耗电增加及随后休眠/重启、提高低功耗空闲时间，但未声称 USB-C VBUS 在睡眠中切断，也未给运行时控制。页面的 12 月 1 日更高日期条目针对 Intel，不适用于本机。Windows Modern Standby/USB selective suspend 文档也不保证本型号双口断电；没有同机同坞实测，不能说保留 VBUS 是 Linux 独有或 Windows 已解决。下个有区分力的输入是**现成**同机 Windows/同型号相同固件的插入与已连接配对，或厂商提供可逆的运行时控制；不为对照重装或升级固件。若对照发现 Windows 能切，继续追 OEM/固件握手；若 Windows 也不能切，只说明默认行为不是 Linux 独有，不否定硬件开关的可能性。

已实读协议，不再用文件名或 Type-C/PD 版本猜测：`ucsi-ppm.sjmjVNsQ/` 哈希验过，标准 GET_CAPABILITY 的 PMIC GLINK READ_BUF 回包有四个独立长度 64 的 `{version=0x0120}`，属性 `0x4544`、optional features `0x0004`。探针只采头部 opcode、长度和 version，退出清除。核对 [UCSI 1.2 §4.5.8、§4.6.1](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/usb-type-c-ucsi-spec.pdf)：`SET_CCOM` 只有 Rp-only/Rd-only/DRP，3.2 的 Disabled 编码在 1.2 是保留位；且本机 bit0=0，1.2 明确规定返回 Not Supported。于是标准 `SET_CCOM` 路径可排除，不是少写一个 Linux sysfs 开关。可继续的非标准路径是离线核对同版本 Surface Windows 驱动的电源状态回调是否还有独立 TCPC/PMIC 调用（不是把 UCSI 命令试遍）；本地 Downloads 未找到对应 OEM MSI 或驱动二进制。已取得官方 MSI，开始离线分析；用户允许有依据的固件实验，不要求把固件排除。

- 输入 `SurfacePro11_ARM_Win11_26100_26.094.41119.0.msi`，SHA-256 `8b299016027a4a87f50cf168f69ca1fb8dedc9a0612fcd6cff89b9bc64135ec2`。私有工作目录 `~/.local/state/denali-sleep/msi-vbus.FgSUThmG/`：用 `msiinfo export <MSI> File` 映射 CAB 项，再用 `7z x -tCompound -so <MSI> cab1.cab` 和 `7z x -tCab <CAB> -o<private-dir> @<ids>` 按 ID 提取并逐项匹配 MSI 声明长度；`selected.SHA256SUMS` 保存独立输出哈希。未上传二进制。
- `UCS0.bin` 是 `qcusbcucsi8380.inf` 的 `ACPI\\QCOM0CA4` 资源配置，不是待刷的端口固件。其 TLMM175/186/188 与 Denali DT 的 RTMR1 1.8/3.3/1.15 V 匹配，不能当成 VBUS GPIO。`SurfaceUcmUcsiHidClient` 对接 HID UCSI PPM；D0 回调字符串不是独立断电路径的证据。
- `qcadsp8380.mbn` (`921870a8…`) 含 `PmicTccPlatform_Schg_PDPhy_R1_HandleCommandSourceVbus` 及物理设压、关闭 VBUS 后进入 Disabled 的分支日志；`adsp_dtbs.elf` (`544bd795…`) 在有效 `hamoa` root FDT `0x2d0` 的 `/sw/core/pmic/battman/usbpd_cfg/` 下有 `tcpc_cfg_{hlos,uefi}` 和 `ucsi_cap_cfg_{hlos,uefi}`；UCSI 配置值 `0x4544`/`0x0004` 与实机回包相同。两个 SHA 与仓库记录的 MSI 输入一致；实机 `/run/surface/firmware` 对普通账号不可读，本轮未独立核对运行 blob 的 SHA。
- 驱动 `qcom_q6v5_pas.c` 对 ADSP 主镜像和随附的 DTB 使用 PAS 认证，而不是普通 Linux DT overlay；不能把改配置后直接换 `.mbn` 当成可启动方案。`BattMngrTech_oem_handle_request` 和 Windows `QcPmicGlink8380` / `QcPmicApps8380` 是下一条线索。已见的 charger input-suspend 只管输入，不是源输出。要追实际 `SourceVbus` 调用者和 OEM 派发器是否连通；若没有受控路径才评估修改 ADSP 固件的签名和独立恢复条件。尚未对实机写入任何命令或镜像。
- Hexagon 静态调用图复核：私有目录 `denali-adsp-views.py` 从原始 ELF 的 executable PT_LOAD 按原 VMA 原样重建供 `objdump -d --no-show-raw-insn` 使用的节视图（不可加载镜像）；二次生成完全一致，`disasm.SHA256SUMS` 校验通过。带 `BattMngrTech_oem_handle_request` 日志的 `0x60063b30` 写分支，经 `0x6016ab40 → 0x60025e30` 和 EXFG 回调表，落到 `0x60047790`，日志明确为 `battmngr_plat_smbchg_exfg_r1_inhibit_charge_config`；另两分支是读回和数据回传，不是合规断电入口。独立的 `HandleCommandSourceVbus` 位于 `0x60131d80`，实际有来自 PMIC Type-C 内部派发器的两处分支，也看到关源后续调用。这验证了代码层面的控电分工，未证明主机可请求该内部事件。下一步不试电池 OEM 写命令，追 `dpm_usbc_cmd_write`/TCPC 端口状态机的主机可达性，以及 Disabled 状态能否保持并恢复；只写一次 VBUS off 而仍保持 source attach，不满足插手机也无电。
- 继续解码真实分发表：`ppm_state_process_command_init` 用命令减 2 索引 `0x601bd220`。`SET_CCOM` (`0x08`) 的槽直接指向与其它未实现槽相同的 `0x600dd164` 拒绝分支；并非只少广告了 capability bit。`SET_PDR` 则是独立协商入口。主机可达的另一路 `dpm_usbc_cmd_write` (`0x600d0070`) 只有五个分发表槽，处理 PAN（引脚分配通知）确认、holdoff/释放，不是通用 TCPC 寄存器写入口。两条都不发写命令验证。另有内部 `HandleRoleControl`、`pe_src_state_disabled_init`，但尚无从 Linux 进入并在恢复时退出该状态的调用链。
- 补查 UCSI Reset：[1.2 §4.5.1 / §4.5.3 / §4.5.10](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/usb-type-c-ucsi-spec.pdf) 区分 PPM 状态重置、连接器断开后重连，以及当前 PD 连接的换向。连接器命令在开始重置时即可回完成；没有保持断电的状态。已校验的 ADSP 镜像中，`CONNECTOR_RESET` 从 PPM 的真实分发表进入 `0x600e0bc0`，排入端口请求后由 LPM 的类别 5 分发至 `lpm_process_pd_reset_request`；两个子分支均有当前连接状态判断。另有内部 `tcpm_handle_conn_reset_request`，但不是这条 UCSI 命令的目标。不能把复位成功、短暂掉电或 PPM 停止上报当成源侧禁用。私有 `native-policy/{audit-ucsi-reset.py,audit-ucsi-reset.txt,ucsi-reset.SHA256SUMS}`；未发实机 reset。
- 对两份容器实际计算 SHA-384，而非只看加载 API：控制代码所在的 ADSP ELF segment 20（`0x494000`/`0x1ec744`）摘要位于 hash segment `0x15104e0`；含 HLOS/UEFI 电源配置的 ADSP DTB ELF segment 1（`0x94`/`0x10e6c`）摘要位于 hash segment `0x11150`。改 opcode、编译状态机或编补 DTB 属性都会改变受保护摘要。下一步把固件改动的可部署性与功能设计分开：确认是否有获授权的测试签名/恢复入口，并寻找能够切到内部 role/disabled 路径的其它平台入口，而不是去改 UCSI 广告或刷一个改字节的包。
- 又追了 `PMIC_RTR_ADSP_APPS` 接收分支里的 MISC/QCMB。`psm_qcmb_set_power_state_handler`（`0x600d95c0`）确实有主机侧电源状态入口；已辨识的 PSM 下游是通知已连接且具备 PD 的伙伴、更新状态及处理伙伴发来的唤醒/按键请求。`psm_cfg` 有 `power-state-to-led`、`en-ext-alert-type` 和 `power-key-timeout-ms`，不是 VBUS 开关；没有证据证明给它报睡眠状态会关闭任一端口。`offmode_cfg` 另有低电量下的源输出阈值，属于关机充电策略，不当作可逆 suspend 控制，更不伪造电量或掉电条件。实机块设备只见 vfat ESP 和 LUKS/ZFS，没有现成 Windows 分区；Linux Live 是启动/文件级恢复，不是 UEFI/安全固件写坏后的独立恢复证明。若继续设计固件方案，可评估把 sleep-only 源禁止状态加在 Type-C 状态机（禁止新 attach 出电并关闭已接负载），而不是把 PSM 伙伴通知当断电。尚未证实 Denali 存在接受自制 ADSP 镜像的授权测试签名路径。
- 复核 PSM 的非通知调用：`PmSdamBm_SetPowerState` 写的是电源状态记录，另有 `GetPonFromLidSetting` / `SetPonFromLidPBSEn`；旁路 `rpm_app_set_power_state` 是独立状态发布，也不是已验证的关源调用。另查能否用 Linux 现有 SPMI TCPM 来接管：实机 SMB2360 枚举为 `1-07`、`1-0a`、`1-0b`，Denali DTS 的 Linux 子功能是 eUSB2 repeater，现有 `qcom_pmic_typec` 只匹配 `pm8150b`/`pmi632`；两个 `/sys/class/typec/port*/device/driver` 都落到 `ucsi_glink`。所以没有现成的原生驱动接管开关；若探索接管，先确认 VBUS/CC 硬件与断电放电、过流、方向检测的归属和单一所有者，不能把 SMB 子设备重新绑给不匹配的驱动。`x1e-pd-fix` `e7c202c…` 改的是输入 PD 限额，与本题源侧无关。Windows 驱动 TESTSIGNING / UEFI Secure Boot 操作控制的是另一层的信任，不是 ADSP PAS 授权。
- 找到可验证的硬件接管判据。固件反汇编的 EXFG 分支将 `HandleCommandSourceVbus → 0x601350e0 → battmngr_platform_enable_usb_otg` 与平台回调 `0x60045800 → PmSchgDcdc_SetOtgControl` 接上（私有 `vbus-owner-xref.txt` 已核验 SHA）；这说明源电是充电 PMIC 的 OTG/DC-DC 控制，不是 retimer/repeater 轨。`tcpc_cfg_hlos/pmic-idx` 的 `15 18 19 00` 是固件逻辑索引，`SetOtgControl` 用它索引内部记录，不能按数字直接当 SPMI SID/PPID。实机 Linux SPMI arbiter `qcom,ee=0`；运行版本源码对 `Write-EE != AP EE` 的写操作返回 `-EPERM`，并在初始化通过 `dev_dbg` 输出 `PPID APID Write-EE IRQ-EE`；实机已启用 `CONFIG_DYNAMIC_DEBUG=y` 且 arbiter built-in。下次允许普通启动调整时可用定向 boot dynamic debug 收此现有所有权表（不发送 SPMI 写、不解绑 arbiter、不需要内核重编）；再与固件逻辑索引到实际 peripheral 的映射核对。当前启动因普通 SSH 账号无 kernel journal 权限未读到表，不能把未读取当成表不存在，更不能把父 PMIC 可读当成 AP 有写权限。就算 AP 有写权限，还必须有不与 ADSP 并发控制的交接机制。
- 实际解出了索引映射：`GetPmicInfo` 外层 `0x600a8200` 对两个 bus 各枚举 14 个 SID 槽；每次传 `pmic_index,bus,sid` 到 `0x600a8670` 并递增索引，未探测到的槽也递增。故 `0x15→(bus1,SID7)`、`0x18→(bus1,SIDa)`、`0x19→(bus1,SIDb)`，恰好与实机三颗 SMB2360 的 DT `reg` 及 `hamoa-pmics.dtsi` 一致；前两颗的 repeater 路径分别通向下、上两个外部口。DCDC 初始化的固件 model `0x53` 分支将 OTG 虚表槽 `+0x10` 指向 `0x600ac1e0`，其读写地址落在 peripheral `0x27xx`（而非从另一个流程的 `0x1150` 日志推成 `0x11`）。所以先精确核对 **bus 1 的 `0x727` / `0xa27`**（`0xb27` 作对照）；还需用实机读回确认 model 与该分支匹配、CC/PD 另属哪个块。原始反汇编与筛选证据已用 `vbus-spmi-map.SHA256SUMS` 核对。本轮没有重启、未写 PMIC；Linux write-owner 随后已实测（见下）。
- 不重启收到了在线所有权结果：私有 `spmi-owner.M25nv1PE/` 的脚本、readout 和退出码三项 SHA 校验通过、退出 0、boot `a0d71b85-543c-45f1-a4db-9036be34d092`。先由正常 `rtc0/since_epoch` 引出两个 `spmi_read_begin`，再从 v7/v8 共用查表函数只读 Linux 缓存；RTC PPID `0x061` 成功回配，arbiter 1024 APID（v7），AP EE=0。bus 1 的 `0x727→970`、`0xa27→983`、对照 `0xb27→995` 均是 `Write-EE=3 / IRQ-EE=3`，不是 AP。前两次 `spmi-owner.LwGm2ZaA`（tracefs 文本 append seek 失败）、`spmi-owner.0STuxABa`（v8 专用 offset 无观测）均不计结果。没有执行 SPMI 写、解绑或恢复实验。按当前权限表，普通 Linux SPMI/TCPM 直控写会被拒绝；不能用加 DT 节点/换 Linux 驱动取代所有权交接。工作应回到拥有 OTG 控制权的固件入口，或平台正式提供的所有权交接/受信任测试镜像；仍未验收双口断电。
- 开始对照厂商签名的替代固件，而非再试 AP 写。当前 MSI 的 `surfacepro_ext_adsp8380.inf`（按 MSI ID 和 31,493 字节长度提取并记 SHA）标 `DriverVer=06/20/2025,8100.1.1.139`，确实成对指定 `ImagePath=qcadsp8380.mbn` 与 `DTBImagePath=adsp_dtbs.elf`。微软下载中心当前 ARM 各可访问地区都链接到所持 MSI；历史 `26.041.12746.0` 原下载 URL 返回 HTTP 404；按版本/ExtensionId/ACPI ID 查 Catalog 无结果，未取得另一对同机型镜像，不能据此排除所有历史包。
- 对当前 `Surface_UEFI_175.449.235.bin` 离线逐个校验 FDT 头和边界：capsule `0x5a8e3a` / `0x5b1242` 中的两份 charger/PD 配置 FDT 字节分别与 ADSP companion ELF 中 `0x2d0` (`hamoa`, SHA-256 `436acdc1…`) / `0x89c8` (`purwa`, `650e7a5b…`) 一致；没有把整个 ELF 或主 ADSP 镜像认成完全相同。capsule 另有 pre/post-DDR `/sw/pmic/pm/pdphy` 启动配置（电池与充电门槛、Mini-PD timeout、enable）；那是开机前供电逻辑，未看到 Linux suspend 调用。没有证据表明重刷手头同版 capsule 会换到不同的 HLOS PD 策略；不能排除其他签名版本、授权新策略或运行时入口。未刷写。

**12 月 13 日上游增量核对。** 实读 kernel.org `next-20261211` 的 `ucsi.c`、`ucsi_glink.c`、`pmic_glink.c`：未发现从 suspend 切换源供电的入口，UCSI Type-C 操作仍是 `.dr_set`/`.pr_set`。另读 [12 月 11 日 PMIC GLINK v3 邮件系列](https://lore-kernel.gnuweeb.org/linux-usb/20261211161608.1773-1-tvlad744@gmail.com/)：内容是可冻结工作队列、通知处理与唤醒归因；其中连接/充电变化可触发唤醒，不是关闭 VBUS，也不自动满足实体电源键独占。未合并这组补丁。Rd-only 和 Disabled 都不能绕过实机 UCSI 1.2 已证实的 `SET_CCOM` 不支持。下一项能改变判断的证据仍是厂商正式提供的可逆源侧控制，或同型号同固件的已连接/睡中插入物理 VBUS 对照；不重做端口逻辑禁用或寄存器写试验。

**12 月 13 日同型固件取样。** OSD PowerShell Gallery 存档的 Snapdragon 26100 驱动包目录（`25.10.18.2`、`25.11.30.1`）另给出 `25.092.24580.0`、`25.101.14567.0` 两个微软 CDN 原 URL。代理命令行对这两个 URL 的 `HEAD` 得到 404，同目录现版 `26.094.41119.0` 的 `HEAD` 得到 200（647,004,160 字节）；这些只记录该访问路径的响应，不代表用户浏览器能否下载，也不代表旧包下架。按约定，官方 MSI 由机主自行下载并告知本地路径，不重复用代理路径试下载。微软更新记录中的 Qualcomm Audio DSP Subsystem Device `2.0.4374.1300`，按精确版本查 Update Catalog 返回无结果；同版本的 CDSP Thermal Extension 不应拿来当 ADSP。没有取得第二组签名 ADSP/DTB，因此不能比较其 HLOS 源侧策略。没有下载第三方重打包或写固件。机主随后确认旧版本已撤下；不再重试下载。

**同版 Windows 驱动离线对照。** 校验已提取文件后，从 PEP 的 `QcModernStandby` 发布点追到 PMIC GLINK 的订阅回调，再用发送头和 ADSP 分发表交叉核对：Windows 确实有进出 Modern Standby 的固件通知路径；匹配的是 QCMB 电源状态记录和 PSM 伙伴通知，而不是已定位的 OTG 源开关。这个正常进出路径也不走同一派发器内的关机电池解锁/看门狗分支。消息成功不能作为端口断电判据。

另从 Qualcomm UCSI 驱动实际注册的 `D0Exit` 查到：以 D3 为目标且相应资源标志置位时，驱动会操作按端口索引的 GPIO 连接资源，并让 PoFx 组件进入 idle。从同一 capsule 内的 FAT `ACPI/ACPI.lzma` 解得通过 ACPI 长度和校验和检查的原厂 DSDT；将 `QCOM0CA4` 的 `_CRS` GPIO 顺序与驱动硬件准备回调的分发表接上，又核对了双方一致的 retimer `_DSM` GUID 和 `PS8830` 返回值。`PS8830` 匹配走单 GPIO 槽的分支：两个相关逻辑组分别落到 PMIC GPIO 控制器和 TLMM GPIO176。锁定 Denali DTS 与本机 `ps8830` 节点均把 TLMM GPIO176 明确列为 `reset-gpios`；低口对应 PM8550 GPIO10，capsule 的 USB 配置中的 PS8830 `reset_gpio` 也与这两组 pad 一致（第一组私有编号 `0x09`，不把 Windows 资源号 217 当作 Linux GPIO 号）。不能把其它 retimer 分支的 GPIO186 电源轨套进来。这是 retimer 复位/PoFx 收尾，不是先前定位到的 ADSP OTG 源开关。离线表不等于实机最终 ACPI，未证明 Modern Standby 会走 D3 分支，也未证明 GPIO 动作会切断 VBUS。可复核地址、命令和哈希保留在私有工作目录的 `windows-standby/`；没有运行任何私有写命令或改动实机。

下一步优先找**现成的同型号、同 UEFI 的 Windows 实机**，用不会供电、可透传数据的 Type-C 电压/电流记录仪，在开始前接入并留在链路中。两口分别测清醒基线、接着无源坞进入睡眠、空口睡稳后插入已关闭反向供电的手机、实体键醒后不重插恢复；对齐实际睡眠/唤醒记录。若 Windows 断电，再采电源事件和实机 `_CRS`，把实际发生的动作与离线链对上。若 Windows 仍供电，不把通知或 D3 GPIO 移植为断电方案；需要厂商确认的源侧入口或所有权交接。Windows 对照不代替 Linux 四项验收。

**目标限定为主板源侧断电。** 不依赖外置开关或 Windows 对照：Linux `deep` 时必须由 Surface 主板撤掉两个原生 USB-C 母座的源 VBUS，并阻止睡中插入触发再次供电；显式接受睡中不从 USB-C 取电。保留实体电源键唤醒、挂起失败回滚及醒后不重插恢复。[外置断开夹具](denali-vbus-hard-detach.md)只保留为台架资料，不是实现路线或前置条件，也不替代裸口验收。

**主板 UEFI 路径复核（同版 capsule）。** `PlatformEntMgtPolicyDxe` 实际区分 DATA 与 ALL，内部还有各口 PD 策略项；追到 `SyncEntMgmtPolicy` 写入的 `EnterpriseMgtClientPolicies` 是 `NV+BS`、不带 `Runtime Access` 的开机策略，由 `EnterpriseMgtDxe` 消费并实施启动期策略锁定。实机只读确认该变量未由 efivarfs 暴露；能看到的 DFCI/UEFI settings 不是同一变量。另一条 `UsbPwrCtrlDxe::SetVbusEn` 的 PMIC 分支确实经协议 GUID、函数表追到 `PmicDxe` 的掩码 PMIC 写；有一分支仅返回成功，不写硬件。这些模块都是 Boot Services Driver，不是 Linux 可调用的运行时服务，不能复制启动期写法来取得 AP 写权限。ADSP 侧已核实的一组 enterprise 策略读取被 PPM/PE 用于 USB/显示模式，没有发现它能让 Linux 按睡眠撤掉 OTG。也不把强停 ADSP 当断电：锁定内核的 remoteproc 是子系统停机，不等待双口 VBUS 状态，且当前同一 ADSP 还承载充电、UCSI/Alt Mode 和音频。可复核的固件、出入哈希、反汇编与地址留在私有 `windows-standby/native-policy/`。没有写 EFI/PMIC、停 ADSP、挂起或重启。

**固件策略表与锁定的补充复核。** 原厂 `EnterpriseMgtDxe` 内嵌的 44 条 Feature→Interface 记录可按实际解析器完整走到表尾：两口的 `ALL` 均比 `DATA` 多两条管理位记录；日志中独立的两个 `PD` 枚举在该表没有专用记录，不能凭名字认成可调用的单口断电接口。启动驱动会按掩码写入并读回管理位，另用 `EndOfDxe` 事件注册正常路径的管理锁写入（capsule 更新和制造模式有例外），启动读锁和 SCM 查询安全状态也不是同一操作。没有读实机锁态，未建立 AP 管理地址和 ADSP 地址的别名，也未把 Qualcomm [write-once 策略专利](https://patents.google.com/patent/WO2021142073A1/en) 当成 Denali 电气或复位域规格。证据是原厂启动策略的写入和锁定，不是可逆的 Linux 睡眠接口。私有 `native-policy/audit-epm-uefi.py` 可重新验证表、事件和调用边。

**ADSP 还存在独立的 Type-C 硬禁用状态。** 先前追到的 enterprise PPM/PE 分支只改数据/Alt Mode 能力；这不能排除下层 TCPC 硬禁用。进一步把 `GetEPMDisable` 解到了型号相关的 charger BOB 状态读取（`0x53` 的回调实际存在，另一已核对型号的该项为空），返回布尔值缓存于端口上下文。状态机 Entry 初始化遇到该标志会进入 `Disabled`，已查到的 `Disable_Main` 回调只忽略事件、未重新读取标志。这说明固件不是只能过滤 USB 数据，但已核对的是**初始化读取状态**，不是 Linux 可调用的 setter，也不是运行时电气断电/放电或清标志后恢复的证据。不把状态寄存器当控制寄存器，不尝试让 ADSP 复位来碰运气。检查脚本及独立回执在私有 `windows-standby/native-policy/{audit-epm.py,epm-audit.txt,epm.SHA256SUMS}`，已校验原始输入及反汇编 SHA。

**上游直控对照，不移植。** 已读 regulator `for-7.5` 的 [PM8550B OTG 变更 `c2828f718fef`](https://git.kernel.org/broonie/regulator/c/c2828f718fef) 与 [Deckard 的 DT 提案](https://kernelthread.org/t/20261125-topic-sm8650-deckard-tcpm-v1-0-4af33e89ea9e%40linaro.org)：另一个平台确实用 Linux TCPM + PM8550B 的 `vbus-supply`，该驱动有型号专属寄存器；相同 peripheral 基址不等于 SMB2360 布局或写权限相同。另核对 [U‑Boot Qualcomm Type-C 系列](https://lore-kernel.gnuweeb.org/u-boot/20261119-qcom-pmic-typec-v1-5-d197e6d7da5a%40oss.qualcomm.com/T/) 的实测板与匹配表，范围为 PMI632/PM4125 而非 Denali。两者均未提供 Denali 的 ADSP→AP 交接，不为它们改 pin 或构建。

**板级资料复核。** [iFixit Chip ID 174016 rev 2003548](https://www.ifixit.com/Teardown/Microsoft+Surface+Pro+11+Chip+ID/174016) 的样板是 X Plus `X1P-64-100`，不是机主的 X Elite OLED。照片上两个母座旁各有 SMB2360 和 PS8830，另有 SMB2361；没有公开连通图。图中两颗 [NX20P0407](https://www.nxp.com/docs/en/data-sheet/NX20P0407.pdf) 保护 CC/SBU；§7.1、§7.5 明确 `SBUEN` 不关 CC，失去 VSYS 进入 dead-battery 模式且在母座侧挂 Rd，不能当作独立源 VBUS 禁止开关。标注的 [FPF2495C](https://www.onsemi.com/download/data-sheet/pdf/fpf2495c-d.pdf) 则是符合源侧用途的 5 V 负载开关候选（独立 ON、反向阻断、无关断放电；28 V 是 VOUT 耐压，不是可通过的输入工作电压）。但照片仅标出一个、没有把 ON/VOUT 连到两口或 Linux 控制器；样板也不是同板复验。两种器件都不能靠型号猜 GPIO。另查 iFixit 的 [OLED 原厂替换件页](https://www.ifixit.com/products/surface-pro-11-oled-motherboard-genuine)：四个 `IF488-023-*` 变体的商品照片实际都可读到 `X1P64100` 与 `M1262480-006`；USB-C 附近还被屏蔽盖遮挡。这只限定照片的证据范围，不代表各 SKU 实物使用 X Plus。下一个能改变结论的板级证据是同版板的双口 VBUS 源支路、开关 EN 及控制权映射，而不是另一张商品照或另一个 USB 数据开关。

**本机测量能力复核。** Chip ID 上的 MAX34417 是四通道电流/电压监测器，可累积功率；现机已枚举的 I²C/hwmon/IIO 无对应设备或通道，未证实接了任何一个 USB-C 源端。锁定 `drivers/usb/typec/ucsi/psy.c::ucsi_psy_get_voltage_now()` 从 PDO/RDO 或固定 vSafe5V 名义值返回，不对母座做 ADC 采样，`0` 或 `5000000` 均不能当作电气回执。没有扫描 I²C 地址、发送裸 SPMI 命令或拆机。样板照片、数据表版本与 SHA、锁定源码和只读实机回执保留在私有 `windows-standby/native-policy/board-audit/`。

**Surface SAM 旁路核对。** 实机读取 SAM `27.201.139`；锁定内核的 Intel Surface 表可以注册 SAM UCSI HID `01:15:01:07:00`，但 ARM Denali 表和实机都没有该设备，两口仍绑定 `ucsi_glink`。复用哈希匹配的官方 MSI，提取同版本 SAM capsule 并离线分析：确有 `TypeC Power Port Publisher` 字符串；邻近唯一已核实的引用实际只读取字符串前四字节的 I²C 从端状态映射，不是发布器调用。另一个真实 SAM 电源处理器的双索引分支只回传输入状态；未将这两项索引与母座或源使能连通。未证实 SAM 存在供 Linux 使用的按口断电、抑制新供电或恢复接口；也不能用这些静态结果穷尽所有间接调用。私有 `native-policy/sam/` 保留版本、绑定、输入 SHA 与复核脚本；只读绑定和标准版本属性，未发私有命令。

**FCC 板照线索未证实。** 厂商 [维修零件表](https://learn.microsoft.com/en-us/surface/service-guides/surface-pro-11-and-pro-10-business/surface-pro-11-and-pro-10-business-device-information-and-service-parts) 证实 `30Y-00001` / `EXO-00001` 是 Elite OLED 16 GB 的替换组件编号（后者带 NFC），不是 PCB 版号。候选 `C3K2076` 照片档 `7239959`、`9164866` 的镜像请求返回 403，FCC 原站 TLS 未成功；未独立读到新照片或电路图，不拿搜索摘要作为连通证据。

**12 月 14 日：AP 侧可写面全量复核。** 只读普查（私有回执 `typec-sw-surfaces/`，含脚本与 SHA）：两口 `power_role`/`data_role` 可写，但锁定内核 `class.c::power_role_store` 还要求 `pwr_opmode == PD`——port0（非 PD）写入必返 `-EIO`；port1 写入走 `ucsi_pr_swap` 发 `SET_PDR`（opcode `0x0b`）。UCSI 1.2 §4.5.10：无活动连接或伙伴不支持 PD 时命令无效且应失败；即便成功也只是换角色而非撤电，且 detach/PPM 复位后重置——既不能断无源坞的电（坞不能变 source），也不能预关空口。能力位差 bit4（port1 `0x7ff7` vs port0 `0x7fe7`）解码为 Debug Accessory Mode，不是功率差；两口均 DRP、Provider、Consumer、Swap-SRC/SNK。`SET_CCOM`（`0x08`）在 kernel debugfs `command` 允许列表内可发送，但 ADSP 派发把该 opcode 路由到公共拒绝分支；能力位宣传 Rd-only 与实现矛盾，以实现为准。debugfs `vbus_voltage`/`peak/avg_current` 来自 UCSI 2.1 CONSTAT `PWR_READING_READY_V2_1`，实机 PPM 报 BCD `0x0120`（1.2），三值恒 0，不能当电气证据。efivars 共 130 项、无 USB/电源策略变量；`pmic_glink.power-supply.0` 只暴露 `ucsi-source-psy-*`（全 RO 遥测）；aux 设备与 ADSP glink 通道无其它可写 USB 电源入口。注意 port1 psy 对非 PD 的 U 盘报 `usb_type=PD`、`current_now=3A`：ADSP 为任意接入伪造 PD 伙伴信息，但伪造只在展示层。**角色交换实验已实机执行**（`typec-prswap.90d9e625/`，含还原与 `CONNECTOR_RESET` 兜底，owner sudo 运行，回执含 SHA）：port1 写 `sink` 立即返回 `-EPROTO`（"Communication error on send"），回读仍 `[source]`，测试盘在 +1s/+3s 采样全程在总线，dmesg 无其它错误告警。锁定源码链确认：PPM 在 SET_PDR 完成时置 CCI_ERROR，`ucsi_read_error` 把 `UCSI_ERROR_CONTRACT_NEGOTIATION_FAIL` 映射为 `-EPROTO`（唯一来源），且 `ret<0` 直接返回、不发 `CONNECTOR_RESET`——即 ADSP 未按规格在伙伴检查处拒绝，而是对非 PD 伙伴真实发起 PD 合同协商（PR_SWAP）并失败；未触发 5s 交换超时，无角色变化、无撤电。port0 写 `sink` 如预期 `-EIO`（非 PD 模式门槛）。角色交换因此被固件级证据关闭：无真实 PD 伙伴（无源坞永远不能当 source）就不可能换向，换向即便成功也只是角色变化不撤电且 detach 后重置；空口无伙伴可协商，debugfs 绕过门槛亦无意义。结论：当前栈下没有从原生母座撤掉源 VBUS 的标准软件路径；剩余可改变判断的是同版板的口级 VBUS 开关 EN/控制权映射板级证据（采集计划见 `denali-vbus-board-probe-plan.md`），或厂商提供的接口。

**验收盘点（均为裸口，不使用外置开关）：**

| 门槛 | 现有证据 | 结论 |
| --- | --- | --- |
| Linux `deep` 期间主板关闭双口源 VBUS，直到唤醒 | `ucsi-ppm.sjmjVNsQ/` 证实协议限制；`spmi-owner.M25nv1PE/` 证实 OTG 不归 AP 写；UEFI 源控只用于启动阶段；12 月 14 日复核 AP 侧无可写源控面（`typec-sw-surfaces/`）；角色交换已实机证伪：PPM 对非 PD 伙伴返回 `CONTRACT_NEGOTIATION_FAIL`（`-EPROTO`），不换向不撤电（`typec-prswap.90d9e625/`）。没有部署实现。 | 未实现 |
| 挂起失败时不重插即回滚，两口恢复原状态 | 无可逆主板源控；无实机失败注入和恢复回执。先前恢复 `power/wakeup` 或端口逻辑禁用不覆盖此项。 | 未实现 |
| 已接无源坞不拔即失电，两口分别测 | `dock-vbus.vycH0eDL/` 是端口逻辑禁用仍供电的负对照。没有母座侧电气记录。 | 未通过 |
| 睡中往两口各插手机，不充电、不触发唤醒 | `NugDcHGp` 是实体键唤醒回执，不覆盖这个双口插入组合，也不测供电。 | 未验证 |
| 实体键醒后不重插，双口恢复供电与枚举 | 实体键能唤醒，但没有经历过已证实的双口断电，不能证明从断电恢复。 | 未验证 |

### 12 月 12 日：整夜实体电源键唤醒

日常策略下先出现一次 IRQ168（上方 USB-C D+）提前唤醒。00:08 的正常关机及 00:11 的新开机发生在正式过夜之前。00:20 在线应用已通过短测的策略：只关闭 `a600000.usb`、`a800000.usb`、`gpio-keys` 的 `power/wakeup`，盖子动作设为 ignore，保留 PMIC 电源键。磁吸供电、坞不拔，不设闹钟或实时追踪。

- 同一 boot `cd11bce5-5eed-4fe5-acb4-f58393440ff4`：00:35:59.546 进入 `deep`，08:27:09.579 退出；`CLOCK_BOOTTIME − CLOCK_MONOTONIC` 为 **28,267.070 s**（7 小时 51 分 7 秒），成功 1 / 失败 0。唤醒 IRQ236 的 `actions=pmic_pwrkey`；IRQ 编号随启动变化，按设备识别。
- 09:28 读取固件累计：CXSD **460,552,065,050 ticks（6:39:47）**、AOSD **452,402,656,640 ticks（6:32:43）**，按 19.2 MHz 换算。无同 boot 睡前采样，不把它们当作单夜增量或计算驻留百分比。私有回执 `bedtime-apply.3bMxZHfn/` 与 `bedtime-morning.x0jKLzHg/` SHA 验证通过；原始日志不入 Git。
- 机主选定实体电源键作为日常入睡/唤醒方式，已在 `flakes/hosts/surface/` 落配置。随后将实测内核补丁栈 ACWake+GMU 提升至日用 `7.4.0-rc4-Surface`，主机保留 WSA 等待和 ACWake 启动参数。正式内核使用与原实验相同的补丁、配置和源码，仅撤实验 release 后缀，ZFS 与触屏按新内核派生重建，旧 UKI 保留。仍需锁定新硬件提交、原生构建和重启验收；纯电续航和双口 VBUS 断电仍是独立验收。
- 12 月 12 日重新读 kernel.org 标签：mainline `v7.4-rc6` (`c189fca9…`)，linux-next `next-20261211` (`aa03f4a2…`)。本次只把已有实测栈提升到正式日用，不将未经对比验证的新源码混进重启回归，保留现有 `v7.4-rc4` 源提交。没有发起构建。

### 历史：驻留恢复后的唤醒策略调查

- **盖子是可独立缩窄的唤醒源。** 锁定 `pinctrl-x1e80100.c` 将 TLMM GPIO2 映射到 PDC70；这是两次 USB 的 PDC60/61 之外的线。实机 `switch-lid` 为低有效、`wakeup-event-action=EV_ACT_DEASSERTED`。锁定 `gpio_keys.c` 上报 debounce 之前已经接受唤醒 IRQ；锁定 MSM/TLMM pinctrl 未实现 `PIN_CONFIG_INPUT_DEBOUNCE`。因此改 DTS `debounce-interval` 不能阻止已被 PDC 收到的唤醒边沿。[同型机 `2b5b24608`](https://github.com/geocausa/sp11-suspend-resume-public/blob/289d4a820760059494134a77af2be3308713d04e/patches/ultimate2-reference/2b5b24608.patch) 只撤 `switch-lid` 两个唤醒属性、保留清醒合盖和音量键，另以 SSAM（GPIO91）接键盘/盖事件。不能把对方『约 30 s 充电遥测』当作本机 11 ms 或 USB 提前醒的已证实原因；本机 SSAM 唤醒曾禁用，不假定替代开盖已可用。
- **USB 路径和盖子分开。** `dp_hs_phy_irq` 是 USB2 D+，DWC3 明确按连接状态为插拔和 remote wake 设边沿。首尾拓扑一样不能区分信号毛刺、真实 remote wake 或睡中短暂链路变化；没有改电、屏蔽共享 PDC、或关闭两个 USB 控制器的理由。若后续要恢复默认唤醒能力，先在更新后的同一可用配置复现一次已成功的范围，再在保持 lid 假边沿不混入结果的前提下只恢复一组 USB 唤醒；短试做一次即可判定该组合是否立即返回，不先跑电池过夜。
- **候选优先级。** 若复验能睡稳，再做 Denali-only 的 lid 子节点 opt-in（不影响清醒合盖与音量键），并分别验证电源键、SSAM/开盖和 USB 需求；不把整颗 `gpio-keys` 的临时开关作为长期值。[上游邮件中的另一台 SP11](https://lkml.iu.edu/2610.2/09447.html) 在 7.2.8、撤 bwmon PM 回调的 `s2idle` 仍报告 CXSD 100% / AOSD 99.8%，作者也标注不是严格对照。这不能推出当前 ACWake 应换 `s2idle` 或该补丁是必需；本机刚在未改 bwmon 的 `deep` 取得明显驻留。

核对同型低功耗组合的公开源码是否已经修过这个 GMU 问题：正式 v7.3 `a6xx_gmu.c` 还是 `a6xx_gmu_remove(struct a6xx_gpu *)` 的旧集成，没有独立 GMU platform driver（SHA-256 `6d7a4c3f75bec2043ac28e3d27632717f11d2156d3e91e05279d30ee6bdd5038`）；v7.3 HAMOA `gmu@3d6a000` 节点与锁定 rc4 文本相同（v7.3 DTSI SHA-256 `d963d36f0a1c8998bf0dda383bd7036734e32e1159804b2260619db521df4a38`）。公开 unified13-base/standby 补丁未见新增独立 GMU 绑定；看似相关的 0047 只把已 probe 时拒绝创建 sync-only link 的日志降为 debug，保留原调用、返回值和时序，不是释放 link 的修复。由此不能把『换成上游新 GMU 驱动』作为 CXSD/AOSD 的已知必要条件，也不能证明参考运行的 `state_synced` 或子域状态与本机相等。GCC 链作为本机可能的阻挡因素保留，但当前冻结条件下不拿它作为升级理由。若有新候选需观测该链，当前内核虽有 kprobe 却没有可用 `/sys/kernel/btf/vmlinux`，`power_domain_target` 在锁定 genpd core 中无发射点；不要用猜测结构偏移做按域无命中结论。不复制参考补丁、不发 PLD、不重做无差异电池夜。

**12 月 14 日（续）：VBUS 断电试验的两条解释性线索。** 一、UEFI Setup（HII）里是否存在 USB 睡眠供电选项**未排除**：efivars 130 项无 USB/电源策略变量，但 HII 数据库不必然是 EFI 变量，Linux 侧读不到；owner 进 UEFI Setup 扫一眼即可闭环或排除，成本一次重启。二、`deep` 期间 EN 的结局有两种可能，gate-0 清醒态试验与睡中试验要分开解读：若 EN 由 ADSP 驱动且 `deep` 掉 ADSP 电，则睡中 EN 悬空/回落到 pinctrl 默认——ACPI 对候选线声明 PullUp，若 EN active-high 且上拉在位，VBUS 睡中**仍开**；若板上 EN 实际带下拉或默认态即关，则睡中可能**已经**断电而清醒态试验看不出差别（owner 的零风险手机插入试验可单独判定睡中现状）。因此：清醒态 gate-0 命中只证明 EN 可达与极性；睡中是否已断电必须由睡中实测（坞/手机）判定，两者不互推。
