# Surface TODO

原生触屏的日常输入和 Latte / Mocha 自动切换（#3）已由机主验收；#1 仅重开下面的长休眠问题。

## TODO-#1：合盖长休眠提前唤醒、醒后触摸失效

- [ ] **提前唤醒。** 12 月 6 日又复现一次，此前已连续五晚复现；前四晚首次返回在 03:37–04:43，拔掉外屏也曾复现。12 月 5 日 Gen 15 实睡 15,351.646 秒（4 小时 15 分 52 秒），03:18:17 记录成功返回时仍插电、合盖、DP-2 已连接。08:10:20 才开盖。无 `wake_irq` 探针事件；`syscore_resume` 结束 112 µs 后收到 `NOTIF_BAT_INFO`（`0x81`），再过 27 µs 首次记录到电池 wakeup source。它证明恢复时收到了什么，不证明是谁让平台醒来。
- [x] **触摸候选已构建。** Gen 11 长睡返回后，触控复位，三次 A1 应答均超时。`surface.nix` `dd678af` / `flakes` `b6083eb` 保留原有重试次数，内屏关闭时将剩余尝试留到 OLED 启用后。Surface 原生构建和状态机检查已通过；见[候选方案与构建记录](docs/denali-oled-resume-candidate.md)。
- [x] **已部署并重启。** `flakes` `a1b7a0c` 切换成功，Gen 15 UKI 已验证，保留 Gen 14 回退代。确认从 Gen 15 启动，加载 `14CC1D320746866E0B22AEC`，冷启动已有有效触摸输入，`deep` 未变。
- [x] **本次过夜回到桌面后的手指触摸正常。** 12 月 5 日首次 A1 在合盖时超时后确实等待 OLED；08:10 开盖点亮，原预算内第 2/3 次重试初始化成功，出现新有效 HEAT 帧，机主确认手指可用。不需要第 4 次重试；不是连续睡足约 18 小时的验收。
- [ ] **提前醒优先。** [下一层路径与上游筛查](docs/denali-early-wake-route.md)：Gen 22 实睡返回的两份记录无丢失：Linux 最早可见的是 IRQ 13 → 清除前 IPCC `3:0` → `glink-smem` → 电池信息 `0x81`，均早于第二个 CPU 启动；这不是固件唤醒原因。已实现[上游订阅请求 A/B](docs/denali-early-wake-route.md#intervention-b-do-not-request-the-battmgr-push-subscription)：实验启动才跳过高通电池驱动的 `0x04` 请求，保留主动读数和 SAM。Gen 23 已启动且跳过订阅，机主拔插电源实测 SAM 和高通均正确切换在线状态、电池读数仍更新。下一步只在机主睡前通知后，以同样 AC/扩展坞条件比较实验版能否一直睡到主动唤醒。单独记录低频开机复位，不为其额外重启，也不再重测未改动的提前醒基线。rc5/Next 未找到能解释本机故障的修复，不因版本号换内核；不重复短测，不在无人值守时远程挂起。
- [x] **12 月 6 日 Gen 22 睡前通知后的被动记录。** 核验新内核探针后，仅为机主这次正常睡眠布防。当天 07:31:56 用户时间线记录唯一一次 `deep` 返回，仍合盖、接外电、DP-2 已连接；实际睡了 18,301.728 秒（5 小时 5 分 2 秒），成功/失败 `0/0 → 1/0`。这又是一次提前醒，不是新的睡眠失败，也不是修复验收。12:51:14 才开盖。[双记录已读回](docs/denali-early-wake-route.md#december-6-overnight-result-first-delivered-irq-not-a-firmware-cause)，本轮监控已停止。
- [ ] **红闪单独跟踪。** 同一次机主看到红闪，与提前醒是否同一原因未证实；不与唤醒修复一起改。

## TODO-#2：Surface 上的原生 ARM64 Steam 与 FEX

- [x] [调研记录与 NixOS 接入方案](docs/denali-steam-arm64.md)：已从 Valve CDN 核对 AArch64 ELF；原生 FHS 启动器已构建并部署到 Surface Gen 21。
- [x] **原生客户端进入登录画面。** Gen 22 启用 System V IPC 后，`semget()` 实测通过；Niri 已显示并聚焦 `Sign in to Steam`。未引入 x86 客户端、Box 或微型虚拟机。
- [ ] **登录后验收。** Steam 已能从账号库安装《泰拉瑞亚》；商店和退出重开仍单独验收。
- [ ] **《泰拉瑞亚》完整验收：库内可重复启动且有声。** 手工 FEX 2612 已进世界、机主确认流畅，但没有声音；第二次从 Steam 点启动失败。已定位库内失败的 rootfs 路径，并用游戏自带 SDL3 复现 PipeWire 后端开流失败、确认 PulseAudio 后端经 `pipewire-pulse` 链到 FullIO 扬声器。参见[持久化及验收方案](docs/denali-steam-arm64.md#12-月-6-日复查声音与再次启动)；两项均待游戏实测，不把零音量探针视为听到声音。
- [ ] **Windows 样本：《辐射：新维加斯》**（Steam `22380`，Win32 / D3D9）。用原版验证 ARM64 Proton 的 32 位路径、Adreno 硬件 3D、声音和库内重启；只作验收，不进入 Nix 配置。
- [ ] **复现环境，不打包游戏。** `flakes` 候选已原生构建固定的 FEX 2612、Arch rootfs 和 Steam 启动器，独立 FEX 及 Steam Soldier 容器均枚举到 Adreno/Turnip。Valve Experimental `9b2d233` 的 ARM64 构建入口和 SteamRT4 SDK digest 已固定；干净重建已产出校验通过的 redist；机主确认构建时 Chrome 听感、温度均正常。`flakes` `d7d05be` 已构建独立工具集成，不替换 Valve 工具；待安装并验收工具可见、库内直接启动、实际声音与重启持久性。
- [ ] 用 `compatibilitytools.d` 并存一个独立 ARM64 测试版本，验证逐游戏切换与退回，不覆盖 Steam 管理的官方工具。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## 历史记录：Denali 电池与挂起（日用可用，非待办）

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏。Surface 已完成正式部署；仓库没有记录新策略下两个实体入口的逐项实测，Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下是观察记录，不是当前待办或发布门槛：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 85°C 被动温控已验证配置和绑定，尚未实测受控升温下的触发和解除。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。
