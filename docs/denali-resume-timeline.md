# Denali OLED：把恢复时间和离电功耗分开（2026-12-17）

范围是本机非 5G X1E80100 OLED。**先保留日用 PCIe 顺序。** 11 次 `deep` 的 WLAN 链路日志比 NVMe 晚约 416 ms。另三次旧记录直接证实两个主控串行，但 WLAN 的前置条件并不总能提前满足。**416 ms 不是可省时间，更不是睡中能耗。** 未启动新跟踪、睡眠或重启，以下两个内核对照均只生成检查对象，彼此独立，不进普通、救援或 Live 内核。

## 回放已有记录

在 Surface 的 `~/Repos/surface.nix` 用本版脚本；也可用[消费锁对应的不可变源码](denali-platform-qualification.md#gen-55-裸机夜先核对再由机主启动)。仅在采集已结束、随访齐全后执行。`receipt` 指向单次私有电池 JSONL；保存到新文件，不发布日志、标识符或原始回执。

```bash
umask 077
saved=$(mktemp "$HOME/denali-resume.XXXXXXXX") || exit 1
sudo -n python3 -IB scripts/denali-resume-journal.py --cycle "$receipt" >"$saved" &&
  sudo -n python3 -IB scripts/denali-resume-journal.py --cycle "$receipt" --replay "$saved"
```

- [内核时间线](../scripts/denali-resume-journal.py)首先回放电池记录，要求完成 +60 s（最早的旧格式 +30 s），按原 boot 和两条 PM 边沿严格匹配。没有电池原件的历史观察可改用 `--archived "$boot_uuid" "$exit_iso_second_with_offset"`，指定完整 UUID 和含时区的退出整秒；只选择唯一一对 `deep` 边沿，不能据此伪造电池回执。`--replay` 只接受带原件的结果，核对摘要、重算间隔，不重新读日志。摘要用于对应记录，不是签名。
- [共享选择器](../scripts/denali-journal-window.py)限制单 boot、20 s、最多 4096 条筛选结果，按相邻 PM 间隙中点裁剪，拒绝截断、混合、逆序或不唯一的边沿。时间线只认 `LOG_KERN`，设备日志还要匹配子系统、设备和完整消息。输出三元组为 `[journal 收件 µs, printk 源 µs, 固定标签]`，**各减各自的 PM exit**。本机 systemd 262.2 把 `/dev/kmsg` 的同一字段放进两个 `_SOURCE_*` 戳；要求二者一致。这里是 rc4 printk 的 `local_clock()`，不是用户态 BOOTTIME。不要跨列相减、用墙钟算延迟，或拿这两列推算睡眠时长。
- `printk_gaps_us` 仅对唯一的 `cpu_enable` 和恢复区间内各自唯一的标记作差；保留重复和负值，不挑有利的一次。设备名 `mhi0`、`nvme0` 不是历史 PCI 父子关系证明。无版本旧结果按 v1 回放，最多 +5 s；v2 只把精确匹配的触控事件延至 +90 s，其他仍限 +5 s。v3 在 +5 s 窗内另加[两套 USB 主控、根 hub 和直连端口](denali-usb-standby.md#同一-boot-的两次记录)。按原版本回放，不补入新标签。11 轮显示摘要和原 v2 时间线均未改变；Gen 52 两轮各有两条 HS-PHY 告警，只有带外设那次有直连设备复位。

## 十一次日志的共同点

四个 boot，每轮一条 WLAN 主控 L2 超时、零条 NVMe 主控 L2 超时。前者比 `Disabling non-boot CPUs` 早 33.251–35.603 ms，是挂起路径。`LTSSM 0x11` 只说明轮询结束时为 L0。rc4 超时后继续停链；是否保留辅助电源、睡中实际电流不能由此判定。下表均为 printk 毫秒，起点 `Enabling non-boot CPUs`，不是唤醒键、亮屏或首次可用输入。

| 标记 | 11 轮范围 | Gen 52 带 DP-2 与 U 盘 | Gen 52 裸机 |
|---|---:|---:|---:|
| CPU11 up | 18.931–31.328 | 29.290 | 29.699 |
| NVMe 主控 `1bf8000.pcie` link up | 330.182–347.616 | 347.616 | 346.497 |
| WLAN 主控 `1c08000.pcie` link up | 746.212–763.634 | 763.634 | 762.553 |
| mhi0 请求上电 | 804.705–822.997 | 822.221 | 821.134 |
| QMI 目标能力 | 1284.188–1308.450 | 1308.450 | 1304.069 |
| nvme0 队列日志 | 1289.742–1369.028 | 1369.028 | 1327.910 |
| 解冻任务完成 | 1944.357–2167.606 | 2167.606 | 1970.602 |
| PM exit | 2143.518–2396.460 | 2396.460 | 2166.371 |

每轮分别相减，WLAN − NVMe 为 **415.942–416.056 ms，中位 416.028 ms**。WLAN → MHI 请求为 58.476–62.379 ms，随后 83.351–84.576 ms 才报等待 SBL 或 Mission，**不是** Mission 已就绪。再过 387.686–394.062 ms 见 QMI 大块申请失败、准备拆分；7.413–7.791 ms 后见能力消息。这些都在 PM exit **之前**；[另一个约 16.4 s 的认证前等待](denali-wifi-recovery.md)在 exit **之后**。没有把它们当成无线扫描次数、固件执行时间或 DHCP 延迟。

## Gen 55 外屏夜复核

在以上 11 轮之外，[12 月 18 日仅 DP-2 的一轮](denali-platform-qualification.md#gen-55-外屏电池夜)的 v3 离线复算与原投影一致。按 printk，WLAN L2 超时比停 CPU 早 34.718 ms。恢复以 CPU enable 为零：NVMe +339.433、WLAN +755.445（相差 **416.012**）、MHI +814.195、QMI 能力 +1293.517、NVMe 队列 +1345.800、解冻完成 +1962.073、PM exit +2176.456 ms。G6 初始化消息在 printk 的 exit 后 85.134 ms，不是手指输入或首帧。

按 journal，挂起服务开始、holder 停止、TX0–3 读回关闭、释放 render ring、帧停和 WSA 报告分别在 entry 前 9.238、9.010、4.002、3.972、0.252、0.033 s。holder 停止至 TX 关闭约 5.008 s；另按 printk 计算释放至帧停为 3.719 s。与先前两轮的[音频准备次序](denali-platform-qualification.md#按键到-deep两次都能看到约-5-秒和-3537-秒的准备阶段)相符，不能作为整夜高耗电的解释。

另有 [12 月 8 日 ACWake 的外屏恢复跟踪](denali-usb-standby.md#旧外屏跟踪里的-57-组短请求)：DPU.complete 内外屏控制器 57 组短请求的首尾跨度 160.820 ms，与两次训练和清图样的模拟次序相容。不是本轮计时，不和本轮 printk 或 journal 相加，不代表可安全取消重训。

## WLAN 超时能反推出什么

仅针对锁定 rc4 的普通 `deep`，不外推到其他控制器或休眠到磁盘：

1. [Qcom 分配](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/controller/dwc/pcie-qcom.c#L2303-L2324)把控制器清零，这一路未设 `suspend_poweroff`、`skip_l23_ready`。因此[出现 L2 超时](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/controller/dwc/pcie-designware-host.c#L1238-L1314)意味着入口时链路检查为真、**D3cold 的软件准入检查通过**，并已请求 PME_Turn_Off。不是确认收到了 Ack。没出现该日志的根盘则不能反推走了哪条分支。
2. [准入逻辑](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/controller/pci-host-common.c#L269-L326)遍历的是整条总线，**也包括根端口**。只忽略既没驱动也未使能的设备；其余此刻的 `current_state` 必须是 **D3hot**，不是 D3cold，且允许唤醒者必须有 D3cold PME 能力。任一个符合条件的唤醒者就会令 `skip_pwrctrl_off=true`。即使报同样的 L2 超时，主控仍可能走两条不同的供电路径。
3. Gen 52 该 boot 的内核枚举消息 `PME# supported from` 中，域 4 根端口、WLAN、域 6 根端口均列出 D3cold，NVMe 端点只在这两档中列出 D3hot。12 月 17 日清醒只读的 `power/wakeup` 依次是 **disabled、disabled、enabled、disabled**。如果设备均参与、链路已起、状态均为 D3hot 且权限到 noirq 不变，域 4 应调用 pwrctrl 关电遍历，域 6 则应跳过。这不是说根盘一定有这样的 pwrctrl 子设备或必然保电。四项 `d3cold_allowed=1` 也不能代替上述检查。旧电池回执没有这四项唤醒权限，不回填。
4. [Qcom deinit](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/controller/dwc/pcie-qcom.c#L1548-L1565)在两条分支都先断言 PERST#，后关闭 PHY 并调用控制器 deinit。只有不跳过时才在中间请求 [pwrctrl](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pwrctrl/core.c#L186-L237)。它还需节点匹配、设备存在、持设备锁时驱动仍绑定；下层关电失败可以只记错。WLAN 释放自己的使能也不代表蓝牙释放同一组电源。**回调返回零不能证明电气断电。**

新的[电池回执](../scripts/denali-battery-cycle.py)只在原有清醒快照中，按两个主控下的直连 BDF 和驱动核对 `policy.pcie_wake`。这是[驱动核心的许可](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/power/sysfs.c#L323-L329)，不读 PCI 配置空间，不查询无线或存储设备，不代表 noirq 瞬间、实际唤醒源或链路状态。没有增加采样轮次。两晚四项各自稳定且一致才合并展示；不要求改成 Gen 52 的值。

## 三次回调的直接证据

12 月 3 日两份不同的私有 `wake-display` 档案（A 含一轮，B 含两轮），不把副本、其他日期或上表按相似数字配对。可用 `sudo -n python3 -IB scripts/denali-pm-callbacks.py "$archive"` 单独离线回放。`archive` 是原 `baseline`、`events`、`trace.log` 所在目录，**不是** tracefs。加 `--usb` 可另验[当时两条 USB 链的父子顺序](denali-usb-standby.md#旧回调里的附件差异)，默认结果不变。没有原档也能运行下方合成测试，但不能复原真机时序。

[解析器](../scripts/denali-pm-callbacks.py)限 `7.4.0-rc4-Surface`、`[boot]`、四个原事件及至多 4 MiB 常规文件。按阶段、任务和完整驱动/设备标签配对；同一任务不允许重入，不要求同一 CPU。按父设备、回调层次和方向复核选中设备，要求七个被分析阶段完整、每对 `err=0`、到达 `dpm_complete` 入口。只输出固定标签、相对时间、是否为阶段任务和汇总。两份都缺最后一次 `dpm_complete` 结束，B 还截在末行；明确标出，不分析该阶段。未见 LOST，但没有每 CPU 丢失统计，不能声称无丢失。`machine_suspend` 只校验顺序，不以它的两个相同时间戳否定睡眠。

每轮 `dpm_resume_noirq[16]` 各 44 对回调。单位 µs，区间相对本轮该阶段开始。两个主控都是**同一阶段任务的 `noirq power domain`**，三次交集都是零。区间包含电源域和设备处理，不是某个函数的独占耗时。

| 轮次 | 阶段总长 | NVMe 主控起止（耗时） | WLAN 主控起止（耗时） | 两者间隙 | WLAN QMP 平台回调起止 |
|---|---:|---:|---:|---:|---:|
| A | 728569 | 2695–311422（308727） | 311621–727364（415743） | 199 | 311425–311432 |
| B1 | 727870 | 2514–310666（308152） | 311127–726728（415601） | 461 | 2342–2363 |
| B2 | 727012 | 1660–309833（308173） | 310365–725877（415512） | 532 | 1468–1480 |

- 三轮 PCI 端点由其他任务执行，NVMe 的 noirq 为 790–844 µs，与 WLAN 主控部分重叠；WLAN 端点的 noirq 为 763–767 µs，在自己的主控之后。不要把 PCI 端点与平台主控合为一条串行链。
- WLAN 端点的 `late bus [suspend]` 分别 82.271 / 82.025 / 81.637 ms。`early bus [resume]` 分别 **520.528 / 518.435 / 518.684 ms**，接近其阶段总长 522.627 / 520.348 / 520.877 ms；随后普通 `bus [resume]` 还有 **207.629 / 194.236 / 201.140 ms**。rc4 [PCI 核心](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pci-driver.c#L1023-L1092)分阶段调用；[ath12k](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/net/wireless/ath/ath12k/core.c#L135-L253)在适用的 OFF 状态先重新初始化 completion 并经 HIF 上电，普通 resume 再等 `restart_completed`。这是总线回调边界，不是上述内部函数或固件单独耗时，也不是发生崩溃的证据。
- 独立的旧 [BT-off 短测](denali-battery-standby-next-round.md#bt-off-单变量短测12-月-10-日驻留未改善)（`-Surface-ACWake`，跟踪前已关闭蓝牙，外层恢复复核非零），`deep`、`[boot]`、114/114，12 CPU 的 overrun、commit overrun 和 dropped events 均为 0，五个目标无 probe miss。`ath12k_pci_power_down(suspend=1)` 在 suspend_late 起点后 10.821 ms；WLAN disable 入口在 suspend_noirq 后 36.531 ms，enable 入口在 resume_noirq 后 324.769 ms，三者各一次；两种 BT 入口各零次。不能据此判定 BT 电平。enable 至阶段末的 **409.088 ms 不是 enable 耗时**。没有函数返回、GPIO、共享供电或睡中功率读回。未重开探针。

## 只改 WLAN 主控也不一定并行

[社区内核](https://github.com/FadyAckad/linux-sp11/blob/b7793e2fa5ffecffc18ace2fd02472be1ef81f73/drivers/pci/controller/dwc/pcie-qcom.c#L2337)在 probe 里广泛启用异步系统 PM。日用 rc4 的 `PROBE_PREFER_ASYNCHRONOUS` 只管探测；PCI 设备、桥的异步标志也不会传给平台主控。[本地对照](../pkgs/patches/denali-pcie-wlan-async-check.patch)只允许 OLED、X1E80100、域 4、同桥已枚举 `0004:01:00.0`、Qualcomm 1107、网络类别和 DT 全匹配；不改 NVMe 主控。它同时影响挂起和恢复，不能只验一个方向。

1. [rc4 PM 核心](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/power/main.c#L694-L945)先清理状态并派发可异步的根，再遍历列表。父设备和供应者完成时可提前排队子设备、消费者，并非等走到 WLAN 那一项才排队。但异步任务要等父设备和有效的直接供应者完成。`no_pm_callbacks` 或运行时 `pm_runtime_no_callbacks()` 不等于 `power.no_pm`。
2. Gen 52 的 WLAN 主控直接依赖 GCC、四个 interconnect、regulator.0 和 `phy-1c0e000.phy.N` 类设备。后者是 `1c0e000.phy` 的子设备，[PHY 核心建的是 stateless link](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/phy/phy-core.c#L911-L937)，`not tracked` 不等于没有 PM 等待。旧记录的 `dpm_prepare` 中，前几类均较早；A 的 WLAN PHY 及其类设备在 NVMe 主控**之后**，B 的两者都在其**之前**。类设备没有独立 noirq 回调时间戳，不能把平台回调结束当成类设备完成。
3. [提取器](../tests/denali-pcie-async.py)和[缩减图](../tests/denali-pcie-async.c)运行真实 `dpm_noirq_resume_devices()` 列表循环和排队/等待函数。代入上述两种顺序及当前直接依赖，模拟同步 PHY 和一旦允许便能立即运行的 WLAN 任务。A 即使提前排队，NVMe 开始时仍缺 PHY；B 在有队列容量且启用候选时**可以**提前满足直接等待。队列失败退回同步；给 B 模拟额外的 PMU 直接等待也会消除这个机会。不是对旧 boot 的完整设备图、锁、调度、时长或硬件并发的复原。
4. 实机 `wcn7850-pmu` 是 `pci-pwrctrl-pwrseq` 平台子设备和蓝牙 `serial0-0` 的供应者，**不是**主控直接等待项。主控却可在 noirq 内经子设备调用电源序列。`pwrseq_enable()` 的状态锁保护单元计数，不覆盖之后的 `post_enable`；电源域锁也不覆盖整个主控初始化。两路 GDSC 不同不等于共享时钟、ICC、稳压器、引脚及 WLAN/BT 顺序都安全。挂起反向等待也必须保留。故不推广此标志、不改变 `pm_async` 或存储顺序。

## 为什么不能从 416 反推四次等待

- rc4 [WCN7850](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/sequencing/pwrseq-qcom-wcn.c#L416-L433) 的 `pwup_delay_ms=100`，没有额外的 `gpio_enable_delay_ms`。仅在相应 pwrctrl 路径实际启用并进入 `post_enable` 才算；`skip_pwrctrl_off`、已上电的描述符和失败分支都要区分。
- `qcom_pcie_perst_deassert()` 先等 100 ms，GPIO 遍历后还有 1–1.5 ms 的 `usleep_range`，不能因 WLAN 端没找到 reset GPIO 就抹掉这两处。DWC `dw_pcie_wait_for_link()` 检查失败一次等 **90** ms，最多十次。成功后最大代际大于 2 再等 100 ms 才打印链路。DT 未写最大速率时可从硬件能力缓存，打印的是协商结果。遵守[复位和配置时间](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pci.h#L26-L75)。
- [定时器对照](../tests/denali-pcie-timers.py)编译 rc4 `msleep`、`calc_wheel_index`、`calc_index` 和上述等待函数；[测试桩](../tests/denali-pcie-timers.c)假定 HZ=1000、轮基准等于当前 tick、理想到期即调度。这时 90/100 tick 进入 8 tick 桶，到期值为 `((expires >> 3) + 1) << 3`，**不是**固定加 4 ms。以刚好对齐的前一桶为零，首等前 4–11 tick、释放后跨 1–2 tick，100+100+90+100 可到 416；首等前 12–19 tick、不走上电等待、两次轮询，100+90+90+100 也可到 416。后者是算术反例，不是本机路径认定。不缩短任何等待。

## 上游 ASPM 恢复修复单独审查

12 月 17 日在 kernel.org `git ls-remote --tags --refs` 同查主线 `v7.3`、`v7.4-rc7`，集成树 `next-20261216` 和 stable `v7.3.9`。rc4 与 rc7 的 `pcie-qcom.c` 相同。PCI 树 `04c8883c61a1a55b006293d564b21ac55c785517` 与 [next-20261216](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=7689e5ba871e9f586cf016f475187f3a31f645bd) 均有 [50844983934e](https://git.kernel.org/pub/scm/linux/kernel/git/pci/pci.git/commit/?id=50844983934e98872a242b471a27e659f8bf7891)。这不是异步补丁，也不是同树的 shutdown、磁盘休眠 freeze 阶段强制停主控或 Nord 配置；该树普通挂起仍传 `force=false`。保留日用 rc4 和原 FullIO 栈。

- 本机两条主控均匹配 `cfg_sc8280xp → ops_1_21_0 → qcom_pcie_host_post_init_2_7_0`。首次枚举成功后对下游请求 D0 和 ASPM。根端口没有更上一级 PCIe 桥，[链路查找](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pcie/aspm.c#L1463-L1475)可返回空；端点找到链路后设置的是 ASPM 和 CLKPM 默认值，实际配置仍受策略、能力与禁用位限制，缓存状态相等还可直接返回。rc4 的 [DWC 恢复](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/controller/dwc/pcie-designware-host.c#L1317-L1346)还会在清除 `suspended` 前再次调用 `post_init`，先于下游配置恢复。D0 请求即使失败，原回调仍尝试启用链路状态。上游在有 PCIe 交换机的拓扑见过不可访问；本机两路直连，11 轮从 entry 到 exit 后 5 s，按 PCI 设备和驱动名筛选未见 `device inaccessible` 转 D0 或拒绝转 D0 的对应消息。
- 修复只在 `suspended` 为真时跳过这次遍历，**两个主控都会改变**。不关 ASPM、不改冷启动和 `broken_l1ss_resume`，也不删除 PCI 核心常规恢复。[PCI 核心](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pci.c#L1680-L1745)保存和恢复 LNKCTL；[两端的 L1SS](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pcie/aspm.c#L83-L206)在恢复端点时成对处理，需要能力和两份保存空间。Gen 52 清醒时策略 default，两端点 sysfs 的 L1、L1.1/1.2 ASPM、L1.1/1.2 PCI-PM 标志都为 1；属性返回 `link->aspm_enabled` 软件值，不证明寄存器或实际驻留。ath12k 在固件启动时还可自行临时关闭 ASPM。
- `broken_l1ss_resume` 的独立影响：[pci_suspend_retains_context()](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/pci/pci.c#L2965-L2989) 返回假。[nvme_suspend()](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/nvme/host/pci.c#L4154-L4197) 先置 `last_ps=U32_MAX`，据此尝试 `nvme_disable_prepare_reset(..., true)` 而不是仅调协议电源档；随后 `nvme_resume()` 应请求调度重置。普通内核和候选均保留这条保护，不用队列日志猜重置起止。
- [提取器](../tests/denali-pcie-aspm.py)核对源文件并只允许增加上游三行；[测试桩](../tests/denali-pcie-aspm.c)对每版运行 18,432 组有链路的挂起输入（根端口和端点各 96 种，分别代入 L2_IDLE 和 L0 超时），另验无链路绕过遍历。真实函数包括 D3cold 准入、DWC 挂起与恢复、Qcom deinit/post-init、PCI noirq 恢复和 PCIe/L1SS 保存恢复。每版从 D3hot 起对 48 组位模式和保存区条件各代入两种过早 D0 请求结果，另验跳过恢复、缺回调与初始化/训练失败。配置空间、访问结果、轮询、时钟和硬件操作均为模拟；不执行 NVMe 重置。两版都保留冷遍历，候选没有早访问；缺任一 L1SS 保存区时两版都不恢复该对。它是恢复正确性候选，不是本机已证实的功耗修复。优先于调度实验审查，但须另验根盘启动、回退、ZFS、WLAN/BT 和多轮恢复。

## 触控窗口

同一批 11 轮，v2 有 9 轮控制器初始化消息，5 轮有首个有效 HEAT。以下用 **journal 收件**相对 exit 的秒，以便和 Niri/logind 的开盖记录排顺序，不能当作物理开盖时间或面板供电。

- 两轮 A1 超时后停等 OLED（+1.309 / +1.244），开盖记录约 +60.27 / +30.45，第二次派发 +61.238 / +31.423，初始化 +62.211 / +32.383。旧 5 s 窗看不到后半段。
- 另两轮各有三次 A1 等待失败和两次 OLED 已启用的再派发，末次失败 +6.185 / +6.013，早于开盖记录 +8.181 / +33.007，窗口内无初始化。第一轮受相邻周期裁剪只看到 +17.133 s。`first_wait_timeout` 指本次交换的 response 0，不是第几次恢复；`no_retry` 只表示无重试后缀，不能孤立认定耗尽。
- 两轮 `set-feature05` 超时后同样有初始化和首个有效 HEAT，不能归为 A1。Gen 52 两次初始化的 **printk** 时间分别 −102.507 / +84.705 ms。初始化后还要等 HEAT，HEAT 也不证明真手指、锁屏状态或首帧。没有记录不等于失败。

保留[冷恢复和现有三次预算](denali-oled-resume-candidate.md)。上述两次耗尽发生在 Gen 30 的 `sleep` 配置，不能当成现行 OFF 路径两次复现。已分别[离线对照重复派发和最后一次重试的开盖条件](denali-touch-retry.md)：只认 `gpio-keys` 的 `SW_LID`，不用 SAM 的 `SW_TABLET_MODE`。均未部署，未改唤醒源。

## 从锁定源码复核

在原生 AArch64 的 `~/Repos/surface.nix`，接外电、确认内存余量后串行运行。只用仓库和固定公开依赖，不需要旧机的日志、私有固件或安装介质。

```bash
for check in denali-battery-cycle denali-pm-callbacks denali-pcie-timers \
             denali-pcie-wlan-async denali-pcie-aspm-restore; do
  nix build --no-link --print-out-paths -L --max-jobs 1 --cores 2 \
    --no-write-lock-file ".#checks.aarch64-linux.$check" || exit 1
done
```

[两个独立对象检查](../pkgs/denali-pcie-async-check.nix)使用[固定 rc4](../pkgs/surface-mainline.nix)日用补丁栈；GNU patch 零 fuzz，ASPM 补丁在 1166 行、偏移 −8。`cc6083a` 原生回调测试 7 项、异步选择 1024 组和上述列表对照通过。`279c110` 原生 ASPM 两版均通过，`2e8695b` 加入挂起矩阵及两种 D0 结果后原生再过，对象清单不变。四个对象按日用、候选各 `pcie-qcom.o`、`pcie-designware-host.o` 顺序在各自目录用 `sha256sum` 输出文件名和摘要；再对四行清单取 SHA-256。两份 DWC 对照均与日用逐字节一致（31,752 B），所有对象为 AArch64 REL。

| 检查 | `pcie-qcom.o` 字节 | 清单或模型输出 SHA-256 |
|---|---:|---|
| WLAN 异步 | 79320 → 80080 | `7c056c4bead29c6a0c15df7bc73f4d94ccf755e5342b5f221c0fa53607e4fc4c` |
| ASPM 恢复 | 79320 → 79352 | `668b99268e6948898dfb01412da6da164c1cdd93f982a63921aee62e153c1120` |
| 定时器 | 不生成内核对象 | `1960b128d16394a71508a32390a8f0811c63ce7b064f63988b69c538b2b137b9` |

Mac 对错误域、漏释放、漏父等待、误等 sync-only、上一阶段残留、延迟派发和两种入队失败处理的八个反例均触发断言。改 90 ms、定时轮取整或 WCN 延迟也触发断言，非 1000 Hz 拒绝建模。两版互换 ASPM 预期，以及漏根端口、误判绑定与使能、混淆 D3hot 与 D3cold、略过 PME 能力、丢失或忽略关电门控、超时即失败、丢失上下文限制或未置 suspended 九个变体均触发断言。所有检查都不测硬件时间或电量。离电验收仍按[两晚独立对照](denali-platform-qualification.md#两晚独立对照)，不扣除这些阶段的估计能耗。
