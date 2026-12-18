# Denali OLED：USB 挂起告警、设备复位和待机耗电

**2026-12-18，非 5G X1E80100。** Gen 52 的两轮里，裸机和带外设都报两个 HS-PHY 未进 L2，只有带外设那轮在恢复时记录到一次直连设备复位。没有证据把约 2 W 归到这两条告警、某颗中继器或 U 盘。**保留原驱动和策略，先做[机主选定的裸机电池夜](denali-platform-qualification.md#gen-55-裸机夜先核对再由机主启动)。** 下面的分析不需要新挂起；没有给端口改角色、授权、唤醒或运行时电源策略，也没有启动跟踪。

## 同一 boot 的两次记录

按[已有回执回放步骤](denali-resume-timeline.md#回放已有记录)运行 `denali-resume-journal.py`。表中各自相减的是 printk 源时钟，单位 ms，不是 journal 收件时间或实睡时长。正号表示晚于该列基准。

| Gen 52 样本 | `a800000.usb` 告警距 PM entry | `a600000.usb` 告警距 PM entry | `3-1` reset 距 CPU enable | 距 PM exit |
|---|---:|---:|---:|---:|
| DP-2 connected、另有 USB 2 总线上的 U 盘 | +245.208 | +247.266 | +1582.775 | −813.685 |
| 裸机、四个根 hub | +234.775 | +236.766 | 未见 | — |

两次告警都在停非启动 CPU **以前**。带外设那轮从第一条告警到 reset，按 printk 相差 **1800.356 ms**，按 journald 收件只差 **2.480 ms**；两者都不包含整夜墙钟间隔。不能从收件聚集推断硬件动作紧邻，也不能把 USB 的 HS-PHY L2 事件和 [WLAN 的 PCIe L2 超时](denali-resume-timeline.md#wlan-超时能反推出什么)混在一起。两轮 BAT1 读表窗均值约 2.00 / 0.457 W，时长、外设、清醒边界和两表起点都不同，不能相减当节电量。

[时间线 v3](../scripts/denali-resume-journal.py)只在已完成的 `deep` 入口至 exit 后最多 5 s 内增加以下固定标签；仍受相邻周期中点限制。触控窗口另算。原 4 个 boot、11 轮复核：PM 边沿、显示投影和 v2 的所有事件双时间戳、链路间隔不变；更早 9 轮在这组选项下无 USB 命中。Gen 52 两轮均用原电池文件再次离线复算一致。**无命中不保证无事件**，也不把 v1/v2 的缺项补成“未发生”。

- 只认 `LOG_KERN`、完整驱动前缀和设备元数据。两个 DWC3 父设备的 HS-PHY、ICC 与 `xhci-hcd.{0,1}.auto` 的保存、恢复、重置提示、端口 1 PLC 超时、主机错误和失响应分开。只输出时间和标签，不输出寄存器值、设备号、产品、序号或消息正文。
- 只选 `usb1`–`usb4` 的 root loss 通知和各总线直连端口 1 的 `new/reset/disconnect`，不跟踪更深层级。`hub_port_init()` 的 `new` 发生在 `usb_new_device()` 分配 `devt` **之前**，对应 `+usb:B-1`；已注册设备的 reset/disconnect 要求设备号 N 为 2–127 且 `_KERNEL_DEVICE=c189:((B−1)×128+N−1)`，根 hub 用 N=1。见 [USB 枚举](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/core/hub.c#L2657-L2694)和[内核设备标签](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/core.c#L4952-L4991)。总线号不是物理口编号，单条消息也不证明设备身份延续。

## Gen 55 仅外屏的电池夜

[12 月 17–18 日上口 DP-2 夜](denali-platform-qualification.md#gen-55-外屏电池夜)实睡约 9 h，无 U 盘，BAT1 区间均值仍为 1.824 W。按 printk，`a800000` / `a600000` 两条 HS-PHY 告警在 PM entry 后 **265.496 / 267.569 ms**，仍早于停非启动 CPU。v3 窗口未匹配直连复位、断开、新设备、根 hub 掉电、ICC 或 xHCI 错误。无需存储复位也会有较大整机耗电，不能由三轮告警判定根因。

五个清醒快照中，两个 DWC3 父设备及其 xHCI 均 `on/active`，四个根 hub 都是 `auto/suspended`；xHCI 和根 hub 唤醒均 disabled。两个父设备和 `gpio-keys` 由睡前 enabled 变为醒后 disabled，符合挂起服务策略。两个外屏控制器 `control=auto`，按各自取样时间差计算：

| 相邻清醒快照 | `ae90000` active / suspended 增量（ms） | `ae98000` active / suspended 增量（ms） |
|---|---:|---:|
| 静置起点 → 睡前 | 0 / 60,035 | 60,035 / 0 |
| 醒后首样 → +30 s | 0 / 30,035 | 30,036 / 0 |
| +30 s → +60 s | 0 / 30,003 | 30,003 / 0 |

上口 DP-2 已启用，`ae98000` 清醒 active 符合使用场景。这里不跨越系统睡眠相减，也没有读取引用数；不能由清醒统计推出睡中共享 PHY 或实际供电状态。

## 复位可以从哪里来

1. rc4 [xHCI 恢复](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/host/xhci.c#L1106-L1163)在 `power_lost`、`broken_suspend`、`XHCI_RESET_ON_RESUME` 或符合条件的恢复错误时走重初始化；先对主、共享根 hub 各调用 `usb_root_hub_lost_power()`，它发 notice 并置 `reset_resume`。控制器未就绪和 restore 超时则可先报错返回。**两轮都没匹配到根通知或上述 xHCI 错误**。即使有 notice，它表示驱动发起丢失状态恢复，不是 VBUS 实测。
2. Gen 52 有 `CONFIG_USB_DEFAULT_PERSIST=y`。没有 `USB_QUIRK_RESET` 时默认启用持久化，但旧档没有这个外设的实际设置。即便根 hub 没有报告掉电，子设备仍可能走 reset-resume：例如持久化设备所在端口仍连着却没使能、普通恢复后标准状态请求失败，或独立的 `USB_QUIRK_RESET_RESUME`。见 [端口判定](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/core/hub.c#L3303-L3356)、[恢复重试](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/core/hub.c#L3656-L3702)。没有据邻近的其他产品条目认定本盘有 quirk。
3. `finish_port_resume()` 和显式 `usb_reset_device()` 都能到 `usb_reset_and_verify_device()` → `hub_port_init()`。高速设备的 `reset` 消息早于后续寻址、描述符校验和配置恢复。若绑定 usb-storage，`usb_stor_reset_resume()` 是向 SCSI 报告重置，不是这条消息的唯一触发者。不能由该行确定调用者、存储 I/O 成功、睡中供电或唤醒源。

## 旧回调里的附件差异

仅限 12 月 3 日两份[原始归档及其局限](denali-resume-timeline.md#三次回调的直接证据)，不和 Gen 52 对时。`sudo -n python3 -IB scripts/denali-pm-callbacks.py --usb "$archive"` 在原七阶段检查之上，逐轮核对**当时**两组 `DWC3 → xHCI → 根 hub`、SNPS 和 QMP 的驱动、父设备、阶段及层次。准备阶段若出现直连 `B-1`，常规挂起和恢复时也必须有对应设备回调。挂起先子后父、恢复相反，要求前者已结束，即使同一微秒也按记录顺序校验；不要求兄弟串行。不同枚举不套用这个旧归档选项。去掉新增字段，三轮结果均与原解析器相同。

| 常规阶段，单位 µs | A | B1 | B2 |
|---|---:|---:|---:|
| `usb1` 挂起 / 恢复 | 10346 / 51247 | 10278 / 51246 | 99 / 33 |
| `1-1` 挂起 / 恢复 | 665 / 11189 | 587 / 11078 | 未见该对 |
| `usb3` 恢复 | 105 | 23 | 11 |
| `usb2` / `usb4` 恢复 | 21237 / 20937 | 20229 / 21703 | 20970 / 20536 |
| 最后一个选中 USB 恢复回调结束至 `dpm_resume` 结束 | 155327 | 151092 | 197452 |

A、B1 的 `usb1` 恢复和另一个任务的 WLAN 恢复重叠。约 51 ms 与 [xHCI 的 USB2 恢复信号](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/host/xhci-hub.c#L1903-L1952)在特定端口状态下等待 40 ms、[HCD 有未单独挂起的子设备时](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/core/hcd.c#L2355-L2368)再等 10–11 ms 相容。SuperSpeed hub 的普通 `hub_activate(HUB_RESUME)` 也可等 20 ms。旧 trace 不含分支和端口位，不证明执行了哪一项等待；不相加当作总延迟，更不缩短协议等待。两份都缺完整 `dpm_complete` 尾部及每 CPU 丢失统计。没有拿 `1-1` 的回调代指后来的 `3-1`。

## 两层 PHY 和一个共享资源

Gen 52 / 55 OLED DTB SHA-256 `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379`。两组均为 host，具备 `wakeup-source`，有 `dis_u2_susphy`、`dis_enblslpm` 两项 quirk。下表的 USB/DP 是同一 combo 提供者的 **0 / 1 两个选择器**，不是两条独立电源。

| DWC3 | USB2 SNPS → SMB2360 `phy@fd00` | USB3 / 外部 DP 共用 QMP | 外部 DP 主控 |
|---|---|---|---|
| `a600000` | `fd3000` → `pmic@7` | `fd5000`，phandle `39` | `ae90000` |
| `a800000` | `fd9000` → `pmic@a` | `fda000`，phandle `3a` | `ae98000` |

- SMB2360 共用 `vreg_l3d_1p8`，3 V 分别来自 `vreg_l2b_3p0`、`vreg_l14b_3p0`；`pmic@b` 另有一颗，不由此推断第三个活动口。两组 combo 的 `vdda-pll` 又都指向 `vreg_l2j_1p2`。见[板级供电](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi#L1348-L1405)。[PS883x 的时钟和电源](denali-ps883x.md)与这两条路径另计。
- [DWC3 创建 xHCI](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/dwc3/host.c#L131-L205)时只有软件属性和平台数据。`xhci_plat` 向上找 OF/ACPI/PCI `sysdev`，本路径为 DWC3；主、共享 HCD 都用这个 `sysdev`，但 `controller` 是 xHCI。无 xHCI 自身 OF 匹配而跳过旧式 `usb-phy` 查询，**不等于**跳过 `usb_add_hcd()` 按 `sysdev` 查的 `usb2-phy` / `usb3-phy`。rc4 本路径未传 `xhci-skip-phy-init-quirk`。
- 根 hub 自身的唤醒许可供 `choose_wakeup()` 使用，xHCI 的供 `xhci_suspend()` 使用，`usb_phy_roothub_suspend()` 判断的却是 **DWC3**。非自动挂起才走 HCD 的 PHY power-off，禁止父唤醒时再 exit。普通 host 系统挂起且禁止父唤醒或要求完整重建时，DWC3 另走 `dwc3_core_exit()`；保留唤醒的分支不同。rc4 Qualcomm glue 在核心处理**之后**、关闭 glue 时钟和释放 ICC **之前**读 L2 进入事件；恢复先开时钟、恢复 ICC，再写入进入/退出标志清事件。它不是睡中驻留采样。
- QMP 的 [USB init/exit](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/phy/qualcomm/phy-qcom-qmp-combo.c#L4444-L4498) 与 [DP init/exit](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/phy/qualcomm/phy-qcom-qmp-combo.c#L4233-L4285) 共用 `init_count`；非强制路径最后一个退出者才执行公共复位、时钟和 regulator 释放。DP `phy_power_off()` 不等于 `phy_exit()`。外部 DP 的 `atomic_post_disable()` 关流和链路之后，有 sink 走 PHY exit，零 sink 可重初始化以监听 dongle 断开；[系统强制 runtime suspend](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_display.c#L1322-L1363)只有 eDP 分支显式退出 PHY。`connected`、`enabled`、有活动流、持有 PHY 引用与实际供电是五件事。没有读写这些硬件的寄存器。

## 外屏控制器和共享 PHY 的离线对照

**控制器引用与 PHY 初始化可以各自独立保留。** 在 rc4 日用栈上，HPD 高后从未开流就断开，可见控制器引用归零而 DP PHY 仍初始化；播放中多一次成功探测，再正常关流、断开，则可剩两个控制器引用而 DP PHY 已退出。强制 runtime suspend 能关主控核心时钟，不会替外部 DP 归还初始化。即使最后一个 USB 和 DP 使用者都退出，两组 combo 共用的 `vreg_l2j_1p2` 还供给 eDP、NVMe、两颗 HS PHY 和 TCSR。不能从一次撤票推断断电。

[四组独立对照](../pkgs/denali-dp-plug-check.nix)均从日用栈出发，不叠加：

- 日用版成功探测后还会收到桥接层通知。单取上游 `c354a5ff` 能挡重复 HPD，挡不住重复探测；若探测先置 `plugged`，反而可能跳过读 EDID 和更新 sink 数。诊断用 `one-ref` 只共用一份连接引用，不能保证 PHY 也清理完毕。
- 单取上游 `190629f1` 可避免训练失败后在链路时钟已关闭时再次拆链，但没取消未成功取得的 PM 引用所对应的 put。像素时钟或视频就绪失败时，`power_on=false` 也不代表前序资源已释放。下游 sink 归零后，先拔转接器再关流与反序的 PHY 计数也不同。
- GLINK 的 `NO_CONN` 在 DP SVID 和零 SVID 两条分支都会请求 SAFE 并尝试 ACK，只有前者会按 HPD 状态通知显示桥。PS883x 在方向为 NONE 时直接复位并返回成功；只在方向仍有效的瞬态 SAFE 模拟写失败。DP 仍供电时 QMP 也可返回成功但不切模式。均为给定 worker 输入下的分支，不代表固件发送过这些事件。

[提取器及源码哈希](../tests/denali-dp-plug.py)、[顺序回放](../tests/denali-dp-plug.c)和[硬件替身](../tests/denali-dp-resources.h)每版运行 62 组探测/HPD、42 组共享 PHY 和 64 组路由时序及故障对照。只看次数分布，即使把 DP.prepare 放到 DPU.prepare 之前，任意分配关流前和恢复后的 57 次模拟 AUX 读，也能得到旧档的引用直方图。**那不是实测顺序**。新电池回执的 `dp_awake` 也只比较相邻清醒快照，不跨睡眠算差。

## 旧外屏跟踪里的 57 组短请求

**都在恢复显示时，不在睡眠驻留期。** 复核的是 [12 月 8 日 ACWake 的 S3 短测](denali-long-sleep-plan.md#s2-电池短测2026-12-08)，并非 Gen 55 电池夜。只读旧[采集器](../scripts/denali-dp-pm-observe.sh)的私有归档，未重启跟踪。核对原清单中 trace、前后快照及丢失统计；trace SHA-256 `5898d376d078b9b50a900e9cc2a983435184aabaf449d7ec9046396961d7872f`，5,639/5,639 条记录时间非递减，12 个 CPU 的 36 项丢失/超限读数全零。按驱动、设备、父设备、阶段和同任务首尾配对，30 对回调均返回 0。以 `machine_suspend[3] begin` 为零，只在同一 ftrace `global` 时钟内排序，不用其跨度计量实睡。

1. 挂起准备依次见 QMP、通用 PHY、DPU、外屏 DP 的 prepare。DPU 的 189.079 ms 回调内，`ae98000` 同步 put（flags 4）后计数 7。恢复时 DP.complete 先异步 put（flags 5），计数又是 7。两次并不一定重复归还：驱动[关流](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_display.c#L1527-L1545)后，[设备核心 prepare](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/power/main.c#L2221-L2239)才给 DP 增加一份不会触发 resume 事件的 `get_noresume`，由 [complete](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/power/main.c#L1310-L1331) 归还。PHY 则先加、后还。这是一轮实测的跨设备顺序，不是固定排序规则。
2. DPU.complete 为 +1500.445 至 +1952.913 ms。其内先见一次 DP get 至 8；**+1669.615 至 +1830.435 ms** 集中出现 57 组 `get → ret=1 → 同步 put`，flags 均为 4，计数 9 → 8。57 组各占 357–603 µs，合计 25.643 ms，首尾跨度 **160.820 ms**。返回 1 表示当时已 active，不是重新上电 57 次。DPU 的 [KMS 回调](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/msm_kms.c#L342-L361)会进 DRM 模式配置挂起/恢复；PM 记录没有 AUX 地址、内容或传输结果。
3. `fda000.phy` 父设备在 DPU.prepare 内先同步 put 至 4、3，恢复时在第一组短请求前 36 µs 和末组后 16,573 µs 分别 get 至 4、5，QMP.complete 再异步 put 至 4。**不能把这些票全部算成 PHY 使用者。** [板级时钟父链](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/hamoa.dtsi#L5769-L5800)把两个 link 分支上溯到同一路 QMP link，pixel 另走 VCO_DIV。[QMP](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/phy/qualcomm/phy-qcom-qmp-combo.c#L5592-L5611)在注册时钟前已启用 runtime PM 并禁止自动挂起；[时钟核心](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/clk/clk.c#L1111-L1216)在首次 prepare / 最后 unprepare 可向提供者取票 / 同步还票。先停 pixel 再停 link，恢复时先 link、训练后 pixel，与所见顺序相容。未采集时钟调用栈；父设备的 child 数、时钟引用和 QMP 公共初始化数互不等价。

### 链路训练能否产生同样的顺序

[有序回放](../tests/denali-dp-training.h)在恢复段提取 rc4 的 [首次训练](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_ctrl.c#L1699-L1778)、[强制重训](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_ctrl.c#L2584-L2618)、[DPCD 预读](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/display/drm_dp_helper.c#L748-L769)、重试、延时选择和 MSM AUX 传输函数。设备调度、PM 快路径、接收端、FIFO、寄存器和时钟仍为模型，不模拟父设备每次取票。给定两条 lane、DP 1.3 接收端、读间隔 4，以及一个第一次轮询即就绪的非透明链路训练中继器（LTTPR），两次训练各产生 28 次传输，最后清除训练图样再 1 次；共 **16 次丢弃的预读、16 次正式读、25 次写**。不是循环发 57 个指定请求。

| 每段内第几组之后 | 旧档第一段 put → 下次 get（µs） | 旧档第二段（µs） | 代码请求等待（µs） |
|---|---:|---:|---:|
| 5 | 130 | 130 | 100 |
| 10 / 15 | 503 / 513 | 504 / 512 | 400 |
| 17 / 20 | 16,932 / 16,531 | 16,529 / 16,530 | 16,000 |
| 23 / 26 | 16,530 / 16,553 | 16,529 / 16,557 | 16,000 |
| 其余共 42 处，含 28 → 29、56 → 57 | 0–20 | 0–14 | 无此等待 |

第 57 组后代码另请求 16 ms；上述末组至下一次 **QMP** get 的间隔不是第 58 组 DP 事件。表中右列只记录 `fsleep()` 的参数，实测间隙还包含执行和调度时间。按当前 HZ=1000 的 [rc4 实现](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/include/linux/delay.h#L108-L138)，100 和 400 µs 走范围睡眠，16 ms 走 `msleep`。

- **能力是注入的，不是测出来的。** 源码上，[HPD 高](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_display.c#L255-L291)先读 DPCD，再读 LTTPR，最后[重读接收端能力](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/dp/dp_panel.c#L182-L208)。[公共能力读取](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/display/drm_dp_helper.c#L3032-L3074)对低于 1.4 的版本逐字节读，并不拒绝；计数字节 `0x80` 解为 1，切换透明再非透明成功才采用。扩展能力可替换基础版本，重读、限速或模式设置失败会改变前提。回放直接设置缓存字段，没验证实物有中继器，更不能把设备树 PS8830 等同于 LTTPR。
- **匹配等待位置仍不唯一。** 每段接收端四次轮询可按时钟恢复/通道均衡分为 1+3、2+2、3+1。USB 持有者取 0–2。流关闭前计数 8 可来自一次 HPD、另六份独立引用及流本身，也可来自重复探测及流；最终关流、拔出并归还独立引用后，模型可剩 0 或 6。四版分别 54、54、27、54 组相同的 DP 和通用 PHY 序列；`one-ref` 不靠重复探测凑数。
- **每版六个反例。** 无 LTTPR 时可仅 33 次，也可慢到同为 57 次但第 5 组后就等 16 ms；改 1.4 同为 57 次却改变第 17 组后的等待。关闭预读为 41 次，首次写 DEFER 后重试为 58 次。第二轮均衡六次不通过时共 67 次，返回超时；rc4 不检查这次重训结果，模拟视频就绪后仍可报 `power_on`。不是实机训练失败证据。

**验证范围（12 月 18 日）。** `4a046cf` 的四版资源对照与 `502d7c3` 增加训练后的原生 AArch64 检查都已通过。后者 Mac GCC、Clang、Clang UBSan 和 Surface 原生均通过 189 组有序调度及 24 个反例；Mac 另做 60 个原路径变异和 20 个训练/计数变异，均触发断言。按[下方命令](#复现和新回执)复建：64/65/65/65 个补丁零 fuzz，OLED DTB 校验通过，36 个非空 AArch64 ELF 可重定位对象，八种控制对象跨版逐字节相同，四份 `dp_display.o` 及其代码段两两不同。两轮 36 行清单逐字节相同，SHA-256 `93d30372730db5708298aa633867de5ab13e3d436e83220b5d0f93c09967f1ca`。没有安装补丁、模块或改动日用配置。

## 上游改动和不部署的理由

12 月 18 日复核 kernel.org tags：v7.3、v7.4-rc7、next-20261217、稳定 v7.3.9。rc7 的 `dp_ctrl.c` 与 rc4 逐字节相同。next 的 [dp_display.c](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/tree/drivers/gpu/drm/msm/dp/dp_display.c?id=4ec6bc80cce1534fe02ad10f031a47952b7affa7#n649) 已有 `link_ready`、零 sink 提前返回和失败还票，[dp_ctrl.c](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/tree/drivers/gpu/drm/msm/dp/dp_ctrl.c?id=4ec6bc80cce1534fe02ad10f031a47952b7affa7#n2864) 仍有首次开流强制重训且不检查重训返回值的路径；首次训练失败时还会用 DPCD 读而非控制器 HPD 寄存器判断是否继续降速。上述单补丁不是整套 next 行为。

12 月 17 日的 USB 对照：rc7 与 rc4 的 Qualcomm glue 和 repeater 原文件相同；rc7 `host.c` 已有 `props[7]` 和失败路径清指针保护。以下改动在 next-20261216 中分别核对，**不是**同一个修复；不替换已知可启动的 rc4。

- [b39754cc](https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/commit/?id=b39754cc01e9afb9a1f3725c5e6a455584f35725) 仅在 host 且 wakeup 时检查 L2。消失一条日志不等于降低耗电。
- [faa15cd7](https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/commit/?id=faa15cd73bf19cf9a12324ae313211d9a4098d1f) 向 xHCI 传递跳过 PHY 管理属性。属性数组另有 `81cd3d51`（6→7）与 `1caeba3a`（7→8）两次为终止项留空间的修复。回放中的 skip 是**注入开关**，未用这组补丁构建或验证恢复。
- [7de1b8c8](https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/commit/?id=7de1b8c87e052a642447be77f2a7553e6016365a) 在特定 `dwc3_core_exit()` 后传递并消费 `xhci_power_lost`，改变恢复时是否重建控制器。报告机是 SM8850、s2idle；本机 rc4 普通 `xhci_plat_resume()` 向公共入口传 false，随后与 `priv->power_lost` 取或；DWC3 平台数据只有 `plat_start`，没有这个恢复回调。这个改动可能影响所有下游设备，不能和单颗中继器关断合并验收。
- 唯一编入本项对照的是 [a6d71ecf](https://git.kernel.org/pub/scm/linux/kernel/git/phy/linux-phy.git/commit/?id=a6d71ecf65b357ae036012bc84b313b2e4fff679)，报告针对 **Glymur / SMB2370**，不是本机 SMB2360。共用驱动在反序撤销供电前写 `EUSB2_EN_CTL1=0`，不检查写入返回值。

[真实函数回放](../tests/denali-eusb2.py)每版运行 32 组正常调度、4 组 autoresume 失败和写入、撤票、超时、移除反例。单个 HS 根 hub、DWC3、SNPS、内层中继器；[夹具](../tests/denali-eusb2.c)代替硬件、时序、锁、调度和部分核心初始化。不是完整内核、SuperSpeed、DP 或外设模拟。

1. 冷启不跳过 HCD 时 HS 有两份 init/power 引用，内层只 init 一次。正常系统挂起可归还 HCD 引用，不能假定一定滞留。若根 hub 已自动挂起且远程唤醒设置需改变，`choose_wakeup()` 尝试 autoresume；在模型的根唤醒禁用、autoresume 成功且父唤醒禁用时，能走到最终 exit。若无需改变或 autoresume 失败，则可能跳过非自动挂起的归还，下次非自动恢复又增加引用；不重置计数再跑一轮，仍可阻止最终 exit。清醒状态不能证明实机走了哪条分支。
2. 候选清位失败仍继续撤票；反过来，若清位成功、先释放 `vdd3` 后 `vdd18` 失败，bulk 回滚可恢复供电引用，内层 `phy_exit()` 失败保留引用，外层却报告成功。恢复可跳过中继器重新使能和就绪轮询，模型中最后的写入仍是零。另测初始化轮询超时和未初始化即移除，移除不是挂起。**这不是 PMIC 寄存器读回或实机故障**；在恢复失败路径闭合前不推广此改动。

## 复现和新回执

从干净的 `surface.nix` 及其 `flake.lock` 在接电的原生 AArch64 上执行。无需私有 UKI、旧系统日志、MSI 或插入 USB 设备。历史真机结果需要原始私有文件，合成测试不能重建它们。

```bash
set -e
for check in denali-eusb2 denali-dp-plug denali-battery-cycle denali-battery-journal denali-gen55-check denali-pm-callbacks; do
  out=$(nix build --no-link --print-out-paths --no-write-lock-file --max-jobs 1 --cores 2 ".#checks.aarch64-linux.$check")
  if [[ $check == denali-eusb2 || $check == denali-dp-plug ]]; then sha256sum "$out"; fi
done
```

[构建定义](../pkgs/denali-eusb2-check.nix)在日用补丁栈以及只多一个固定补丁的栈上校验配置、DTB、PHY 指向、源码 SHA-256 和两个目标对象；源码固定于 [rc4](../pkgs/surface-mainline.nix)，补丁 `sha256-aSBded2OVtB5s+vxoWxttXonycLvJYMmr4Dul3syIMw=`，GNU patch 零 fuzz。Surface 原生通过：四行清单 SHA-256 `d1237db258e3047bdab5550a06320476f607fe50b979080ab18fa0c051a90aaa`。SNPS 两版均 14728 字节，SHA-256 `907214b4cc81e808eb9db27460330ea806aa01dccb8c445af575dc7f0edec460`；中继器 11984 → 12088 字节，`348ddcd40428f86e66a683074012f55c9bb005f7bcd32604e9659fbd3ca0cff3` → `1e0c878d7fde49cbc840bd68f81d0a6283ed0462cd3dcf98e5f9aead90f116aa`。只有 AArch64 可重定位对象，不安装模块，不改日用、笔、救援或 Live 内核。

[电池脚本](../scripts/denali-battery-cycle.py)在既有五个清醒快照中记录 `policy.usb_pm`。核对两条真实父子路径、绑定驱动、总线别名、每组唯一的 `1d6b:0002` / `0003` 根 hub，不按号猜角色，也不向下查询外设的 PM。12 月 17 日 Gen 52 一次清醒读取：父控制器和 xHCI `control=on`，四个根 hub `auto`，八项唤醒和 `gpio-keys` 均 disabled。父和 xHCI 均 active，`usb3` active，其余根 suspended。不是两轮旧样本时的读数，不回填，也不要求新一代复制这些值。

[Gen 55 核对和两晚比较](../scripts/denali-gen55-night.py)要求已知并稳定的节点、`control` 和子层 `wakeup`。只有两个父设备与 `gpio-keys` 的 `policy.wake` 由挂起服务重设，例外仅适用于跨轮的睡前值。`usb_runtime_status` 是分时读取的诊断，允许自然变化，不进核对码；未知不补值，明确 `error` 标记本轮另审。通用回放兼容旧记录；缺策略的旧档不能作为正式两晚对照。这只改了取证，不改变电源策略。
