# Surface TODO

原生触屏（#1）和 Latte / Mocha 自动切换（#3）经机主确认通过，已从待办清单移除。

## #4：Minecraft 26.3 无法启动（已修复）

- [x] 定位首次崩溃：Prism Launcher 11.1.1、Java 25 与 LWJGL 3.4.3 使用原生 ARM64，但是 `NativeLibrariesBootstrap.loadFreeType()` 在图形初始化前找不到 `libfreetype.so`。Surface 本地崩溃报告 `crash-2026-11-29_00.53.00-client.txt`；不是已证实的 Adreno/Mesa 问题。
- [x] 在 `flakes` 的 Linux 桌面层补入 Prism 的 FreeType 运行库，不修改 Java、GPU 驱动或全局库路径。
- [x] Surface 原生 AArch64 构建和 FreeType 加载/初始化通过。用新 Prism 启动现有 26.3 实例成功：Minecraft 日志显示 Vulkan 使用 Mesa 26.3.1 Turnip，原版资源已开始加载，Niri 检测到 `Minecraft 26.3` 游戏窗口，无新增崩溃报告。
- [x] `flakes` `d96b738` 的正式 `nixos-rebuild switch --flake .#surface` 返回 0；系统入口指向实测的同一个 Prism 包。单人世界已启动集成服务器，玩家已加入；检查到实际内屏游戏画面（地形、冰面、HUD 和渲染调试信息），无新增崩溃报告。机主也确认实际游玩正常。Minecraft 的 RenderPearl OpenGL 后端仍报无法取得 OpenGL 函数，游戏自动切换到 Vulkan / Mesa Turnip；不将本项验收外推到 Minecraft 的 OpenGL 后端、着色器包或其他版本。
- [x] 独立 OpenGL 渲染验证：Surface 上 Wayland `glmark2` 以 1920×1080 跑完 `bump`、`shading`、`terrain`、`shadow` 各 20 秒（总计 81.2 秒，退出码 0，分数 5714）。Mesa 26.3.1 / Freedreno `Adreno X1-85` 硬件 OpenGL 4.6，CPU/GPU 温区最高 65.4°C，本轮内核日志未见 GPU fault/hang/reset。XWayland `glxinfo -B` 也报告直接硬件渲染和 OpenGL 4.6（仅检查上下文，不是压力跑分）。真机临时日志 `/tmp/denali-opengl-load.86KDgA/`。这排除了系统 OpenGL 全局不可用，但不解释 RenderPearl 的特定初始化失败。

## TODO-#5：私有 Live CD、通用安装入口与 ZFS 验证

- [ ] **私有介质更新。** 以实施时 `flakes/master` 和对应 `surface.nix/main` 的明确提交及锁文件为准，继承现有改进与官方 MSI 离线固件流程。Live 与目标系统分别固定输入；不覆盖已验收的恢复介质，不发布私有 ISO/UKI。Live TTY 优先走内屏驱动最大亮度；现有 Terminus 32 像素字体已较大，实测更大的可读方案，分别检查早期控制台和正式 TTY，不改日用字体。
- [ ] **方法 1：LUKS2 → LVM → Btrfs。** 计划把 `kekedepoly --method 1 --finaldepoly /dev/nvme0n1` 放到 Live `bin`，保留机主指定的命令拼写。固定项目仓库、安装 profile 和可复现锁；磁盘只取用户指定的整盘参数。目标为 ESP + 外层 LUKS2 + LVM 日用 Btrfs LV，保留明确的 VG 空闲空间给未来私密 LV。现在不创建私密文件系统或收集其密码；将来另建 LV，其上内层 LUKS2 只设独立口令，不登记 Key、不自动解锁/挂载。目标主机配置放 `flakes/hosts/surface/`，不把新磁盘布局覆盖到现有实例；安装前记录锁定 nixpkgs 提交与新实例 `stateVersion` 选择。
- [ ] **通用登记与破坏性操作门槛。** 使用 `systemd-cryptenroll --fido2-device=auto`，提示先只插一把支持 FIDO2 的 USB Key；零把、多把或 USB 身份无法唯一核实则停止，不使用旧脚本的设备型号、硬盘型号、容量或 Key 序列号假定。外层保留独立恢复口令，Key 采用触摸式登记。显示解析后的目标与擦除范围、拒绝 Live 本身和仍挂载或使用中的目标，实际擦盘前在本机 TTY 明确确认目标；不记录口令。默认原生 AArch64 `--max-jobs 1 --cores 4`（已验收安装配置），不跑满核。
- [ ] **Live 的 LVM 与 ZFS 分开验收。** 加入并实测 LVM；方法 1 首启要证实 `LUKS → LVM → Btrfs` 及 FIDO/备用密码分流。ZFS 工具和**精确匹配 Live 内核的模块**都就绪才算可测；OpenZFS 2.4.4 仍只正式支持到 Linux 7.2，7.4 兼容 [PR #19507](https://github.com/openzfs/zfs/pull/19507) 尚未合并，不把有工具或一次成功编译当作支持。先检查上游与实际 Live ABI，不因此更换正常内核；如需不同内核或兼容补丁，仅做单独的私有实验镜像。在明确的空白测试介质验证模块加载、建池/导出/导入、明文 dataset 自动挂载及加密 dataset 在启动/导入后保持锁定、独立口令加载与重新卸载密钥；不导入或更改 Deck/Surface 的既有盘。镜像结构、实机 Live 测试和空白盘首启分开记，不重装当前 Surface 来做试验。

## Denali 电池与挂起（#2）：日用可用，疑点留档

Surface 已正式使用 `deep`，不回退到 `s2idle`，不启用磁盘休眠。Linux 共享策略是短按电源键或合盖请求挂起，空闲只锁屏。Surface 已完成正式部署；仓库没有记录新策略下两个实体入口的逐项实测，Deck 仅完成求值。日用电量显示使用 `BAT1`，FullIO 保留 0 dB 和失效时保持静音的保护。

以下是观察记录，不是当前待办或发布门槛：

- `deep` 多次稳定睡醒，电池摸底约 36 分钟、区间平均约 0.38 W。APSS 和 DDR 有驻留记录，CXSD/AOSD 未增加；≥2 小时的匹配功耗测试未做。历史 `s2idle` 虽能睡醒，但未测得持续 DDR 驻留，不作为日用选项。
- `BAT1` 和 Qualcomm 电量百分比仍有差异；长期精度及充电上限未验证，未改充电策略。
- 85°C 被动温控已验证配置和绑定，尚未实测受控升温下的触发和解除。醒后短时 FullIO/MicArray 双工已实测；已配对蓝牙设备重连、HHKB 等完整外设矩阵未留齐证据。活动音频或无法关闭的播放 PCM 仍可使单次挂起被安全拒绝。

详细数据见 [电源与唤醒记录](docs/denali-power-touch-no-reboot.md)和 [固件诊断记录](docs/denali-standby-firmware-case.md)。
