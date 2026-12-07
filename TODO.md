# Surface TODO

原生触屏日常输入和 Latte / Mocha 自动切换（#3）已由机主验收。Surface 仍是测试机。

## TODO-#1：长期修复 `deep` 提前醒与高耗电

**未完成。合盖 `deep` 只能因有意唤醒而恢复；断电、插拔和来电本身都不应唤醒。** 这是平台唤醒策略问题，不以换电源、保持插头不动或醒后再睡作为修复。稳定长睡是功耗优化的前置条件。 在 W 通过前，暂停 S2/S3/L-P，不用电池耗电实验替代唤醒调查。 [实验手册：外部实现、分流条件、测量口径和每轮回执](docs/denali-long-sleep-plan.md)。包括几分钟的短测也等机主**晚上有空并确认**，一次做一项；不提前布防、不远程挂起。此处指 suspend-to-RAM，不启用磁盘休眠。

**已经知道什么**
- 原装 Surface Connect 外电七次提前返回（实睡约 4 h 16 min～5 h 27 min）。Gen 22 的 LPASS → 电池 `0x81` 是 Linux 首先看见的投递，不是固件唤醒原因。12 月 7 日取消订阅后仍在 **03:42** 合盖醒，**08:07** 才开盖；该实验不再重复。[AC 夜时间线与否定结果](docs/denali-early-wake-route.md)。
- 11 月 30 日纯电池 `deep` **6 h 45 min、47.520 → 30.990 Wh、约 2.448 W**，直到电源键唤醒：没有早醒也能很耗电。另一配置的 36 min / ~0.38 W 不能替代同栈长测。[两组功耗记录](docs/denali-power-touch-no-reboot.md#overnight-battery-deep-on-mainline-and-zfs-2026-11-30)。
- 已保留 [OLED 点亮后再用剩余 A1 重试的触控恢复](docs/denali-oled-resume-candidate.md)，有过机主手指实测。内屏在开盖亮起瞬间闪红单列；DP-2 是 Sunshine 无头输出，无外屏视觉对照。仅内屏的两次断电仍提前醒，但开盖均未红闪。双输出时另报跨屏移动鼠标可见非红闪烁；优先定位双输出显示路径，不改唤醒策略来掩盖。偶发开机复位单列。

**按条件逐项执行（不是今晚全做）**
- [x] **S0 回退与预检。** 12 月 7 日实机启动 Gen 30，绑定 stock `qcom_battmgr`；`deep` / `pm_test=[none]`。保留温控、Steam、受保护 FullIO 和 Gen 29 回退 UKI。[实机回执](docs/denali-long-sleep-plan.md#s0s1-进度2026-12-07)。
- [x] **S1 磁吸边沿：断开阳性。** 12 月 7 日内核 `19:57:03.482 deep entry → 19:57:42.571 exit`；机主 `19:57:40` 拔下，实睡 36.471 s，返回时仍合盖且已离线，早于约 19:58:10 接回与 19:58:42.838 开盖。这证明拔下可复现提前恢复，不证明此前夜间曾断电，也未单独检验接回边沿。今晚不重复。
- [ ] **S2 电池计量与驻留配对（10–15 min）。** 中段电量下取得当前栈同一周期的 BAT1 首尾 Wh、实睡时长和 APSS/DDR/CXSD/AOSD；不以短测瓦数作结论，有同条件有效记录则跳过。
- [ ] **S3 定向单变量 A/B（每次 5–15 min，有线索才做）。** DDR 驻留但 CXSD/AOSD 不进 → 查仍持有的 vote；SoC 驻留已高而整机仍耗电 → 查独立外设供电。只隔离一个已定位的消费者或一份可回退补丁；无预期指标变化则停，不照搬别机的关电源/GPIO 策略。
- [ ] **W1 定位并修正电源边沿的唤醒路径。** 已抓到断开后的 LPASS/GLINK `0x80` 交付，但未定位固件唤醒选择。DP-2 断开仍两次复现，不再重复。后续另约独立验证接入边沿（先在纯电池下进入 `deep`，再接原装磁吸）。保留有意唤醒；只在有证据时修改可分离的 wake route。候选用同条件的拔电短测判定：确认已进 `deep`，拔下后保持睡眠，随后由机主主动唤醒并核对充电状态；不以过夜或接回结果卡住断开修复。接入和自然早醒若需验证另列，不要求先证明某夜断过电。
- [ ] **L-W 外电长测（搁置，不是拔电修复门槛）。** 有新证据或候选才排一个 ≥8 h 自然夜；原装磁吸、合盖、保留 DP-2，直到机主主动唤醒。提前返回即失败；候选通过再另夜确认，不做第八个无变化基线。
- [ ] **L-P 电池长测（等 W 通过）。** 原装供电组合稳定长睡并复验后，才排计量和电池功耗对照。先做 **2–3 h** 匹配能量 A/B；耗电与余量允许才排 **6–8 h / 完整一夜**。暂定第一档 **8 h ≤2.4 Wh（≤0.30 W）**，争取 **≤1.6 Wh（≤0.20 W）**；分别报告实睡和采样区间。提前醒后空转的耗电不算进 `deep`。
- [ ] **日用验收。** 同一配置分别通过 W 和 P；醒后内屏、手指/键盘、NVMe、网络、扬声器和独立麦克风可用。记录红闪、未测项和残余风险，不用单次正常唤醒代替结项。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## 历史记录：Denali 电池与挂起的已部署策略（不代表日用验收）

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏。Surface 已完成正式部署；仓库没有记录新策略下两个实体入口的逐项实测，Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下保留早期摸底结果；长睡可靠性与电池功耗以 #1 的实测门槛为准：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 早期基线曾验证 85°C 被动温控配置；此后安装的分级温控和实测见[温控记录](docs/denali-power-touch-no-reboot.md)。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。
