# Denali：原生 ARM64 Steam → Steam 管理的 FEX / Proton

调研日期：2026-12-05。目标是非 5G OLED Surface Pro 11 的 NixOS / Niri 本地游戏，不是串流。**先跑 Valve 的 AArch64 客户端；不装 x86 客户端，不做 Box 路线。** Nix 固定的是可重建的初装包、启动器与宿主环境，不锁死玩家在 Steam 里选择的游戏兼容工具。以下是调查和待测方案，不是 Denali 游戏验收报告。

## 为什么选这条路

- [Valve Steamworks](https://partner.steamgames.com/doc/steamhardware/steamframe/compatibility)：Steam Frame 已用 FEX + Proton 本地运行 x86 Windows 游戏；并不意味着 Valve 正式支持所有 ARM 桌面。Linux x86 ELF 不需要 Wine；Windows PE 才走 Proton（ARM64/ARM64EC Wine + FEX，D3D 通常再走 DXVK 或 vkd3d-proton）。两条路径中的 FEX **不一定是同一版本**。例如 [Proton 11.0-3](https://github.com/ValveSoftware/Proton/releases/tag/proton-11.0-3) 自带 2610，而 [FEX 上游](https://fex-emu.com/FEX-2612/) 已到 2612。
- [Canonical ARM64 Steam Snap](https://discourse.ubuntu.com/t/canonical-s-steam-snap-is-now-stable-on-arm64/83664) 证明同代骁龙笔记本可以玩，不是本项目的安装方案。[T14s 实测](https://discourse.ubuntu.com/t/call-for-testing-steam-snap-for-arm64/74719/61)里 Doom 2016 中画质约 40 FPS，CS2 有黑块；没给分辨率，不能当 Surface 基准。[同代 ASUS 移植](https://github.com/permissionBRICK/snaptop-linux/blob/main/docs/status.md)的 No Man's Sky 能进入却随后 GPU fault：登录、能出画面、持续可玩要分开验收。
- [Fedora Asahi](https://docs.fedoraproject.org/en-US/fedora-asahi-remix/x86-support/) 的 `muvm` 解决 Apple 16 KiB 宿主页与 x86 软件 4 KiB 假设的冲突；[免 VM 的新结果](https://asahilinux.org/2026/11/progress-report-7-3/)是实验。Denali 的 `pkgs/config-denali-mainline.aarch64` 已设 `CONFIG_ARM64_4K_PAGES=y`，不因 Steam 引入 VM 或换内核。已有原生 Turnip 渲染记录，但不是 FEX 的 GPU 证据。

## 在 NixOS 怎么装：优先复用现有的 4K host 启动器

找到了现成的 [steam-arm64-nix（审阅版本 `919d4c9`）](https://github.com/Daaboulex/steam-arm64-nix/tree/919d4c9170f9211793fa05854aedf8ffbd233c6f)。它固定 Valve 分包的 URL 和 SHA-256，组装客户端；用 AArch64 FHS 环境提供 `/lib/ld-linux-aarch64.so.1`、客户端依赖的 SONAME 和 runtime 工具。第一次启动把只读种子复制到可写的 Steam root，此后客户端自己更新。**默认 flake package 是解包目录，不是可直接运行的 NixOS 启动器。** 作者在 M1 上使用，设备表把 Snapdragon 4K host 标为未实测。

独立核对，不只引用 README：

| 2026-12-05 Valve CDN | 观测值 |
|---|---|
| [stable manifest](https://client-update.fastly.steamstatic.com/steam_client_linuxarm64) | build `1794536281`，manifest SHA-256 `75e072b9269922cedc2e2936cef37624c61e5954c9965161c1d675294b00a64e` |
| [publicbeta manifest](https://client-update.fastly.steamstatic.com/steam_client_publicbeta_linuxarm64) | build `1796257707`，manifest SHA-256 `4724efa3087ce88caf35da8dd22ba593d31763a92b19660911a999b4da134576` |
| publicbeta `bins_linuxarm64_linuxarm64` | 实际下载 ZIP，SHA-256 `3facfd9bd9f046bdeb3e0765e031df4cc7d2b1237dba9d807e443cdb1bde6634` 与清单一致。`steamrtarm64/steam` 为 10,222,920 字节，ELF `e_machine=183`（AArch64），程序头 `PT_INTERP` 就是上述 loader 路径。别误拿只有 shell 和协议文本的 `steam_linuxarm64` ZIP。 |

实际接法在 `flakes` `34a5165`：上面提交作为 `steam-arm64-src`，设置 `flake = false`。`hosts/surface/steam-arm64.nix` 只用 `callPackage` 组装原生 beta 客户端、Valve Runtime/FHS 和 `guest = false` 的启动器。未导入上游 overlay/module 或启用全局 binfmt、挂载、微型虚拟机或防火墙规则。不使用原本只在 x86-64 开启的 `programs.steam.enable`。稳定/公测是客户端频道，和逐游戏的 Proton 选择无关。

在 Surface 上原生构建并按普通 `nixos-rebuild switch --flake .#surface --max-jobs 1 --cores 4` 部署到 Gen 21，未重启。客户端在 Niri 会话走 4 KiB host 启动；**没到登录页**。

### 12 月 6 日：已定位登录前卡住的原因

原生客户端尚未起 webhelper 就报 semaphore creation failed。只追踪 IPC 系统调用，捕捉到两次 `semget(..., IPC_CREAT|IPC_EXCL, ...) = -1 ENOSYS`；运行中的 `/proc/config.gz` 有 `# CONFIG_SYSVIPC is not set`。这不是 POSIX mqueue、图形、账号或 FEX 故障。`surface.nix` `6b8e6c1` 补 `CONFIG_SYSVIPC=y` 与 `SYSVIPC_SYSCTL`，不启用 AArch32 compat，不模拟信号量；`flakes` `62ad71e` 固定硬件输入，Surface 原生构建后正常部署为 Gen 22，保留 Gen 19，机主随后重启。实机确认 `/proc/config.gz` 启用 SYSVIPC，`semget(IPC_PRIVATE)` 与 `IPC_RMID` 实测成功。首次 updater 约 335 MB；缓存仅补齐 Valve 同一清单核对过 SHA-256 的资源，没有伪造 installed manifest。Steam 自行完成更新到公测 `1796257707`。12 月 6 日 00:43，Niri 实际枚举出聚焦的 `app_id=steam`、标题 `Sign in to Steam`，webhelper 运行，客户端 GPU 查询的默认设备为 Adreno X1-85 / Mesa Turnip 26.3.1。已验收到可见登录画面；未代填凭据或验证登录后游戏库，账号登录由机主在本地完成。旧 `deep` 追踪绑定精确内核/模块 ELF，新内核不能直接使用旧指令偏移。原始诊断保留在目标机 `~/.local/state/denali-steam/host-launch.QVRS638i/`，不入 Git。

构建前查 kernel.org 两条树：mainline `v7.4-rc5`（`fe6ff8d5…`），`next-20261204`（`29beb21c…`）。部分文件重查 HTTP 429，不当作无更新。结合 12 月 5 日已记录的唤醒路径筛查，本次因现有内核早已实现 SysV IPC、仅因关闭配置导致失败，保留 `v7.4-rc4`，不混入内核版本升级。

### 直接取上游的 FEX 和 Proton

- [FEX 2612](https://github.com/FEX-Emu/FEX/releases/tag/FEX-2612) 源码 `76adaa0f…`；GitHub tag 只有源码，但项目的 [Launchpad PPA](https://launchpad.net/~fex-emu/+archive/ubuntu/fex) 提供 `fex-emu-armv8.2_2612-1~n_arm64.deb`。在 Surface 验证 PPA `InRelease` 签名（键 `EDB98BFE8A2310DC9C4A376E76DBFEBEA206F5AC`）、索引与包 SHA-256 `97c0e90981172502073cc2c5050bc0d22d80f9f6a6e1f9ea29cc480a92aa22fa`。只在私有测试目录解包，以 `patchelf` 给 `FEX`/`FEXServer` 的临时副本设置宿主 AArch64 glibc loader 与 `libstdc++` 路径。显式调用 `./FEX <guest-ELF>`，静态 x86-64 测试输出 `DENALI_FEX_2612_X86_64_OK`、退出码 42。可用 `python3 tests/denali-fex-x86-probe.py <guest-ELF>` 生成同一测试文件。只验证 CPU 转译；不证明 rootfs、GPU 或实际游戏通过。这个 Linux FEX 不是 Proton 的 Windows DLL/UnixLib，不能拿来替换它。
- [Valve Proton 11.0-3](https://github.com/ValveSoftware/Proton/releases/tag/proton-11.0-3) 是当时最新编号版，GitHub 没有可直接安装的 ARM64 redist。[Experimental 11 源码](https://github.com/ValveSoftware/Proton/tree/9b2d233cff80aa4070bcd0b75eb784bee7d691e4) 的 FEX gitlink `efe2bb7c…`、Wine `9e1b158b…`。官方路线是原生 ARM64 用它指定的 SteamRT4 SDK 容器，`configure.sh --target-arch=arm64` 后 `make redist`，完整工具再放进 `compatibilitytools.d`。先建立无改动的 Experimental 基线，再另做 2612 子模块组合验证，不能把它称作 Valve 官方二进制。Surface 有 rootless UID/GID 映射，但还没有 Podman/Docker 命令，尚未开始 Proton 构建。

## 12 月 6 日实机：Terraria 1.4.6.2

Steam 从已登录的库安装 AppID `105600`、Linux x86-64 depot `105602`，build `27049944`。默认库内启动下载了 FEX 工具和 soldier，但本轮正常启动只创建短暂跟踪进程后退出，未验收到菜单。改用上游签名包中的 FEX 2612 显式运行原始 `Terraria.bin.x86_64`，不改游戏文件、不绕过账号、不注册全局 binfmt；保留 Steam 客户端运行。会话中设置 `MONO_IOMAP=all`（发行版原启动脚本所用）、`FNA3D_FORCE_DRIVER=OpenGL`、`SteamAppId=105600` / `SteamGameId=105600`，并为缺失的 `~/.steam/sdk64` 建到 Valve 客户端 `linux64` 的链接（实际载入的 `steamclient.so` 是 Valve 提供的 x86-64 ELF）。没有覆盖现有链接。

FEX 使用官方 `ArchLinux/2026-08-11/ArchLinux.sqsh`，验证 XXH3 `23350f949fc1413d`，实测 SHA-256 `5d0c1a38590c68e5c2597c2c8a26d2f80170b1b738c857d63e1cdadada5f5f2a`。用 `unsquashfs` 解到用户私有目录，`FEX_ROOTFS` 指向该树；独立运行其中的 `vulkaninfo` / `glxinfo` 已分别测到 Turnip 和 Adreno 硬件 OpenGL。游戏本身日志明确记录 `FNA3D Driver: OpenGL`、`OpenGL Renderer: Adreno X1-85`、`SDL Audio Driver: pipewire`。初始黑帧之后，实际画面已经过主菜单、进入 `Select World`，随后用户开始生成世界。证据在 Surface 的 `~/.local/state/denali-steam/terraria.QzdHei0O/`；不提交截图和含账号标识的日志。只验收启动和可见界面，不将此结果当作帧率、长期稳定性、音频质量或 Proton 验收。

## 怎么验收（不要把系统 FEX 当成 Steam FEX）

1. **只验客户端。** 实机先核对 `getconf PAGESIZE` 为 `4096`，在本地 Niri 会话以普通用户运行 `steam-arm64`，不加禁用沙箱参数。核对日志选择 host，以及 `readelf -h ~/.local/share/Steam/steamrtarm64/steam` 的 `Machine: AArch64`；还要看运行中的进程、商店/库页面能渲染、退出后能再开。上游启动器会维护 `~/.steam/{root,steam,bin64,sdkarm64}`；已有安装先核对目标，不覆盖现有库或链接。账号认证只由机主在客户端完成。
2. **先验 Windows 游戏内的 FEX。** 在 Steam 工具/游戏兼容性里选 **Proton (ARM64)**，让 Steam 安装匹配运行时（Steam Linux Runtime 4.0 arm64，AppID `4185400`）。挑一个已有且无额外启动器/反作弊的轻量 Windows x64 D3D11 游戏；核对实际运行的是 Windows depot，不是同名 Linux 移植。用该游戏单次 `PROTON_LOG=1 %command%`、工具路径/build 和 DXVK 设备信息，确认 ARM64 Proton 启动 x64 游戏且使用 Adreno/Turnip，不是 llvmpipe/lavapipe。这条先走，不要求为了测 Proton 在宿主安装 FEX。
3. **单独验 Linux x86 FEX。** Steam 库显示“工具”，确认 `FEX-Emu`（AppID `3127680`）已下载，定位 `steamapps/common/FEX-Emu/fex-compat-tool`（自定义库位置以实际为准）。它不是一个随便放进 `PATH` 就能替代的系统 `FEX`。还需 x86 客体根文件系统及其 `graphics_provider.json` 在游戏容器内可见。[Armbian 安装源码](https://github.com/armbian/configng/blob/4bc97a91e209983a9af241f4076b678d66814e00/tools/modules/software/module_steam.sh) 用 FEX 的 Arch rootfs、`/usr/share/guestos/fex-mesa` 和 `STEAM_COMPAT_GRAPHICS_PROVIDER`；Nix 启动器却直接导出 `/run/fex-emu/rootfs/graphics_provider.json`。两者**不能照抄拼起来**。优先固定 rootfs 版本和校验值，把解开的树只读映射进 Steam FHS 所需位置，并验证 pressure-vessel 内可见。不要移植 Armbian 临时开关宿主 binfmt 的脚本。

   在 Steam 提供的环境内，先走该工具的 `waitforexitandrun --` 运行一个已用 `readelf` 确认架构的 Linux x86-64 小程序，校验固定输出与退出码；再跑 x86-64 Vulkan 枚举和一个实际 Linux x86 游戏，核对硬件渲染。若遇 `ENOEXEC`，区分是客体缺 loader、根文件系统/容器不可见，还是子进程确实需要 binfmt。该社区模块的 `hostBinfmt = true` **会注册 `${pkgs.fex}/bin/FEX` 为全机解释器**；这不是 Steam 管理的版本，不作为隐式补救。`steam-arm64 --doctor` 也会测这些全局项，不能把单一总退出码当作客户端或 Proton 成败。
4. **激进版本并存，不覆盖官方目录。** 官方已有 ARM64 版本优先由 Steam 安装、逐游戏选。社区或自建的完整 ARM64 Proton 发行包放 `~/.steam/root/compatibilitytools.d/<独立版本名>/`，确认 `compatibilitytool.vdf`、`toolmanifest.vdf` 和实际入口在工具目录的正确层级，完全退出并重开 Steam 后逐游戏选择（[Valve 的目录示例](https://github.com/ValveSoftware/Proton/blob/proton-11.0-3/README.md#install-proton-locally)）。单独的上游 FEX 源码/二进制不是可选的 Steam 工具。记录来源、版本、SHA-256、运行时和配套 FEX；不替换 `steamapps/common/Proton*` 内部文件，实验 prefix/存档先隔离或备份，失败切回上一工具。

结论按 **客户端 / Linux x86 / Windows x64** 分别记录。游戏项记录 depot/build、实际工具 build、GPU/驱动、分辨率、持续运行时间与异常退出/GPU fault；不开全局凭据日志。宿主配置可回滚不等于 Steam 用户目录也回滚。首次范围不含 D3D12、联网反作弊或游戏库兼容率，不动已验收的触摸、FullIO 和休眠基线。
