# Surface TODO

原生触屏日常输入和 Latte / Mocha 自动切换（#3）已由机主验收。Surface 仍是测试机。

## 需要机主在场的操作

以下是待办，不是自动执行计划。**不提前布防，不自行睡眠、唤醒或重启**。清醒时的诊断、构建和回放自行推进，免密 sudo 不用开认证页。

- [ ] **验收 Gen 55 启动（当前系统已切到 55，运行中仍是 52）。** 12 月 17 日 [Gen 55 已构建并 switch 成功](docs/denali-kernel-config.md#gen-55-deployment-the-adc-gen3-module-and-a-retention-fix-2026-12-17)，`SWITCH EXIT=0`，**未重启**。切换前先修掉一个真实隐患：原来 `configurationLimit=3` 三代全满，而 **Gen 52 正是在跑的那一代**，直接部署会把运行中系统的 UKI 删掉；`flakes` `ac4eafd` 提到 4 代（在跑的 + 三代回退），ESP 实算四代约占 361/888 MiB。已确认 `configurationLimit` 在构建期写进 `systemd-boot-builder.py`，所以新代自己的 builder 在本次 switch 就按四代裁剪，一步到位。切换后：4 个启动项（55 默认、54、53、52 selected），**Gen 52 的 UKI 完好**，ESP 579→458M，0 failed units，`mem_sleep` 仍 `s2idle [deep]`，suspend 2/0，触控 `mshw0485-touch`、eDP、WLAN、四个 ZFS 数据集、ALSA card 0 全在。**Gen 55 只带一项部署行为变化**：`CONFIG_QCOM_SPMI_ADC5_GEN3=m`（新闭包有 `qcom-spmi-adc5-gen3.ko.zst`，54/52 都没有）。重启后要核对三件 ADC 结果：`adc@9000` 有 driver、八个 `temp-alarm@a00` 离开 `devices_deferred`、出现 PMIC 热区/hwmon；**目前仍是 UNBOUND / 8 deferred / 51 个热区无 PMIC**，因为跑的还是 Gen 52 的内核，切换只改“下次启动什么”。同时核对 Gen 55 实际启动与当前系统一致、ZFS、触控、显示、网络、FullIO 及电源策略；不要仅看同名 release。当前插入的 U 盘所查 EFI 是 x86-64，不可作此确认。
- [ ] **⚠ 保留槽位已满：重启前不得再部署。** 现在是 4 项 / 上限 4，而在跑的仍是 Gen 52。再部署一代（Gen 56）会保留 53/54/55/56 并**删掉 Gen 52 的 UKI**，也就是又一次删掉正在运行系统的启动载荷。因此性能模式修复、三个 qcom_battmgr 修复、Iris 实验等**全部等到机主重启到 Gen 54/55 之后**再部署。重启后 Gen 52 成为可回退项，槽位重新有余量；届时先核对四项都在，再考虑下一轮。另一条路是把上限提到 5（ESP 实算：4 个 UKI 共 220.1 MiB，5 个约 275 MiB，加 134 MiB 无引用残留后占 409/888 MiB，剩 479 MiB 仍够），这样“在跑的 + 四代回退”都留得住；但它要多部署一代才生效，而在跑的还是 Gen 52 时那次部署本身就要先确认安全，所以**重启更简单**。
- [ ] **优先：约 8 h 裸机电池夜。** 启动回归正常后，机主选时间、保存工作、移除外电和两口附件，固定键盘姿态；按[预检和读表步骤](docs/denali-platform-qualification.md)复核电量、双表、拓扑、实际启动与当前系统、PM 基数。不沿用短测的代号或计数。就绪后尽快按实体电源键，次日按键唤醒，保持离电到 +60 s。记录连续性、耗电和各外设恢复，另选一晚独立复验。
- [ ] **之后按证据选单变量对照。** 如需拆分日用负载，先只恢复原上口坞和 DP-2 dummy，不接 U 盘、Key 或外电，有人值守短测；另轮才单独测存储。记录开盖时内屏首帧，不专门为闪红重复挂起。
- [ ] **有合格候选才约重启。** 先做原生构建、补丁和模块检查、ESP 空间与旧代/救援入口核对。按需要逐项验证 USB-C 对照与空闲时钟、GPU、笔或 Iris，单轮不混入多个变量。每次由机主配合正常重启、解锁及真机交互；保留已知可用代。构建通过不等于已部署或已通过睡醒回归。
- [ ] **已备好的内核配置改动，等下一次部署窗口。** `CONFIG_QCOM_SPMI_ADC5_GEN3=m` 已写入代码并通过 kconfig（新哈希 `2e448679…`）和对象编译，但**未部署**，因为新代会顶掉限三下最旧的已启动项。DTB 把 PMIC ADC 声明为 `qcom,spmi-adc5-gen3`，之前只编了 gen2 驱动，所以 ADC 从未绑定，八个 `temp-alarm@a00` 因等不到 `thermal` IIO 通道而**永久 deferred**，所以没有 PMIC 温度区。温度**不是**无人看守：SoC 有 **51** 个热区，SAM 已经绑定 `surface_thermal`（12 路 EC 温度，但其中 `temp1`/`temp12` 稳定读 **−273.1 °C** 的 0 K 哨兵值，无 trip 点）和 `surface_fan`。真正的缺口是**电气读数**：那 17 个通道是电压/电流，没有别的来源。部署并重启后要核对的就三件：`adc@9000` 有 driver、八个 temp-alarm 离开 `devices_deferred`、出现 PMIC 热区/hwmon。见[原因与依赖](docs/denali-kernel-config.md#pmic-adc-and-the-eight-deferred-temp-alarms-2026-12-17)。
- [ ] **性能模式/电池卫士接口被 ACPI 门控卡住（已验证待部署）。** SAM 设备 `01:03:01:00:01`（`ssam:01:03:01:00:01`）注册但 **UNBOUND**：`surface_platform_profile` 已编译（`CONFIG_SURFACE_PLATFORM_PROFILE=m`）却无法 probe，因为共享的 `platform_profile` 核心仍留在 `drivers/acpi/`，其 `platform_profile_init()` 在 `acpi_disabled`（我们是 DT 启动）时直接返回 `-EOPNOTSUPP`。驱动本身 **0 处 ACPI 调用**，纯粹被 ACPI 耦合卡住。上游 next-20261216 已修（`6990411` 把核心抽到 `drivers/platform/profile/`，加 `7cda56ad` 完成清理），**不在** torvalds v7.4-rc7/master。种子里的 `CONFIG_PLATFORM_PROFILE=m` 在 rc4 上是**死符号**（rc4 只有 `ACPI_PLATFORM_PROFILE`），补丁后变活。已做三个检查（对象编译+对照+diff、kconfig），全部通过，均**未部署**，也不进日用内核。部署窗口同 ADC 项，重启后核对 `01:03:01:00:01` 有 driver、出现 `/sys/firmware/acpi/platform_profile` 与 `/sys/class/platform-profile/platform-profile-0/`、性能档可选。这是**用户可见的策略旋钮**，本身不改功耗。见[原因与检查](docs/denali-kernel-config.md#platform-profile-is-blocked-by-the-acpi-core-not-by-the-device-2026-12-17)。
- [ ] **四个 qcom_battmgr 上游修复已编译验证（未部署）。** 日用内核里 `drivers/power/supply/qcom_battmgr.c` 是 **stock rc4**（`denali-battmgr-no-subscription` 只喂独立对照模块，不在内核补丁栈）。三个 stable-tagged 修复零 fuzz 应用到 rc4：`4f9bf356` 卸载时 pmic_glink client 的 use-after-free（改用 release action + `client_gone`/`-ENODEV`，去掉 `devm_work_autocancel`）、`82d5c85e` 让 `qcom_battmgr_enable_worker()` 持 `battmgr->lock`、`1deea85d` 把 `status.temperature` 与 `qcom_battmgr_sc8280xp_convert_temp()` 改 `int` 并把 SM8350 载荷强转 `s32`（否则 −5.00 °C 的 `0xfffffe0c` 会变成 **429496680** 而非 −50）。第四个 `ffce9bb7`（`return charge threshold write errors`）也已零 fuzz 应用到 rc4、与其余三个组合后编译通过（fixed 27656 B / `sha256-0osdbVVd…`，control 27096 B）。它对 Windows 对等性重要：Surface 充电上限正是通过这两个 setter 暴露。12 月 17 日现场探针证明属性可写（写 end=80 读回 75/80），但**驱动没有关闭路径**——`qcom_battmgr_set_charge_control()` 恒发 `enable=1`，sysfs 阈值无法表达“禁用”；原始 0/0 是驱动未初始化缓存（Denali DTS 未接 `charge_limit_*` NVMEM cells），不是固件读回值。探针把固件留在 95/100（充到满、5% 迟滞），与正常充电等价，仍需重启后核验。**当前不影响本机**：实读电池 **299**（29.9 °C），负温度 bug 只在冰点以下才显现；`surface_thermal` 的 −273.1 °C 是 SAM `temp-alarm` 的另一条代码路径，不是这个。第五个 `cfbb37e6` 在 rc4 上 hunk 2–5 冲突（换到另四个之上仍冲突），需更晚的重构，不 fuzz 进去。见[修复与检查](docs/denali-kernel-config.md#four-queued-qcom_battmgr-fixes-checked-on-rc4-2026-12-17)。
- [ ] **两个 SSAM 传输 teardown 修复已编译验证（未部署）。** `ssh_ptl_shutdown()` 在挂起/重启时运行，所以这两个修复就在睡眠路径上。`5a73b420` 修复 use-after-free：两个排空循环对循环变量调用 `ssh_packet_put()`，可能在迭代器前进前释放包；`44bf8111` 修复错误的完成列表：挂起包经 `pending_node` 移入 `complete_q`，但其 `queue_node` 可能仍被队列用于重传。两者零 fuzz 应用到 rc4，且没有任何日用补丁触碰 `ssh_packet_layer.c`。对象编译+对照+diff 三个检查通过（fixed 43688 B / `sha256-AfrkiuR2…`，control 43624 B）。第三个 `56dd7ee4`（`-EPROBE_DEFER`）**未包含**：它只在设备描述 `ssam_wakeup-int` GPIO 时触发，Denali DT 没有该属性。见[修复与检查](docs/denali-kernel-config.md#two-queued-ssam-teardown-fixes-checked-on-rc4-2026-12-17)。
- [ ] **一个 surface_battery 挂起竞态修复已编译验证（未部署）。** 电池表是日用功能，而这条恰好在所用的挂起路径上。当 AC 适配器插入或拔出时，`spwr_external_power_changed()` 在 `system_wq` 上调度一次 5 秒后的电池状态更新，而 `system_wq` **不为挂起冻结**。若系统在 5 秒内开始挂起（拔充电器后立即合盖），工作会在 Surface Aggregator 控制器已挂起后运行，请求在 `ssam_request_do_sync_with_buffer()` 触发 `WARN_ON()`。`7b422125` 把工作移到 `system_freezable_wq`，它在设备挂起前冻结、恢复后解冻；`surface_battery_resume()` 已重查完整状态。零 fuzz 应用到 rc4，对象编译+对照+diff 三个检查通过（fixed 19304 B / `sha256-2AQ+K2bD…`，control 19304 B）。**潜伏而非实发**：journal 中 `ssam_request_do_sync_with_buffer` 计数为 0（本 boot 与所有 boot），从未真正触发该 WARN；触发是拔电边沿加快速合盖的 5 秒窄窗，测试中未产生。见[修复与检查](docs/denali-kernel-config.md#one-queued-surface_battery-fix-checked-on-rc4-2026-12-17)。
- [ ] **一个 pmic_glink_altmode 卸载 UAF 修复已编译验证（未部署）。** `dc95951a` 加一个 `pmic_glink_altmode_disable_work()` 动作，在 client、typec handles 与 altmode context 消失前禁用并等待 per-port 和 enable work。rc4 没有任何 unbind 时的工作禁用，所以仍在运行的工作可触碰已释放的 altmode 状态。零 fuzz 应用到 rc4，对象编译+对照+diff 三个检查通过（fixed 23216 B / `sha256-eWIhExXi…`，control 22688 B）。这是本机两个 PS883x retimer 所用的 Type-C altmode 路径；它是**卸载竞态**而非挂起竞态，只在驱动在途工作未完成时卸载才命中，不在挂起路径上。见[修复与检查](docs/denali-kernel-config.md#pmic_glink-altmode--of-node-fixes-2026-12-17)。
- [ ] **两个 adc5-gen3 修复已编译验证（未部署）。** 这是 **Gen 55 引入的模块**（`CONFIG_QCOM_SPMI_ADC5_GEN3=m`），所以它的正确性决定重启后验收：`adc@9000` 必须绑定、八个 `temp-alarm@a00` 离开 `devices_deferred`、PMIC 热区出现。`a843e0f7`（aux wrapper 和 tm_props 用 devm 分配在父设备上，在父 detach 时释放而非 release 回调，生命周期错误）与 `3d5fc662`（空 reg 属性被当成 `num_sdams == 0` 接受）零 fuzz 应用到 rc4。对象编译+对照+diff 三个检查通过（fixed 28656 B / `sha256-YImGfq9…`，control 28552 B）。另两个 `25d15b41`、`b39f9b4b` **已在 rc4**（反向检测确认），`097eb5d0` 只是 sparse 注解，都被排除。见[修复与检查](docs/denali-kernel-config.md#two-queued-adc5-gen3-fixes-checked-on-rc4-2026-12-17)。

## TODO-#1：长期修复 `deep` 提前醒与高耗电

**未完成。优先验证离电低功耗。** Gen 52 带 DP-2 和 U 盘的一次电池夜未早醒，但能耗不合格；裸机短测已完成，不能代替整夜验收。现行主机策略是短按电源键挂起、保留 PMIC 键唤醒，合盖不发起挂起；不以醒后再睡替代连续性。物理 VBUS 断电是另一项，不是此项前提。见[本轮结果、下一项和整机验收路线](docs/denali-platform-qualification.md)及[历史实验手册](docs/denali-long-sleep-plan.md)。包括几分钟的短测也等机主**晚上有空并确认**，一次做一项；不提前布防、不远程挂起。此处指 suspend-to-RAM，不启用磁盘休眠。

**已经知道什么**
- 原装 Surface Connect 外电七次提前返回（实睡约 4 h 16 min～5 h 27 min）。Gen 22 的 LPASS → 电池 `0x81` 是 Linux 首先看见的投递，不是固件唤醒原因。12 月 7 日取消订阅后仍在 **03:42** 合盖醒，**08:07** 才开盖；该实验不再重复。[AC 夜时间线与否定结果](docs/denali-early-wake-route.md)。
- 11 月 30 日纯电池 `deep` **6 h 45 min、47.520 → 30.990 Wh、约 2.448 W**，直到电源键唤醒：没有早醒也能很耗电。另一配置的 36 min / ~0.38 W 不能替代同栈长测。[两组功耗记录](docs/denali-power-touch-no-reboot.md#overnight-battery-deep-on-mainline-and-zfs-2026-11-30)。
- 已保留 [OLED 点亮后再用剩余 A1 重试的触控恢复](docs/denali-oled-resume-candidate.md)，有过机主手指实测。内屏在开盖亮起瞬间闪红单列；DP-2 是 Sunshine 无头输出，无外屏视觉对照。仅内屏的两次断电仍提前醒，但开盖均未红闪。12 月 16 日 Gen 52 裸机按键醒后机主反馈一切正常、未见闪红；**没接外屏，不算闪红已修复**。[三次红闪的日志与 Niri 隔离复现](docs/denali-oled-resume-candidate.md#locked-output-reconnection)：锁屏期间重建内屏时可以先出现暗红背景，尚无实机提交或扫描输出证据。跨屏鼠标移动的非红闪烁另查，不改唤醒策略来掩盖。
- [ ] **闪红的取舍需要你定。** 源码里只有一个能把重建周期**从结构上去掉**的开关：`debug.keep-laptop-panel-on-when-lid-is-closed`。它在 26.04 里判断为“合盖 + 未开此开关 + 有非内屏连接器”时才会拆内屏，而 `on_resume` 就在恢复时调用它，所以只有接外屏才会闪。打开后内屏不再被拆，也就不再重建。代价是：合盖且外屏在时 OLED 会**一直亮着**（功耗与烧屏，正撞我们正在量的电池目标），且上游把它放在 `debug` 下，Windows 也不这样做。没有开关，也没接外屏时不会闪。要不要为了 Sunshine 无头场景接受这个代价，你定；不定就继续只记录。
- **可能隐患（偶发、难复现，暂只观察）**：曾在清醒使用时无正常关机记录而重启；另一次在执行 `sudo poweroff` 后约 16 秒启动新内核，未能确认曾彻底断电。两件事不并案，也不算已证实关机后自行开机。下次正常关机时观察屏幕是否熄灭后立即重亮；不专门复现。[取证记录](docs/denali-awake-reset-diagnostics.md)。

**按条件逐项执行（不是今晚全做）**
- [x] **S0 回退与预检。** 12 月 7 日实机启动 Gen 30，绑定 stock `qcom_battmgr`；`deep` / `pm_test=[none]`。保留温控、Steam、受保护 FullIO 和 Gen 29 回退 UKI。[实机回执](docs/denali-long-sleep-plan.md#s0s1-进度2026-12-07)。
- [x] **S1 磁吸边沿：断开阳性。** 12 月 7 日内核 `19:57:03.482 deep entry → 19:57:42.571 exit`；机主 `19:57:40` 拔下，实睡 36.471 s，返回时仍合盖且已离线，早于约 19:58:10 接回与 19:58:42.838 开盖。这证明拔下可复现提前恢复，不证明此前夜间曾断电，也未单独检验接回边沿。今晚不重复。
- [x] **S2 电池计量与驻留配对。** 12 月 8 日 ACWake 纯电池实睡 **17 min 55.860 s**，主动开盖，手指触摸实测正常。DDR 计数增加，CXSD/AOSD 两项均为零，APSS 累计值倒退不可用。BAT1 在含约 54 s 清醒的采样区间下降 **2.268 Wh**，只作异常线索，不当作 `deep` 瓦数。见[实测记录](docs/denali-long-sleep-plan.md#s2-电池短测2026-12-08)。
- [ ] **S3 已有分钟级 CXSD/AOSD，待补日用电池夜首尾差分。** GMU 单独不足；叠加 FullIO 自然空闲等待并限制 USB PHY 和盖子唤醒后，实睡 372.982 s，CXSD 285.095 s、AOSD 279.550 s。第二次仅电源键试验实睡 229.884 s，CXSD 191.511 s、AOSD 188.190 s。Gen 52 这晚[末次 CXSD、AOSD、DDR 区间](docs/denali-platform-qualification.md#恢复瞬间能确认什么)均跨过 APSS 退出，不能把“从未进入”当作 2 W 解释；[历史短测](docs/denali-battery-standby-next-round.md)不能替代长测缺失的睡前固件快照。
- [x] **W1 原装磁吸的两个独立边沿短测。** ACWake 在实际 `deep` 中分别通过拔下和接回；两次只有主动开盖才返回。保留 Gen 30 回退。不主张已定位固件唤醒选择；未测同一轮深睡内先掉电再来电。
- [x] **L-W 外电长测（本轮已验收）。** 原装磁吸、DP-2、合盖的 ACWake 自然夜实睡 **9 h 35 min 1 s**，08:24 主动开盖，唯一 PM exit，IRQ205 `gpio_keys`。无红闪；触摸 `set-feature05` 一次超时后自动恢复并收到有效 HEAT，手指未确认。机主确认本轮测试做完，仅记录，不再安排复测。未做同一轮深睡内断电再来电或多晚复验，不作为已测结果。
- [ ] **L-P 电池长测。** 12 月 8–9 日旧 ACWake 约 2.60 W。12 月 15–16 日 Gen 52 带 DP-2 和 U 盘，实睡 **9 h 54 min 21 s**，BAT1 **38.864 → 19.050 Wh（80% → 39%，区间约 2.00 W）**，未提前醒。睡前双表差 8.744 Wh，不能据此计算版本间节电量。[同栈裸机](docs/denali-platform-qualification.md#12-月-16-日晚裸机筛查)实睡 **39 min 31.828 s**，BAT1 下降 **0.310 Wh**，读表窗约 **0.457 W**，含 **70.013 s** 清醒；CXSD 91.14%–94.10%，AOSD 89.63%–92.59%。待机主选约 8 h 的裸机夜，不安排 2–3 h 中间档；若单独排查 DP 链，只做另获确认的有人短测。首档 **≤2.4 Wh/8 h（≤0.30 W）**，争取 **≤1.6 Wh/8 h（≤0.20 W）**。
- [ ] **Wi-Fi 恢复。** Gen 52 [同 boot 两次对照](docs/denali-wifi-recovery.md)：有坞夜 / 裸机短测，PM exit 后 SME 尝试认证 +16.387 / +16.429 s，supplicant CONNECTED +16.686 / +16.680 s，当前 IPv4 创建约 +18.90 / +18.87 s。未定位认证前约 16.4 s 的时间分布，扫描耗时、激活和首次可用连接未测；不改地址、固件或电源策略。
- [ ] **USB-C 与板级耗电。** [PS883x 分层检查](docs/denali-ps883x.md)：清醒空口仍有参考时钟引用，同值的开/关请求在 RPMh 重建时都可被省略。先确认裸机电量；两口 USB 3 正反插、DP、充电与固件交接单独验收。三个检查均不改日用内核，不当作已节电或 VBUS 断电。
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
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 早期基线曾验证 85°C 被动温控配置；此后安装的分级温控和实测见[温控记录](docs/denali-power-touch-no-reboot.md)。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。

## ⚠ Charge-limit probe left firmware in a new state (2026-12-17)

While probing the Surface charge-limit parity feature I wrote
`charge_control_end_threshold` and discovered the driver has **no disable
path**: `qcom_battmgr_set_charge_control()` always sends `enable=1`, and the
sysfs threshold attributes cannot express "off". The original readback `0/0`
was the driver's zero-initialized "no limit configured" cache, not a read
firmware value (the Denali DTS wires no `charge_limit_*` nvmem cells, so
`thresholds_init()` never runs). I restored the closest practical equivalent,
**95/100** (charge to full, 5 % resume hysteresis), which is functionally the
normal charging behaviour.

This is a **firmware state change that outlives the process**. It must be
verified after the next reboot:
- If the firmware persists it, the battery will still use 95/100 and the
  driver cache will read 0/0 at boot (the cache is not a firmware read).
- If it does not persist, the firmware returns to its power-on default.

Either outcome is benign (charge to full either way), but the state is not
what it was before the probe. Do not assume `0/0` is recoverable — there is
no API for it.
