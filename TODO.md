# Surface TODO

原生触屏（#1）和 Latte / Mocha 自动切换（#3）经机主确认通过，已从待办清单移除。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## Denali 电池与挂起（#2）：日用可用，疑点留档

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏。Surface 已完成正式部署；仓库没有记录新策略下两个实体入口的逐项实测，Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下是观察记录，不是当前待办或发布门槛：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 85°C 被动温控已验证配置和绑定，尚未实测受控升温下的触发和解除。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。
