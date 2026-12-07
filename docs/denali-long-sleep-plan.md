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

**L-P｜纯电池的耗电路线，不必等 W 完全修好。** S0 和计量/恢复门通过后，先在一个合适的晚间安排 **2–3 h**：中段电量，先断电并稳定，匹配同一内核/DT、亮屏前后采样方式、盖子、DP/USB、网络与音频状态。取得当前栈的真实基线后只比较一个候选。如果仍接近 2.45 W，回 S3 定位；不靠让机器整夜掉电再确认。只有平均功耗、剩余电量和恢复可靠性允许才升到 **6–8 h，再到完整约 8 h** 的自然电池夜；按已测最坏功耗预留恢复电量，余量不足不排这晚。若同配置 2 h 很低、8 h 又很高，先比两轮能量采样边界、同 boot 单次实睡和驻留占比；只有首尾读数不能定位“第几小时开始耗电”。提前醒、补电、重启或混有长段清醒时间，不能用整夜格数计算 `deep` 功耗。最终 W、P 在可用的同一配置上分别确认，再结项。

## S0/S1 进度（2026-12-07）

- **S0 已通过。** Gen 30 主线已安装并实际启动，`booted-system` 与 `current-system` 均为 `pijyxrdr…`；Gen 29 UKI 安装前后哈希相同。Boot `75e1ebd0…`，stock `qcom_battmgr` `90F22856CF4BF54740460C6` 已绑定，无实验模块或电池黑名单，`s2idle [deep]`、`pm_test=[none]`。初始 AC、DP-2、FullIO 正常；计数 `0/0`。
- **S1 阳性：磁吸断开边沿复现提前恢复。** 校验通过的同 boot 内核日志确认 **19:57:03.482** `PM: suspend entry (deep)`、**19:57:42.571** `PM: suspend exit`；logind 到 **19:58:42.838** 才记录开盖。 机主记 19:57:40（Mac）拔下磁吸，之后每 30 s 操作（约 19:58:10 接回、19:58:40 开盖）；预检 Surface 时钟领先 Mac 约 0.680 s。Surface 19:57:42.572 已观察到同一 boot 的成功计数 `0/0 → 1/0`，BOOTTIME–MONOTONIC 增量 **36.471 s**，盖子仍闭、外电已经离线、DP-2 仍连，`pm_wakeup_irq` 无数据。返回出现在接回和开盖之前，这次不能据此测出重连边沿本身是否也能唤醒。开盖后触控第 2/3 次 A1 重试初始化成功；机主复现红闪，单列，不以初始化 ACK 代替手指实测。此受控断开不等于证明过夜真有断电。已停止短测记录器；私有证据 `~/.local/state/denali-sleep/s1-connect.iBmPttf0/`。不重做 S1。下一步优先看能否独立记录原装供电边沿（无记录设备时，才考虑保持 DP-2、盖子及其他外设不变的另一已知良好供电对照）；不据此改唤醒掩码或直接换掉原装电源作为修复。

## 每轮一页回执

- 记录日期、S/L 编号、唯一变量、内核/DT/固件和 boot ID、所选模式、外电（`ADP1` 与 Qualcomm AC）、`BAT1` 电量区间、盖子和外设。先确认能用实体电源键恢复。原始日志仅留本机私有目录。
- 先验 PM entry=`deep`、exit、成功/失败增量、`ΔCLOCK_BOOTTIME − ΔCLOCK_MONOTONIC`、实际主动唤醒时刻。FullIO 因活跃音流拒绝入睡不计作一次返回；无 wake IRQ 记“无数据”。
- 电池首尾立即读同一个 `BAT1/energy_now`（µWh）；另记时间戳和醒后 +30/+60 s 稳定读数，不把清醒消耗加到睡眠。`ΔWh = (前 − 后) / 10⁶`，`区间均值 W = ΔWh / 两次电量采样相隔小时数`。单列实睡时长、两端清醒时差和仪表误差；短于分辨率则记“不确定”。AC 夜不报电池功耗。可用 [readout](../scripts/denali-suspend-readout.py) 核对两份快照和计数差，未读到不是零；APSS/ADSP/DDR 等可能覆盖清醒边沿，不把各项百分比相加。
- 醒后分项确认：内屏首次点亮及红闪、真实手指/键盘、根盘/NVMe、Wi-Fi/已配对 BT、Sunshine 输出、扬声器可听和独立 MicArray。无相应外设就记未测。红闪只在内屏开盖亮起瞬间观察到，不回推数小时前的唤醒原因。
- 每轮填 **通过 / 否定 / 不确定、证据路径、下一项或退回项**。出现恢复挂死、存储报错、保护音频异常或电量不安全即停止。保留 FullIO 0 dB/GainStep 30、时钟/电源域保护、OLED 重试与独立解锁。不得屏蔽共享 IRQ、关热保护、改充电阈值或凭寄存器猜测强制断电；新内核候选另按仓库上游审查与原生部署流程，主线不自动启用实验。
