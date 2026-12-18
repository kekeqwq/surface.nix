# Surface TODO

原生触屏日常输入和 Latte / Mocha 自动切换（#3）已由机主验收。Surface 仍是测试机。

## 需要机主在场的操作

以下是待办，不是自动执行计划。**不提前布防，不自行睡眠、唤醒或重启**。清醒时的诊断、构建和回放自行推进，免密 sudo 不用开认证页。

- [x] **12 月 17 日机主在场，已正常重启到 [Gen 55](docs/denali-kernel-config.md#gen-55-boot-verification)。** boot ID 已变，启动、当前、选中及默认代均为 55。LUKS2 映射正常、ZFS 健康、系统和用户失败单元均为零；无线已连接，G6 Touch 就绪，内屏与 DP-2 均启用，FullIO keeper 和 holder 运行。仍选 `deep`，挂起计数从新 boot 的 `0/0` 起算。
- [x] **Gen 55 清醒交互回归。** 12 月 17 日机主确认触屏、键盘、触控板及扬声器都正常；跨屏闪烁按下方软件光标对照记录。已进入桌面，未单独确认本次解锁使用的凭据类型。不是睡醒后的回归。
- [ ] **保留槽位仍满，下一次部署前重查回退。** `flakes` `ac4eafd` 已把上限由 3 提到 4；启动项 55（默认及运行中）、54、53、52 齐全，ESP 剩 457/888 MiB。再部署一代会淘汰已知可用的 52；先核对独立救援入口、空间和保留方式。所查 U 盘的 EFI 为 x86-64，不能当 ARM64 救援。
- [x] **12 月 17 日，清醒时锁屏再开盖可重复闪红。** [Gen 55 双屏对照](docs/denali-oled-resume-candidate.md#awake-lid-controls-on-gen-55)：一次未锁屏和两次锁屏均重建内屏，机主反馈锁屏开盖稳定闪红，其他正常。挂起计数一直为 `0/0`，没有睡眠边沿。睡眠不是必要条件；不能据此排除外屏，也未证明是哪一帧。
- [x] **机主确认单屏合盖一直亮，未闪红不算熄屏恢复正常。** 无 DP-2 锁屏合盖约 31 秒未见内屏重建；双屏未锁屏约 97 秒重建未闪，双屏锁屏约 52 秒重建闪红。全程无睡眠。优先查锁屏重建到新锁屏画面可用之间的路径。
- [x] **[单屏合盖熄屏对照](docs/denali-oled-resume-candidate.md#last-output-blanking-is-a-separate-requirement)。** `flakes` `c368c02` 两主题及原生检查通过，Gen 55 深色会话热载。只拔显示头时 DP-2 约 3.27 秒后重连，合盖仍有外屏输出。拔坞后单屏锁屏合盖，实测 DPMS Off、四个 CRTC 均停用，Niri 保留内屏；开盖后已恢复 On，机主反馈未闪红。挂起 `0/0`，不是睡眠验收，也未解决双屏闪红。
- [x] **Gen 55 磁吸键盘反折和拆装（清醒）。** 机主确认反折后键盘停用、触屏可用，翻回和重新吸附后均立即恢复。前后键盘与触控板枚举一致，未记录输入内容；反折时触控板防误触和睡醒恢复未单独确认。
- [x] **Gen 55 单屏亮度、视频和音量。** 12 月 17 日机主反馈三项均正常。内屏保持 2880×1920、120 Hz，Niri、PipeWire、WirePlumber 和 FullIO keeper/holder 无重启。这是接电、清醒、深色热载会话的日用验收，不证明自动亮度、Iris 硬解或睡醒首播。
- [x] **[Gen 55 清醒短双工](docs/fullio-audio-acceptance.md#gen-55-attended-duplex-check)。** 机主确认听到先左后右两声且程序报告 MicArray 按顺序检出两音。事后采集节点已空闲，播放只剩 holder。不是长时响度、PA 启动或睡醒验收。
- [x] **Sunshine 日用串流合格。** 12 月 17 日机主确认一直正常使用，不再单独安排 Moonlight 复测。外屏夜只观察开盖显示和整机离电耗电。
- [ ] **蓝牙外设暂缓。** 12 月 17 日机主确认尚未使用蓝牙、手边没有设备。配对、实际输入或音频、自动重连均未验收，不记故障；有设备后再做，不影响离电待机测试。
- [x] **Gen 55 触屏手势日用验收通过。** 机主每天使用，确认双指缩放和左右边缘拖动正常。不为补计数重复测试。
- [ ] **清醒交互继续。** 确认开盖后无需碰键盘即可亮起且仍锁屏。注意后续输入可能重亮，合盖中接入外屏和已安装系统重新登录尚未验证。机主结束配合后只做独立工作。
- [x] **外屏核对入口已与裸机分开。** [上口 DP-2 观察步骤](docs/denali-platform-qualification.md#gen-55-上口-dp-2-离电观察)已锁定在 `flakes` `e4370bb`；原生模拟检查通过，入口本身不布防、不切代。
- [x] **[12 月 17–18 日上口 DP-2 夜已回放](docs/denali-platform-qualification.md#gen-55-外屏电池夜)。** 无 U 盘，同一 Gen 55 boot 仅一次成功 `deep`，实睡 9 h 02 min 58 s，08:26:25 电源键唤醒。BAT1 37.190 → 20.680 Wh（79% → 44%），读表区间约 1.824 W；Qualcomm 约 1.805 W。首次命令被拒另存，第二份通用采集经机主授权由 logind 发起，随访到 +60 s，非本机按键或裸机验收。无开合盖日志，不凭启用状态判定闪红。授权已用完，不重试。
- [x] **[离线核对驻留与耗电](docs/denali-platform-qualification.md#驻留时间和次数能解释多少耗电)。** Gen 55 外屏夜与 Gen 52 裸机短测的 BAT1 损失比是 53.26。相同非负单价的时间模型上界 23.80，加入整窗计数为 27.76。[双表的 28 个时点](docs/denali-platform-qualification.md#双表的台阶和功率读数)不能校准短测误差；不按模型缺口给外设定责。原生检查 120 项通过，未改录制脚本。
- [ ] **低功耗验收：约 8 h 裸机电池夜。** 启动回归正常后，机主选时间、保存工作、移除外电和两口附件，固定键盘姿态；按[Gen 55 本机核对步骤](docs/denali-platform-qualification.md#gen-55-裸机夜先核对再由机主启动)复核电量、双表、拓扑、实际启动与当前系统、PM 基数和限充缓存。不沿用短测的代号或计数。就绪后尽快按实体电源键，次日按键唤醒，保持离电到 +60 s。记录连续性、耗电和各外设恢复，另选一晚[独立复验](docs/denali-platform-qualification.md#两晚独立对照)。每轮按实睡时长单算预算，保留读表时的清醒开销和缓存条件。
- [x] **[外屏与 USB 共享 PHY 的离线对照](docs/denali-usb-standby.md#外屏控制器和共享-phy-的离线对照)。** 主控和 PHY 引用可分别滞留。四版均通过原生检查，36 个对象及 DTB 核对完成。[旧档的 57 组短请求](docs/denali-usb-standby.md#旧外屏跟踪里的-57-组短请求)全部在恢复显示时；rc4 训练可在合成输入下复现顺序，不能据此判定谁在睡中耗电。未部署对照补丁。
- [ ] **之后按证据选单变量对照。** 对照上述外屏夜和裸机条件，若仍需隔离日用负载，先安排有人值守的短测；另轮才单独测存储。不专门为闪红重复挂起。
- [ ] **有合格候选才约重启。** 先做原生构建、补丁和模块检查、ESP 空间与旧代/救援入口核对。按需要逐项验证 USB-C 对照与空闲时钟、GPU、笔或 Iris，单轮不混入多个变量。每次由机主配合正常重启、解锁及真机交互；保留已知可用代。构建通过不等于已部署或已通过睡醒回归。
- [x] **Gen 55 的 `CONFIG_QCOM_SPMI_ADC5_GEN3=m` 已实机验证。** 两代 UKI 的 DTB 相同。IIO 实见 16 个温度标签、1 个电压标签；八个目标 alarm 全部绑定，延迟探测从 8 降至 0，热区从 51 增至 59，八区均读到温度。`pm8010-thermal` 的父 PMIC 禁用，不是第九个目标。见[原因与依赖](docs/denali-kernel-config.md#pmic-adc-and-the-eight-deferred-temp-alarms-2026-12-17)。
- [ ] **平台性能档接口受 ACPI 门控（仅编译验证，未部署）。** SAM 设备 `01:03:01:00:01`（`ssam:01:03:01:00:01`）注册但 **UNBOUND**：`surface_platform_profile` 已编译（`CONFIG_SURFACE_PLATFORM_PROFILE=m`）却无法 probe，因为共享的 `platform_profile` 核心仍留在 `drivers/acpi/`，其 `platform_profile_init()` 在 `acpi_disabled`（我们是 DT 启动）时直接返回 `-EOPNOTSUPP`。驱动本身 **0 处 ACPI 调用**，纯粹被 ACPI 耦合卡住。上游 next-20261216 已修（`6990411` 把核心抽到 `drivers/platform/profile/`，加 `7cda56ad` 完成清理），**不在** torvalds v7.4-rc7/master。种子里的 `CONFIG_PLATFORM_PROFILE=m` 在 rc4 上是**死符号**（rc4 只有 `ACPI_PLATFORM_PROFILE`），补丁后变活。已做三个检查（对象编译+对照+diff、kconfig），全部通过，均**未部署**，也不进日用内核。不在 Gen 55；如后续部署，重启后核对 `01:03:01:00:01` 有 driver、出现 `/sys/firmware/acpi/platform_profile` 与 `/sys/class/platform-profile/platform-profile-0/`、性能档可选。这是**用户可见的策略旋钮**，本身不改功耗。见[原因与检查](docs/denali-kernel-config.md#platform-profile-is-blocked-by-the-acpi-core-not-by-the-device-2026-12-17)。
- [ ] **四个 qcom_battmgr 上游修复已编译验证（未部署）。** 日用内核仍为 stock rc4。`4f9bf356` 修复卸载时的 client 生命周期，`82d5c85e` 给 enable worker 加锁，`1deea85d` 修复负温转换，`ffce9bb7` 让阈值写入失败返回错误。后者不增加关闭或固件读回功能；**不再写阈值**。`cfbb37e6` 有冲突，未纳入。见[修复与检查](docs/denali-kernel-config.md#four-queued-qcom_battmgr-fixes-checked-on-rc4-2026-12-17)。
- [ ] **两个 SSAM 传输卸载修复已编译验证（未部署）。** `5a73b420` 修复排空循环释放后继续迭代，`44bf8111` 修正待完成列表。`ssh_ptl_shutdown()` 在移除和部分 probe 异常清理中调用，不在普通挂起或重启回调中。Denali 的 SAM 唤醒使用 TLMM 91 的 fwnode IRQ，不需要额外的 GPIO 延迟探测补丁。见[调用链与检查](docs/denali-kernel-config.md#two-queued-ssam-teardown-fixes-checked-on-rc4-2026-12-17)。
- [ ] **surface_battery 挂起竞态修复已编译验证（未部署）。** AC 变化后延迟 5 s 的更新若与控制器挂起重叠，可能触发 WARN。`7b422125` 改用 `system_freezable_wq`。现存日志未见该故障；本机合盖不触发挂起，裸机测量先离电稳定一分钟，不把它当成该竞态复现或节电证据。见[修复与检查](docs/denali-kernel-config.md#one-queued-surface_battery-fix-checked-on-rc4-2026-12-17)。
- [ ] **一个 pmic_glink_altmode 卸载 UAF 修复已编译验证（未部署）。** `dc95951a` 加一个 `pmic_glink_altmode_disable_work()` 动作，在 client、typec handles 与 altmode context 消失前禁用并等待 per-port 和 enable work。rc4 没有任何 unbind 时的工作禁用，所以仍在运行的工作可触碰已释放的 altmode 状态。零 fuzz 应用到 rc4，对象编译+对照+diff 三个检查通过（fixed 23216 B / `sha256-eWIhExXi…`，control 22688 B）。这是本机两个 PS883x retimer 所用的 Type-C altmode 路径；它是**卸载竞态**而非挂起竞态，只在驱动在途工作未完成时卸载才命中，不在挂起路径上。见[修复与检查](docs/denali-kernel-config.md#pmic_glink-altmode--of-node-fixes-2026-12-17)。
- [ ] **两个 adc5-gen3 防御性修复已编译验证（未部署）。** `a843e0f7` 修复辅助设备生命周期，`3d5fc662` 拒绝空 reg。本机 Gen 55 DTB 有两个 reg 单元、没有 `qcom,adc-tm`，两种触发条件均不具备，不作为八个温区上线的前提。见[修复与检查](docs/denali-kernel-config.md#two-queued-adc5-gen3-fixes-checked-on-rc4-2026-12-17)。

## TODO-#1：长期修复 `deep` 提前醒与高耗电

**未完成。优先验证离电低功耗。** Gen 52 带 DP-2 和 U 盘、Gen 55 只带 DP-2 两次整夜均持续睡至电源键唤醒，能耗均远超目标。Gen 52 裸机短测不能代替同代两次裸机整夜验收。现行主机策略是短按电源键挂起、保留 PMIC 键唤醒，合盖不发起挂起；不以醒后再睡替代连续性。物理 VBUS 断电是另一项，不是此项前提。见[本轮结果、下一项和整机验收路线](docs/denali-platform-qualification.md)及[历史实验手册](docs/denali-long-sleep-plan.md)。包括几分钟的短测也等机主**晚上有空并确认**，一次做一项；不提前布防、不远程挂起。此处指 suspend-to-RAM，不启用磁盘休眠。

**已经知道什么**
- 原装 Surface Connect 外电七次提前返回（实睡约 4 h 16 min～5 h 27 min）。Gen 22 的 LPASS → 电池 `0x81` 是 Linux 首先看见的投递，不是固件唤醒原因。12 月 7 日取消订阅后仍在 **03:42** 合盖醒，**08:07** 才开盖；该实验不再重复。[AC 夜时间线与否定结果](docs/denali-early-wake-route.md)。
- 11 月 30 日纯电池 `deep` **6 h 45 min、47.520 → 30.990 Wh、约 2.448 W**，直到电源键唤醒：没有早醒也能很耗电。另一配置的 36 min / ~0.38 W 不能替代同栈长测。[两组功耗记录](docs/denali-power-touch-no-reboot.md#overnight-battery-deep-on-mainline-and-zfs-2026-11-30)。
- 已保留 [OLED 点亮后再用剩余 A1 重试的触控恢复](docs/denali-oled-resume-candidate.md)，有过机主手指实测。内屏在开盖亮起瞬间闪红单列；DP-2 是 Sunshine 无头输出，无外屏视觉对照。仅内屏的两次断电仍提前醒，但开盖均未红闪。12 月 16 日 Gen 52 裸机按键醒后机主反馈一切正常、未见闪红；**没接外屏，不算闪红已修复**。[三次红闪的日志与 Niri 隔离复现](docs/denali-oled-resume-candidate.md#locked-output-reconnection)：锁屏期间重建内屏时可以先出现暗红背景，尚无实机提交或扫描输出证据。不改唤醒策略来掩盖。
- [x] **[跨屏闪烁的清醒对照](docs/denali-oled-resume-candidate.md#cursor-crossing-while-awake)。** Gen 55 双输出，机主确认从 DP-2 移回内屏仍闪。仅关闭独立光标层，机主复试反馈完全不闪。内屏仍为 120 Hz，外屏 60 Hz。Surface 专用配置 `flakes` `cbbe0cc` 已通过两套主题原生检查，当前深色会话已热载；未切换系统代，旧代重新登录或换主题可能恢复旧配置。下次正常部署后复查两种主题的跨屏指针。
- [ ] **触控只随正常回归观察，不单独安排睡眠。** [独占派发和开盖对照](docs/denali-touch-retry.md)原生编译与回放通过，均未部署。旧两轮在 Gen 30 保留模式配置下开盖前耗尽 A1，不能等同现行 OFF。先看日用是否重现，分开核对初始化、首个有效 HEAT 与手指；被动开盖条件仍须复核并发注销、丢事件与等待代价。不加次数、不开盖唤醒、不重绑。
- [x] **[双屏锁屏重建的首帧隔离对照](docs/denali-oled-resume-candidate.md#first-pixels-on-a-private-gles-target-2026-12-18)。** 原版自然排队重绘出暗红；新内屏的合成缓冲区提交前仍红，不透明提交才遮住。只用于检查的黑底候选保留断线、超时和初次锁屏失败的红色警告。两版各 7 项原生通过，直接和锁定输入的结果一致；未接触日用会话，不是 OLED 实测或已修复。
- [ ] **外接时的红闪先查实机显示路径。** Niri 26.04 的 `debug.keep-laptop-panel-on-when-lid-is-closed` 可避开一种合盖拆除内屏的路径，但可能让外屏使用时合盖的 OLED 继续工作，且未证明本机闪红只由这条路径触发。暂不启用；先区分锁屏背景、合成提交和实际扫描输出，不以额外亮屏换未经验证的改善。
- **可能隐患（偶发、难复现，暂只观察）**：曾在清醒使用时无正常关机记录而重启；另一次在执行 `sudo poweroff` 后约 16 秒启动新内核，未能确认曾彻底断电。两件事不并案，也不算已证实关机后自行开机。下次正常关机时观察屏幕是否熄灭后立即重亮；不专门复现。[取证记录](docs/denali-awake-reset-diagnostics.md)。

**按条件逐项执行（不是今晚全做）**
- [x] **S0 回退与预检。** 12 月 7 日实机启动 Gen 30，绑定 stock `qcom_battmgr`；`deep` / `pm_test=[none]`。保留温控、Steam、受保护 FullIO 和 Gen 29 回退 UKI。[实机回执](docs/denali-long-sleep-plan.md#s0s1-进度2026-12-07)。
- [x] **S1 磁吸边沿：断开阳性。** 12 月 7 日内核 `19:57:03.482 deep entry → 19:57:42.571 exit`；机主 `19:57:40` 拔下，实睡 36.471 s，返回时仍合盖且已离线，早于约 19:58:10 接回与 19:58:42.838 开盖。这证明拔下可复现提前恢复，不证明此前夜间曾断电，也未单独检验接回边沿。今晚不重复。
- [x] **S2 电池计量与驻留配对。** 12 月 8 日 ACWake 纯电池实睡 **17 min 55.860 s**，主动开盖，手指触摸实测正常。DDR 计数增加，CXSD/AOSD 两项均为零，APSS 累计值倒退不可用。BAT1 在含约 54 s 清醒的采样区间下降 **2.268 Wh**，只作异常线索，不当作 `deep` 瓦数。见[实测记录](docs/denali-long-sleep-plan.md#s2-电池短测2026-12-08)。
- [x] **S3 已有分钟级和外屏电池夜的 CXSD/AOSD 首尾差分。** [Gen 55 外屏夜](docs/denali-platform-qualification.md#固件和恢复证据)两项分别为 89.77%–89.82%、88.26%–88.31%，整机仍有约 1.82 W；取得差分不等于低功耗通过。 GMU 单独不足；叠加 FullIO 自然空闲等待并限制 USB PHY 和盖子唤醒后，实睡 372.982 s，CXSD 285.095 s、AOSD 279.550 s。第二次仅电源键试验实睡 229.884 s，CXSD 191.511 s、AOSD 188.190 s。Gen 52 这晚[末次 CXSD、AOSD、DDR 区间](docs/denali-platform-qualification.md#恢复瞬间能确认什么)均跨过 APSS 退出，不能把“从未进入”当作 2 W 解释；[历史短测](docs/denali-battery-standby-next-round.md)不能替代长测缺失的睡前固件快照。
- [x] **W1 原装磁吸的两个独立边沿短测。** ACWake 在实际 `deep` 中分别通过拔下和接回；两次只有主动开盖才返回。保留 Gen 30 回退。不主张已定位固件唤醒选择；未测同一轮深睡内先掉电再来电。
- [x] **L-W 外电长测（本轮已验收）。** 原装磁吸、DP-2、合盖的 ACWake 自然夜实睡 **9 h 35 min 1 s**，08:24 主动开盖，唯一 PM exit，IRQ205 `gpio_keys`。无红闪；触摸 `set-feature05` 一次超时后自动恢复并收到有效 HEAT，手指未确认。机主确认本轮测试做完，仅记录，不再安排复测。未做同一轮深睡内断电再来电或多晚复验，不作为已测结果。
- [ ] **L-P 电池长测。** 12 月 8–9 日旧 ACWake 约 2.60 W。12 月 15–16 日 Gen 52 带 DP-2 和 U 盘，实睡 **9 h 54 min 21 s**，BAT1 **38.864 → 19.050 Wh（80% → 39%，区间约 2.00 W）**，未提前醒。睡前双表差 8.744 Wh，不能据此计算版本间节电量。[同栈裸机](docs/denali-platform-qualification.md#12-月-16-日晚裸机筛查)实睡 **39 min 31.828 s**，BAT1 下降 **0.310 Wh**，读表窗约 **0.457 W**，含 **70.013 s** 清醒；CXSD 91.14%–94.10%，AOSD 89.63%–92.59%。Gen 55 外屏夜仅保留上口 DP-2，读表均值仍有 1.824 W。待机主选约 8 h 的裸机夜，不安排 2–3 h 中间档；若单独排查 DP 链，只做另获确认的有人短测。首档 **≤2.4 Wh/8 h（≤0.30 W）**，争取 **≤1.6 Wh/8 h（≤0.20 W）**。
- [ ] **PCIe 恢复与待机分开验。** [11 次日志和三次旧跟踪](docs/denali-resume-timeline.md)中，约 416 ms 的两条链路日志间隔不能当作可省时间。WLAN 异步与上游 ASPM 两个独立对照均已原生编译，未部署。后者也影响根盘，保留 NVMe 上下文丢失保护。电池夜只记录四项 PCIe 唤醒许可，不调整它们。
- [ ] **Wi-Fi 恢复。** Gen 52 [同 boot 两次对照](docs/denali-wifi-recovery.md)：有坞夜 / 裸机短测，PM exit 后 SME 尝试认证 +16.387 / +16.429 s，supplicant CONNECTED +16.686 / +16.680 s，当前 IPv4 创建约 +18.90 / +18.87 s。约 7.24 + 8.90 s 两段由 DRIVER 监管域日志分隔，NM 最后扫描标记接近认证开始；不能把每对重复消息当成两次扫描。[Gen 55 外屏夜](docs/denali-wifi-recovery.md#gen-55-外屏夜)仍为 +16.408 / +16.609 s。扫描起止、激活和首次可用连接未测；不改地址、固件或电源策略。
- [ ] **USB-C 与板级耗电。** [USB 时间线和中继器检查](docs/denali-usb-standby.md)：裸机也有两条 HS-PHY 告警，三轮中只有带 U 盘那次匹配到直连设备复位。已分层记录主控和根 hub 策略。SMB2370 的上游改动在撤销供电失败的模拟中有恢复风险，不装到本机 SMB2360。[PS883x 分层检查](docs/denali-ps883x.md)：清醒空口仍有参考时钟引用，同值的开/关请求在 RPMh 重建时都可被省略。先确认裸机电量；两口 USB 3 正反插、DP、充电与固件交接单独验收。这些检查不改日用内核，不当作已节电或 VBUS 断电。
- [ ] **日用验收。** 同一配置分别通过 W 和 P；醒后内屏、手指/键盘、NVMe、网络、扬声器和独立麦克风可用。记录红闪、未测项和残余风险，不用单次正常唤醒代替结项。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## 历史记录：Denali 电池与挂起的已部署策略（不代表日用验收）

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。早期 Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏；当前 Surface 已单独忽略合盖请求，见 #1。Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下保留早期摸底结果；长睡可靠性与电池功耗以 #1 的实测门槛为准：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证。早期摸底未写阈值，12 月 17 日另有下述写入。
- 早期基线曾验证 85°C 被动温控配置；此后安装的分级温控和实测见[温控记录](docs/denali-power-touch-no-reboot.md)。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。

## Charge-limit probe (2026-12-17)

我在没有先确认回退方法的情况下写了 `qcom-battmgr-bat` 的充电阈值。
原始缓存 `0/0`；写 end=80 后为 `75/80`，尝试把 end 写回 0 被钳制为
`50/55`，再写 end=100 得 `50/100`，最后写 start=95 并再次请求 end=100。
**最后请求和重启前缓存为 `95/100`，不是原样恢复。** 当时接电、两表均报满电
46.680 Wh；没有验证实际启停点、与原策略等价性或跨重启持久性。

- [x] Gen 55 正常重启后只读核对：外电仍在线，驱动缓存从 `95/100` 变为 `0/0`。BAT1 46.680 Wh，Qualcomm 46.213 Wh。**固件是否保留此前请求仍未知。**
- [ ] 在自然使用和充电过程中另记启停行为。单次满电、缓存为零或数值未变
  都不能证明固件策略。不为验证强制放电或再次写入；电池夜注明这次历史。
- rc4 两个 setter 都发送 `enable=1`，sysfs 没有禁用操作。探测时会调用
  `qcom_battmgr_charge_control_thresholds_init()`，但本机没有引用
  `charge_limit_*` NVMEM cells，初始零值不能视作固件回读。没有安装自动限充策略。
  见[驱动与实测边界](docs/denali-platform-qualification.md#充电阈值写入记录2026-12-17)。
