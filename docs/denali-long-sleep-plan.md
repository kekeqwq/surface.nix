# Denali 长休眠修复作业（TODO-#1）

**状态：测试机，未达到日用验收。** 本页是实验顺序，不是部署记录。短测也只在机主晚上有空、明确说可以时做；一次选一项，不提前布防、不远程发起挂起。这里的 `deep` 指 Linux suspend-to-RAM / PSCI `SYSTEM_SUSPEND`，不是 `s2idle` 或写盘休眠。

## 两个故障，两种量法

| 问题 | 已有对照 | 怎样才算改善 |
|---|---|---|
| **W：原装 Surface Connect 外电下提前醒** | 七次首次返回多在入睡后 4 h 16 min～5 h 27 min；02:26 入睡那晚是 07:31 才醒。跳过电池订阅的 B 夜仍在 03:42 合盖返回，08:07 才开盖。旧基线上最先交付的 LPASS/电池 `0x81` 不是固件唤醒原因。 | 在原装磁吸供电、合盖、Sunshine 无头 DP-2 保留的实际组合中，一次连续 `deep` 跨过原故障窗口，直到机主主动唤醒；不是醒后自动再睡。 |
| **P：即使一直睡，整机耗电仍高** | 11 月 30 日电池过夜：实睡 6 h 45 min，电源键主动唤醒，`BAT1` **47.520 → 30.990 Wh**，采样区间均值 **2.448 W、35 个百分点**。更早另一配置的 36 min 短测仅 **0.230 Wh / 约 0.38 W**；内核、外设、电量、取样窗口不匹配，不能说功耗已降到 0.38 W，也不能用两数之差给某个驱动定责。 | 纯电池、中段电量、排除提前醒和醒后空转，用同一电量计的 ΔWh / Δh；另看 APSS、DDR、CXSD、AOSD 驻留来定位，不能拿计数器替代瓦数。 |

暂定工程门槛（非已有成绩）：先以 **8 h ≤2.4 Wh（≤0.30 W）** 晋级，争取 **≤1.6 Wh（≤0.20 W）**；按约 47.5 Wh 满充容量折合约 5% / 3.4%，实测用当次 `energy_full`。W 与 P 必须分别通过，且恢复链正常；短测能唤醒、某个计数增加或一晚没复现都不足以结项。[提前醒原始结论](denali-early-wake-route.md) · [历史功耗及恢复记录](denali-power-touch-no-reboot.md#overnight-battery-deep-on-mainline-and-zfs-2026-11-30)。

## 外部实现：借鉴什么，不移植什么

| 实现 / 原始资料 | 对本机有用的部分 | 不可照搬的边界 |
|---|---|---|
| 同机型 SP11 OLED，geocausa [`0376e25` 实验分解](https://github.com/geocausa/sp11-suspend-resume-public/blob/0376e25/docs/01-standby-power-cxsd-aosd-pld.md) 及[状态矩阵](https://github.com/geocausa/sp11-suspend-resume-public/blob/0376e25/STATUS.md) | 分开验证 ICC 初始带宽、WSA 时钟释放、ADSP 周期活动。作者的 2 h 25 min 对照为 37.100→36.670 Wh，约 **0.178 W**，CXSD/AOSD/DDR 都有长驻留；后续组合的 **0.163 W** 是另一个 80.8 min 样本，不是整夜结果。先查我们缺失的是哪一级。 | 不是我们的内核、音频栈或供电测试。历史本机已见 QCE 相关 ICC 同步、两个 WSA 时钟成功 unvote，`deep` 有 APSS/DDR 但 CXSD/AOSD 未增加。勿重复加 QCE/WSA 补丁；对方也记录过扬声器 detach。PLD 无有界传输和失败后恢复证据，不发送试探消息。 |
| 同 SoC ASUS Vivobook S15，justririll [`4e84b60` 实现与整夜记录](https://github.com/justririll/x1e-sleep/blob/4e84b60eb073e76f8f7190a168c90c0d869b1326/README.md) · [pre/post 采样脚本](https://github.com/justririll/x1e-sleep/blob/4e84b60eb073e76f8f7190a168c90c0d869b1326/vivobook-s15/scripts/sleep-log.sh) | 16.9 h / 2.93 Wh，约 **0.17 W**，CXSD 99.96%；同时查电池能量和固件驻留。其[独立 OLED 电源补丁](https://github.com/justririll/x1e-sleep/blob/4e84b60eb073e76f8f7190a168c90c0d869b1326/vivobook-s15/kernel/dts-vivobook-s15-edp-regulator-not-always-on.patch)说明：即使 SoC 睡得好，外设仍可耗电。 | 作者用的是 **`s2idle`、不同启动/DSP 接管组合、CXSD-only**；不能证明 Denali 的 PSCI `deep`。其开盖约五分钟 GPIO 唤醒已有明确 IRQ，本机是合盖数小时、无 wake IRQ。[本机锁定的 Denali 公共 DTS](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi) 中 `VREG_EDP_3P3` 已是 `regulator-boot-on` 而非 `always-on`；先核对最终 DTB 和消费者，不搬 ASUS 的 GPIO 屏蔽、供电补丁或 AOSD 开关。 |
| SP11 OE [#39 真机核对](https://github.com/ooaklee/linux-surface-pro-11-oe/issues/39#issuecomment-7016022610) | 区分 PSCI `deep` 和 cluster runtime idle；7/7 次睡醒正常不等于低耗电。满电附近 EC 能把 `energy_now` 钉在 `energy_full`；用中段电量，必要时用独立计量复核。 | “拔电两小时仍 100%”不是零功耗；其 runtime idle 限制、USB PHY 恢复改动不是本机数小时提前醒的证据。 |

## 执行队列：只有触发条件成立才做下一项

**S0｜纸面与回退门，不占一个睡眠窗口。** 确认上一轮是否实际 switch 和重启，不以打开 Rex 页代替回执。使用保留温控、FullIO、触控、Steam 的 stock-client 基线（已核对的 `flakes` `f5b150f`），保留可用 UKI/独立救援。只在机主同意的时间切换和重启；随后核对 boot ID、booted/current system、`qcom_battmgr` 已绑定（该构建 `90F22856CF4BF54740460C6`）、比较模块不在、`[deep]`、`pm_test=[none]`。任何一项不符就停，不混用不同代的数据。

| 晚间短测（非全部必跑） | 唯一变化、时长与记录 | 结果怎样决定下一步 |
|---|---|---|
| **S1｜先测磁吸供电边沿是否足以唤醒** | 接原装电源进入 `deep` 并合盖；保留 DP-2 和其他外设。在另一台时钟已对齐的 Mac 记拔下、至少 30 s 后接回、最后主动唤醒三个时刻。全程几分钟，不碰 Surface 键盘或盖子，不靠 SSH 探活。 | 从同一 boot 的 PM entry/exit 判定：拔下醒、接回醒、两者均未醒，或时间不可分。前三者都**不能证明**昨夜有掉电；若边沿可重现，才走 L-W 的供电分支。若都不醒，降低简单重连的优先级。[完整协议](denali-early-wake-route.md#next-decision-can-a-real-surface-connect-power-edge-wake-this-deep)。 |
| **S2｜电池计量和驻留采样能否配对** | 在准备跑 L-P 时做一次 10–15 min 的中段纯电池 `deep`，固定 DP/USB/无线状态，由机主叫醒。新信息是**同一现行栈同一周期**同时取得 BAT1 首尾能量、时钟和固件驻留，不是再做一次“能否睡醒”。如已有同配置合格档案则跳过。 | `BAT1` 钉满、量化大于能量差、统计文件不可读或有额外返回 → 该项不估瓦，先修计量；若只是时长不足以分辨步进，转 ≥2 h。恢复异常先停。 |
| **S3｜有线索才隔离一个耗电消费者** | 回放 S2/L-P：若 DDR 有驻留但 CXSD/AOSD 不进，比较实际内核与上表实现的 ICC/时钟 vote 和 suspend 回调；若驻留已高但瓦数仍高，先核对屏、DP 桥及独立供电路径。**有具体信号才做一对** 5–15 min A/B，例如同一电池基线只移除 Sunshine 无头输出，前提是它能独立拔除且已看到该路径未释放。 | 预测哪条 vote/设备 PM 事件或驻留应变；不变就停这条线。变了还须用 L-P 证明省电，不能把“拔了外设”当日用修复。已知无外屏也提前醒，此项不重查 W。若决定改代码，一版只改一个已定位的消费者，默认关闭，并保留回退。 |

**L-W｜原装外电的唤醒路线，优先级最高。** 只为**新变量或独立证据**安排一个自然夜（预期 ≥8 h，跨过既有最晚约 5½ h 的窗口）。S1 阳性：若有合适的独立供电记录，核对是否在 PM 返回**之前**发生变化；或只换同接口已知良好的电源作对照，最终仍回原装组合验收。墙侧电表不能证明磁吸直流端从未瞬断。S1 阴性/不确定：先离线把已有各晚的入睡/返回分别对齐本地时间、开机后时间和实睡时长，查每次是否同 boot、是否只有一次返回；别机的按开机时长复位不能类推为本机唤醒。有受支持的固件 wake-reason 或单驱动候选再分配长夜。若没有原因锁存，但有替代供电且能保留同一 DP-2/其他外设，可单独排一次“仍是 AC、只换供电路径”的区分夜；若必须同时拆坞或换拓扑就不做。该夜只区分供电组合、不证明具体部件坏，最终回原装组合验收。不为相同的返回后 IRQ 再占一晚。合盖提前返回就是 W 失败，保存证据并停止该候选；不开强制再睡。候选首次通过后再用独立自然夜确认，不能从一次好夜断言修复。

**L-P｜纯电池耗电路线，等 W 通过。** 先恢复原装供电组合的稳定长睡并复验；此前 S2/S3/L-P 仅保留方案，不排实测。随后在计量/恢复门通过后，先在一个合适的晚间安排 **2–3 h**：中段电量，先断电并稳定，匹配同一内核/DT、亮屏前后采样方式、盖子、DP/USB、网络与音频状态。取得当前栈的真实基线后只比较一个候选。如果仍接近 2.45 W，回 S3 定位；不靠让机器整夜掉电再确认。只有平均功耗、剩余电量和恢复可靠性允许才升到 **6–8 h，再到完整约 8 h** 的自然电池夜；按已测最坏功耗预留恢复电量，余量不足不排这晚。若同配置 2 h 很低、8 h 又很高，先比两轮能量采样边界、同 boot 单次实睡和驻留占比；只有首尾读数不能定位“第几小时开始耗电”。提前醒、补电、重启或混有长段清醒时间，不能用整夜格数计算 `deep` 功耗。最终 W、P 在可用的同一配置上分别确认，再结项。

## S0/S1 进度（2026-12-07）

- **S0 已通过。** Gen 30 主线已安装并实际启动，`booted-system` 与 `current-system` 均为 `pijyxrdr…`；Gen 29 UKI 安装前后哈希相同。Boot `75e1ebd0…`，stock `qcom_battmgr` `90F22856CF4BF54740460C6` 已绑定，无实验模块或电池黑名单，`s2idle [deep]`、`pm_test=[none]`。初始 AC、DP-2、FullIO 正常；计数 `0/0`。
- **S1 阳性：磁吸断开边沿复现提前恢复。** 校验通过的同 boot 内核日志确认 **19:57:03.482** `PM: suspend entry (deep)`、**19:57:42.571** `PM: suspend exit`；logind 到 **19:58:42.838** 才记录开盖。 机主记 19:57:40（Mac）拔下磁吸，之后每 30 s 操作（约 19:58:10 接回、19:58:40 开盖）；预检 Surface 时钟领先 Mac 约 0.680 s。Surface 19:57:42.572 已观察到同一 boot 的成功计数 `0/0 → 1/0`，BOOTTIME–MONOTONIC 增量 **36.471 s**，盖子仍闭、外电已经离线、DP-2 仍连，`pm_wakeup_irq` 无数据。返回出现在接回和开盖之前，这次不能据此测出重连边沿本身是否也能唤醒。开盖后触控第 2/3 次 A1 重试初始化成功；机主复现红闪，单列，不以初始化 ACK 代替手指实测。此受控断开不等于证明过夜真有断电。已停止短测记录器；私有证据 `~/.local/state/denali-sleep/s1-connect.iBmPttf0/`。不重做 S1。下一步优先看能否独立记录原装供电边沿（无记录设备时，才考虑保持 DP-2、盖子及其他外设不变的另一已知良好供电对照）；不据此改唤醒掩码或直接换掉原装电源作为修复。

**S1 对自然早醒的鉴别力（同日离线复核）。** 并排读两份已存内核日志：刻意拔电与 03:42 自然返回都出现 PCIe L2 等待超时、Wi-Fi QMI 分配回退、触控 reset 和约 1.3 s 后的 A1 超时；这些共同消息不能区分唤醒原因。已知拔电的首份状态为 `OnExternalPower=false`，自然返回的首份状态仍为 `true`；这不支持“原装电源持续断开”的直接类比，但采样之前的短暂断开并恢复未被覆盖。

**L-W1 准入：先选能检验的对照，不盲跑自然夜。** 有独立记录设备时，固定原装电源和拓扑，在 Surface 睡着、另一台设备记时的条件下取证；若只有墙侧电表，先在醒着时核对实际采样周期和时钟，确认能记录已知变化，并注明它能看见墙侧功率、不保证能检出短磁吸掉线。不要用智能插座切电或用在线状态轮询 Surface。没有合适设备时，可借另一只已知良好、规格匹配的 Surface Connect 电源（优先，同接口）；若只有合规 USB-C PD 直充，则标成**供电路径对照**，不用扩展坞转接，只有 DP-2 和其余外设能保持时才有可比性。一次自然夜跨过 5 h 27 min 的历史窗口；若仍早醒，降低原充电器独有故障的优先级；若整夜没醒，只提升该线索权重，不结案。两个条件都不具备就先不跑 L-W1，也不转去跑 S2。先离线整理历次返回相对开机、入睡及外电边沿的时序和可观测范围；有独立记录或有区别力的干预才约下一次。若决定购置，优先借测或选择规格匹配的已知良好原装 Surface Connect 电源作单变量对照；不把低频墙侧功率计当成磁吸 DC 瞬断检测器，也不把购置或替换本身当作修复。

## W1 修正优先级：电源状态可变，唤醒必须有意

机主明确：搬动机器拔插电源、停电和恢复供电是正常操作。**S1 的可控断开本身就是要修的故障**，无需先证明凌晨是否有掉电。上文借换充电器或记录外电，仅是可能的归因手段，不是当前执行项、验收条件或绕过方案；不需要采购。最终验收同时要求：断开及接入边沿都不结束 `deep`，合盖过夜直到机主主动唤醒，并验证充电/电量更新和正常恢复。只解决电源边沿但仍自然早醒也不算通过。

- **下一次晚间首选：抓已知阳性的断开。** Gen 30 已只读核对 kernel notes `658eecba…`、stock battery build-ID note `8a609e4c…`，均与现存 IPCC 脚本的准入值一致；离线 readout 四个用例通过。仍须在下次实际 boot 先做 awake 链路自检，失败不留探针、不入睡。在一次经机主确认的短睡里，对齐磁吸断开、PSCI 返回/最早 IRQ、IPCC 清除前 ID、GLINK 及到达 Linux 的电池通知。对照既有自然夜数据，分开记录无 wake IRQ、观测窗口和丢失。命中 LPASS 或 SAM 仍只证明交付，不能证明固件选择它为 wake source。
- **另一个晚间短测：接入单独测。** S1 在断开时已醒，不能验证恢复供电。保持其他外设，从纯电池进入 `deep` 后只接回原装 Surface Connect，记时；如果未醒，间隔后主动唤醒。不要用一次已经醒着的接回当阳性或阴性。
- **修正层级。** Gen 30 当前 `surface_serial_hub/power/wakeup` 已是 `disabled`，`pm_wakeup_irq` 无数据；再关 SAM、丢弃用户态 AC 通知、隐藏电量变化，均不是证据支持的修法。先找 Linux 可单独控制的 AC 唤醒源或有文档的固件策略；若 PSCI 已返回才出现 Linux 通知，就转向平台侧，不屏蔽共享 mailbox、GPIO keys 或切断充电。如无可支持的选择性控制，记录限制并寻找上游/厂商路径，不假称已修。

### W1 断开追踪结果（2026-12-07）

同一 Gen 30 boot，清醒链路自检通过。内核 **20:33:37.925** 进入 `deep`，机主 **20:34:20** 拔磁吸时 Key 即亮灯，内核 **20:34:23.201** 退出；内核外的 logind 到 **20:34:53.653** 才收到开盖。机主开盖看到红闪，这不是拔电时亮屏的证据。计数 `1/0 → 2/0`，追踪已退出；私有结果 `~/.local/state/denali-sleep/w1-disconnect.NlkLN72N/`。

完整 **750/750**，解析及丢失检查通过。CPU0 `syscore_resume end` 后：+15 µs IRQ 13 mailbox，+30 µs 清除前 IPCC `3:0`，+41 µs IRQ 246 GLINK，+66/+79 µs 两条 **`NOTIF_BAT_STATUS` (`0x80`)**，+94 µs `arch_timer`，+232 µs 第一条 `CPU_ON`。无 `pm_system_irq_wakeup`，晚到的 IPCC noirq 已是 `0xffffffff`。Gen 22 自然早醒是同类投递路径但载荷 **`0x81`（电池信息）**，不是拔电一样的签名。证据把拔电后的交付缩到 LPASS/PMIC 状态路径，尚无可独立关闭的 Linux AC wake IRQ；不能靠丢弃 `0x80` 修复已发生的 PSCI 返回。后续优先找平台支持的可分离唤醒策略/原因寄存；不重复这次拔电抓取，不屏蔽共享 IRQ。

### 仅内屏对照：唤醒与闪屏拆开（2026-12-07）

同一 Gen 30 boot、原装磁吸和 FIDO Key 保留；`DP-2=disconnected`、`eDP-1=connected`、`Docked=false`。仅在本轮临时阻止 logind 处理合盖动作，避免拔电返回后自动再挂起，不改变内核唤醒线路；记录器收尾后 inhibitor 已释放。机主 **20:41:30 / 20:42:40** 拔磁吸，均见 Key 随即亮；观察器分别在 **20:41:33.189 / 20:42:44.474** 捕获合盖、外电离线的同 boot 返回，实睡差 **33.274 / 34.353 s**，计数 `2/0 → 3/0 → 4/0`，未取得可归属的 wake IRQ。私有时间线 `~/.local/state/denali-sleep/w1-edp-only.4HyKboUk/`，这两轮没有另抓低层 IRQ。**DP-2 不是拔电唤醒必要条件**。

机主确认两次随后开盖，内屏立即亮但都**不闪红**；双输出时另观察到鼠标从无头输出移入内屏发生非红闪烁。双输出是当前可控的显示触发条件，不等于已经定位到 DRM、硬件光标或合成器中的哪一层。显示另线：保持接电和清醒，用跨输出移动做短复现；先记录输出几何/刷新率/VRR 与光标平面、对照外拍与屏幕捕获，必要时评估采集本身是否抑制硬件光标路径；再按证据做单变量比较。不要为红闪重复拔电睡眠。W1 继续查平台电源唤醒，不用拔掉无头输出掩盖显示问题。

### 候选审查：控制 IPCC 子线路，而不是丢弃电池消息

查到 Omarchy 的 [2707 下游补丁（固定 Git blob `d8e7b96…`）](https://api.github.com/repos/omacom/omarchy-pkgs/git/blobs/d8e7b96e8e90c9d1d438f5c9df68d78cf8a9ae45)。作者在同 SoC 的 **Surface Laptop 7 romulus13、USB‑C PD、`deep`** 上报告：关闭 ADSP GLINK edge 的唤醒后，不再在一至三秒内醒，电源键和开盖仍能叫醒。它不是 Denali 磁吸验证，也不是 PMIC 专用开关。Gen 30 运行中没有该 edge 的 `power/wakeup`，而 `ADP1`／电池各自的 sysfs 开关来自 `power_supply_core` 的 wakeup source；`pmic_glink` 和 X1E battmgr 本身没有把它转成 `irq_set_irq_wake()`，不能拿这些开关替代。

与本机源码对上的是：GLINK 的 `IRQF_NO_SUSPEND` 子 IRQ 本来不会被普通 suspend 屏蔽；该补丁使用 `IRQ_DISABLE_UNLAZY`，让 `disable_irq()` 实际到达 IPCC `RECV_SIGNAL_DISABLE`，对具体 `hwirq=0x30000`，**不关 GIC 父 mailbox**。因此存在一个可以在 PSCI 之前干预的候选层级，而不仅是恢复后过滤 `0x80`。但 `3:0` 仍由 PMIC、UCSI、音频和其他 ADSP 客户共享。补丁在 `resume_noirq` 解屏蔽并直接重放 RX，时点早于普通设备 resume；补丁自己的报告也描述了早期 Type-C retimer 访问问题。当前不能原样启用，更不能以唤醒消失为由接受事件丢失、充电状态滞后或音频恢复回归。

下一步按两层处理：优先查源端是否有受支持的单独 AC wake 策略；如果只有 edge 粒度，先确认候选的共同客户在进入前已静止、退出/中止时必定恢复，并保留排队通知且按依赖有序交付，再考虑显式 opt-in 的 Denali 对照。不能证明这些就不部署。验收仍用原装磁吸拔下/接回，以及有意唤醒、输出/音频/充电复核，不重复现有无改变基线。

**源码核验：候选可套用，但不能原样使用。** 把运行内核锁定源码的 `drivers/rpmsg/qcom_glink_smem.c` 取到本地，`git apply --check` 对固定 2707 blob 通过；硬件仓库没有改这一文件的现有补丁。Gen 30 的 GLINK SMEM 是模块，IPCC 内建，这允许先做一份仅涉及 GLINK 的候选，不需要同时改电池、DTS 或 GIC。审查发现不能简单把 `enable_irq()` 推到 systemd 睡眠钩子：`qcom_glink_native_rx()` 首先唤醒阻塞的 TX，再分派 RX；`ucsi_glink.c` 等待其中的读写 ACK，其他 RPMSG 客户也可能在设备恢复时同步等待。反过来，2707 在 `resume_noirq` 直接送达数据，`qcom_glink_native_rx()` 不只回 ACK，也会分发客户端数据、排普通 work；PMIC 由同一回调交付给多个 owner，UCSI 的 notify work 不是 freezable。要把“解开通信以完成设备恢复”与“交付会碰未恢复外设的非请求通知”分开审查，不能只挪回调时点。当前未构建、未部署、未修改 IRQ；不把补丁能套用当成已可测试。

**可复用的恢复顺序修正。** 匹配到 [PMIC GLINK v2 1/5](https://lists.openwall.net/linux-kernel/2026/11/29/715) 和 [v2 2/5](https://lists.openwall.net/linux-kernel/2026/11/29/716)：第二份正是“应答直接交付，通知和服务状态顺序送入 `system_freezable_wq`”。该队列在设备恢复后才解冻；同一系列后面的唤醒策略不纳入本候选。两份补丁按顺序在取自本机内核 pin 的 `ucsi_glink.c`、`pmic_glink.c` 上做了 `git apply --check` 及临时应用，均通过；未部署。上游作者举的是 SM8750 的恢复竞态，不是 Denali 拔电修复。原型还有两个显式门：本机 `battmgr` 现按 **opcode** 识别通知，v2 按 **header type** 优先直送 `REQ_RESP`，必须用正常清醒期的状态查询与磁吸边沿验证真实回包类型（包含订阅确认，不能只看 Linux 发出的类型）；另外 v2 队列至多 64 项，收集溢出/丢失及服务重连，不把“丢通知也不醒”计为通过。即使两门通过，也只覆盖 PMIC GLINK，ADSP 同 edge 的其他客户端仍须单列审查。不修改未证实的 firmware 协议。

清醒协议核验工具：[denali-pmic-header-check.sh](../scripts/denali-pmic-header-check.sh)。仅准入已核对的 AArch64 内核 notes 与 `pmic_glink` 模块 build-ID note，只记 12 字节协议头的 owner/type/opcode 和长度，不记负载。由在场 Rex 认证后限时运行，短暂禁止挂起；在清醒状态读两次原有电池状态属性，中间手工断开/接回磁吸。保存原始计数、检查丢失和探针清理。预期至少见状态查询的真实应答和与电源边沿对齐的 `0x7` 通知；分开列出没观测到的操作码，不为订阅确认重绑模块。若通知以 `REQ_RESP` 类型送达，v2 的通用分流会绕过冻结队列，必须先处理这个不匹配。此项不发新协议命令、不改唤醒策略，不是睡眠测试。

**清醒实机结果：常见电池应答和通知确实分开。** 同一 Gen 30 共 **222/222** 条、采集退出码 0：`owner=32778` 中 **214** 条状态应答 `opcode=0x1/type=1/len=40`，**8** 条上报 `opcode=0x7/type=2/len=16`；没有 UCSI 或订阅确认样本。收尾无运行中的采集器，磁吸已接回。私有记录 `~/.local/state/denali-sleep/w1-pmic-header.bBV6adrl/`。源码还确认了一个不应靠猜的边界：订阅**请求** `0x04` 用 `type=2` 发出，却走 `qcom_battmgr_request()` 同步等待；接收 callback 按 opcode 将 `0x04` 交给应答处理并 `complete(&battmgr->ack)`。未观测到固件回应类型，因此 Denali 候选不能对原来应答路径只按 `type` 归类，优先保留已知同步应答的 opcode 语义，不主动重绑或发送订阅来补样本。下一步的候选门：要同时证明 `0x7` 会延迟到设备恢复、`0x01/0x04` 不被延迟，以及 IPCC 子线路只在目标 `deep` 封闭窗口受控并正确解除；再跑拔电，不单独部署通知补丁冒充唤醒修复。

**原型已通过原生编译，未部署。** `a61f1c7` 的 [源码补丁](../pkgs/patches/denali-deep-ac-wake-comparison.patch) 把两个已知环节合起来：仅显式参数开启、Denali OLED ADSP 对应 IPCC `3:0` 且目标是 `PM_SUSPEND_MEM` 时才屏蔽子线路；返回或中止解除并尝试补读。PMIC 保留同步应答，延后可冻结的通知。`nix build --offline --max-jobs 1 --cores 2 --no-link -L .#checks.aarch64-linux.denali-deep-ac-wake-compile` 在 Gen 30 原生仅构建三个 AArch64 模块并通过 `W=1`/modpost；单元夹具验证 ACK 分类、默认关闭、非 deep 不动作、回退恢复一次和补读失败也解除。检查产物只导出 ELF 报告，不提供可加载模块，也没有系统导入入口。12 月 7 日 kernel.org refs：主线 `v7.4-rc6`、Next `next-20261204`；rc6 对三个相关文件与当前 pin 逐字节相同。下次若考虑可启动候选，先按规定重新查上游，再单独审查硬件 IRQ 复位时序、解屏蔽后的真实报文和同 edge 客户恢复；通过编译不等于拔电不醒。禁止用本检查产物热替换运行中的 GLINK。

**独立启动配置：硬件层求值通过，未构建整机。** `c14e256`/`1e7d3cd` 增加显式 `nixosModules.denali-deep-ac-wake-comparison`：选择独立 `7.4.0-rc4-Surface-ACWake` ABI，未导入时普通内核和参数不变。触控 A1/OLED 恢复模块按选中的内核生成；DTB 仍从对应内核重新走 QCE/ICE、温控、OLED 路径，OpenZFS 改为可按两条锁定 ABI 生成，不复用 Gen 30 模块。Surface 原生 `.#checks.aarch64-linux.denali-deep-ac-wake-selection` 返回候选 ABI、验证明确导入和默认分流、候选触控/DTB；普通 `.#checks.aarch64-linux.denali-native-touch-config` 也已通过。没有改变 `flakes` 工作区或主机锁；完整 host 求值、ZFS 模块、`modules.cer`/UKI、核对回退以及真机短测仍待下一阶段。不要用临时 input override 或手工 UKI。按机主要求，在现有 `flakes/master` 原地迭代，不单开分支；仍保留 Gen 30 实际回退。`flakes` `6a72923` 与硬件 `62f798f` 已同步到 Surface，真实 `.#surface` 求值选中 `7.4.0-rc4-Surface-ACWake` / opt-in 参数。12 月 7 日再次查询 kernel.org 为 `v7.4-rc6`、`next-20261204`；保留已审查 rc4，避免同时换上游基线。在线 dry-run 为 122 个待构建 derivations、22 项缓存下载（其中混有 `master` 已有的桌面依赖更新），尚未起整机编译。构建前发现现行 Gen 30 PipeWire `data-loop.0=TS`，启动辅助返回 1；30 个 CPU/集群温区的 70/80°C 被动和 115°C 应急策略仍在。先只读核实 RTKit 失败原因，不盲重试，也不在该状态发起重载。

**ACWake 短测结果（2026-12-07）：拔电未唤醒。** `flakes` `6a72923` 在原地整机构建并普通 switch；Gen 30 UKI SHA-256 前后一致，实际运行 `7.4.0-rc4-Surface-ACWake`，参数 `Y`。构建三个簇峰值 71.6/70.3/71.2°C，保护音频 ERR 保持 21。带 DP-2 的同 boot `ef6c3f54…` 在 Surface 时钟 21:52:12.529 进入 `deep`；机主 Mac 标记 21:52:51.325 随即拔磁吸，保持合盖且不接回，40.397 s 后 21:53:31.722 标记随后开盖。Surface 时钟快约 0.8 s；日志唯一 PM exit 为 21:53:40.158，在主动开盖标记之后，成功/失败 `0/0 → 1/0`，`pm_wakeup_irq=205` 对应 `gpio_keys`，LPASS 屏蔽及恢复重放均有回执（不拿 noirq 日志的墙钟推断屏蔽开始时刻）。开盖后机主未见红闪；触摸初始化成功、有 HEAT 帧且恢复失败数为 0，尚不代替实测手指；接回后两路 AC online、PMIC 电池 `Full`，FullIO 端点和 keeper 仍在，未代替听感。此次接回发生在清醒后，**不**验收睡中接回、停电周期、自然早醒、红闪修复或长测。PipeWire 此次启动后仍是 `TS`，重负载验收前须另查 RTKit。私有原始回执 `~/.local/state/denali-sleep/acwake-attended.DhVWCGwR/`。

**接回边沿独立短测也通过（同一天、同拓扑、同一 ACWake boot）。** 清醒时先拔磁吸，22:23:21 Mac 检查时 ADP1 和 PMIC AC 均离线。22:23:32.350 Surface 进入 `deep`；22:24:04.315 Mac 标记接回，合盖等 40.872 s，22:24:45.187 标记主动开盖。Surface 只有一次新 PM exit（22:24:50.655），计数 `1/0 → 2/0`，仍是 IRQ205 `gpio_keys`，LPASS 屏蔽与重放均记录。两路 AC 转为 online，PMIC 电池 Full；触摸初始化成功、HEAT 计数增加、恢复错误 0，机主实测 `OK`。两个短测是独立边沿，不等于同一次合盖中断电再复电，也不等于自然过夜。私有证据 `~/.local/state/denali-sleep/acwake-reconnect.Lxnu5n1D/`。

**首个 ACWake 自然夜通过（12 月 7–8 日，完整读回）：** 同 boot `ef6c3f54…`，原装外电和 DP-2 保持。内核 **22:49:42.829** 进入 `deep`，唯一 PM exit **08:24:46.562**；`CLOCK_BOOTTIME−CLOCK_MONOTONIC` 比睡前增 **34,501.017 s（9 h 35 min 1 s）**，`2/0 → 3/0`，`pm_wakeup_irq=205` 对应 `gpio_keys`，与机主 08:24 开盖吻合。两路 AC 在线，未见 PMIC 掉包日志；无红闪是机主观察，不算修复。触摸收到 reset #3，08:24:47.811 在 **`set-feature05`** 超时 `-110`（不是此前 A1 重试耗尽），自动下一次在 **08:24:49.297** 初始化成功，**08:25:04.245** 有首个有效 HEAT；后来 `mode_enabled=1` / `heat_frames=1330`，手指实测记不清，不补记为通过。两份日志一致、快照哈希校验通过、观察器无 stderr 且已停止；私有回执 `~/.local/state/denali-sleep/acwake-night.eU1o16Ba/morning-final/`。不外推到受控断电再来电、跨夜复验或电池功耗。

**下一次长测准备：** 原装磁吸保持接通、DP-2 和外设不变，机主确认当晚可开始后才启用 `scripts/denali-acwake-night.py --follow`，由机主手动挂起合盖，目标自然睡眠 ≥8 h，早晨先记主动开盖/按键时刻，再做手指验证并补一次不带 `--follow` 的快照。观察器只跟随当次启动的日志：保留 PM entry/exit、触摸 A1 及初始化、LPASS mask/replay、掉包信息，在实际恢复、开盖和触摸初始化结果处取只读快照；不捕获坐标，不设置闹钟、定时探活、自动挂起或重新挂起。离线比对同一 boot 的时间、PM 计数和 IRQ；触摸有 HEAT 不代替手测，掉触摸先留快照和日志再重启。只验自然早醒和恢复，不故意断电、不做功耗结论。脚本 Python 语法及 Surface 单次快照已验证，持续跟随尚未启用。

**拔电修复的验收以短测为准（机主确认）。** 不排过夜、不等数小时：在候选实际启动生效后，用 S1 的同条件原装磁吸操作，确认已进入 `deep`，只拔下磁吸，保持合盖约 30 秒，然后由机主用电源键或开盖主动唤醒。以同 boot 日志、计数和真实恢复时刻为准：断开时有 PM exit 即失败；断开不恢复、仅在主动操作后返回且充电和常用设备恢复，才算拔电通过。Key 灯只作提示。通过不外推到接入边沿或此前自然早醒；本轮不安排长测。

## 每轮一页回执

- 记录日期、S/L 编号、唯一变量、内核/DT/固件和 boot ID、所选模式、外电（`ADP1` 与 Qualcomm AC）、`BAT1` 电量区间、盖子和外设。先确认能用实体电源键恢复。原始日志仅留本机私有目录。
- 先验 PM entry=`deep`、exit、成功/失败增量、`ΔCLOCK_BOOTTIME − ΔCLOCK_MONOTONIC`、实际主动唤醒时刻。FullIO 因活跃音流拒绝入睡不计作一次返回；无 wake IRQ 记“无数据”。
- 电池首尾立即读同一个 `BAT1/energy_now`（µWh）；另记时间戳和醒后 +30/+60 s 稳定读数，不把清醒消耗加到睡眠。`ΔWh = (前 − 后) / 10⁶`，`区间均值 W = ΔWh / 两次电量采样相隔小时数`。单列实睡时长、两端清醒时差和仪表误差；短于分辨率则记“不确定”。AC 夜不报电池功耗。可用 [readout](../scripts/denali-suspend-readout.py) 核对两份快照和计数差，未读到不是零；APSS/ADSP/DDR 等可能覆盖清醒边沿，不把各项百分比相加。
- 醒后分项确认：内屏首次点亮及红闪、真实手指/键盘、根盘/NVMe、Wi-Fi/已配对 BT、Sunshine 输出、扬声器可听和独立 MicArray。无相应外设就记未测。红闪只在内屏开盖亮起瞬间观察到，不回推数小时前的唤醒原因。
- 每轮填 **通过 / 否定 / 不确定、证据路径、下一项或退回项**。出现恢复挂死、存储报错、保护音频异常或电量不安全即停止。保留 FullIO 0 dB/GainStep 30、时钟/电源域保护、OLED 重试与独立解锁。不得屏蔽共享 IRQ、关热保护、改充电阈值或凭寄存器猜测强制断电；新内核候选另按仓库上游审查与原生部署流程，主线不自动启用实验。
