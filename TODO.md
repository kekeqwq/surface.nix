# Surface TODO

原生触屏的日常输入和 Latte / Mocha 自动切换（#3）已由机主验收；#1 仅重开下面的长休眠问题。

## TODO-#1：合盖长休眠提前唤醒、醒后触摸失效

- [ ] **提前唤醒。** 连续五晚复现；前四晚首次返回在 03:37–04:43，拔掉外屏也曾复现。12 月 5 日 Gen 15 实睡 15,351.646 秒（4 小时 15 分 52 秒），03:18:17 记录成功返回时仍插电、合盖、DP-2 已连接。08:10:20 才开盖。无 `wake_irq` 探针事件；`syscore_resume` 结束 112 µs 后收到 `NOTIF_BAT_INFO`（`0x81`），再过 27 µs 首次记录到电池 wakeup source。它证明恢复时收到了什么，不证明是谁让平台醒来。
- [x] **触摸候选已构建。** Gen 11 长睡返回后，触控复位，三次 A1 应答均超时。`surface.nix` `dd678af` / `flakes` `b6083eb` 保留原有重试次数，内屏关闭时将剩余尝试留到 OLED 启用后。Surface 原生构建和状态机检查已通过；见[候选方案与构建记录](docs/denali-oled-resume-candidate.md)。
- [x] **已部署并重启。** `flakes` `a1b7a0c` 切换成功，Gen 15 UKI 已验证，保留 Gen 14 回退代。确认从 Gen 15 启动，加载 `14CC1D320746866E0B22AEC`，冷启动已有有效触摸输入，`deep` 未变。
- [x] **本次过夜回到桌面后的手指触摸正常。** 12 月 5 日首次 A1 在合盖时超时后确实等待 OLED；08:10 开盖点亮，原预算内第 2/3 次重试初始化成功，出现新有效 HEAT 帧，机主确认手指可用。不需要第 4 次重试；不是连续睡足约 18 小时的验收。
- [ ] **提前醒优先。** [下一层路径与上游筛查](docs/denali-early-wake-route.md)：醒态已验证清除前的 IPCC `3:0` 到电池回复链，下一次正常 `deep` 用单次被动追踪取 Linux 最早可见的 IRQ；醒态结果不是平台唤醒归因。rc5/Next 未找到能解释本机故障的修复，不因版本号换内核；不重复短测，不在无人值守时远程挂起。
- [ ] **睡前等机主通知（12 月 5 日约定）。** 机主说「准备睡了」再为那一次正常睡眠准备被动记录；不提前启动、定时唤醒或远程挂起。上次的临时记录器已随重启停止，旧日志保留。收到通知后核对当前启动和 `deep`，确认 IRQ 追踪与合盖时间线都已就绪，再告诉机主可以照常睡。不把开机键盘验收混入这次休眠。
- [ ] **红闪单独跟踪。** 同一次机主看到红闪，与提前醒是否同一原因未证实；不与唤醒修复一起改。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## TODO-#5：私有 Live CD、通用安装入口与 ZFS 验证

- [ ] **私有介质更新。** 以实施时 `flakes/master` 和对应 `surface.nix/main` 的明确提交及锁文件为准，继承现有改进与官方 MSI 离线固件流程。Live 与目标系统分别固定输入；不覆盖已验收的恢复介质，不发布私有 ISO/UKI。Live TTY 优先走内屏驱动最大亮度；现有 Terminus 32 像素字体已较大，实测更大的可读方案，分别检查早期控制台和正式 TTY，不改日用字体。
- [ ] **方案 1 保留已稳定的 LUKS；安装与分盘暂不做。** 新 Live 只增加 LVM 工具，不自动激活 LVM，不要求为未知大小的私密区预留固定空间。先比较 ZFS 同池共享空间的可行性，不更改现有 Surface 或 Deck 存储。
- [ ] **通用 LUKS2 FIDO 登记。** 在 Live `bin` 提供 `kekedepoly --method luks --regkeys /dev/nvme0n1`。允许指定现有 LUKS2 分区，或仅有一个现成 LUKS 候选的整盘；拒绝歧义与 Live 启动盘，不分区、不格式化、不挂载或安装。提示只插一把 USB FIDO2 Key，零把或多把均停止；使用既有恢复密码授权，再触摸任意适用的 Key，不写死身份、不删现有槽。实机登记只对另一块测试介质。构建默认 `--max-jobs 1 --cores 4`，不跑满核。
- [ ] **Live 的 LVM 与 ZFS 分开验收。** 加入并实测 LVM；方法 1 首启要证实 `LUKS → LVM → Btrfs` 及 FIDO/备用密码分流。ZFS 工具和**精确匹配 Live 内核的模块**都就绪才算可测；OpenZFS 2.4.4 仍只正式支持到 Linux 7.2，7.4 兼容 [PR #19507](https://github.com/openzfs/zfs/pull/19507) 尚未合并，不把有工具或一次成功编译当作支持。先检查上游与实际 Live ABI，不因此更换正常内核；现先锁定 PR 的已知提交，原样尝试现有独立 Live 内核，在单独的私有实验输出验证，不降级内核。在明确的空白测试介质验证模块加载、建池/导出/导入、明文 dataset 自动挂载及加密 dataset 在启动/导入后保持锁定、独立口令加载与重新卸载密钥；不导入或更改 Deck/Surface 的既有盘。镜像结构、实机 Live 测试和空白盘首启分开记，不重装当前 Surface 来做试验。

## Denali 电池与挂起（#2）：日用可用，疑点留档

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏。Surface 已完成正式部署；仓库没有记录新策略下两个实体入口的逐项实测，Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下是观察记录，不是当前待办或发布门槛：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 85°C 被动温控已验证配置和绑定，尚未实测受控升温下的触发和解除。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。
