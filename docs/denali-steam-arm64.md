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
- [Valve Proton 11.0-3](https://github.com/ValveSoftware/Proton/releases/tag/proton-11.0-3) 是当时最新编号版，GitHub 没有可直接安装的 ARM64 redist。[Experimental 11 源码](https://github.com/ValveSoftware/Proton/tree/9b2d233cff80aa4070bcd0b75eb784bee7d691e4) 的 FEX gitlink `efe2bb7c…`、Wine `9e1b158b…`。官方路线是原生 ARM64 用它指定的 SteamRT4 SDK 容器，`configure.sh --target-arch=arm64` 后 `make redist`，完整工具再放进 `compatibilitytools.d`。先建立无改动的 Experimental 基线，再另做 2612 子模块组合验证，不能把它称作 Valve 官方二进制。后续已用 Nix 提供隔离的 rootless Podman 并启动构建，见下文。

## 12 月 6 日实机：Terraria 1.4.6.2

Steam 从已登录的库安装 AppID `105600`、Linux x86-64 depot `105602`，build `27049944`。默认库内启动下载了 FEX 工具和 soldier，但本轮正常启动只创建短暂跟踪进程后退出，未验收到菜单。改用上游签名包中的 FEX 2612 显式运行原始 `Terraria.bin.x86_64`，不改游戏文件、不绕过账号、不注册全局 binfmt；保留 Steam 客户端运行。会话中设置 `MONO_IOMAP=all`（发行版原启动脚本所用）、`FNA3D_FORCE_DRIVER=OpenGL`、`SteamAppId=105600` / `SteamGameId=105600`，并为缺失的 `~/.steam/sdk64` 建到 Valve 客户端 `linux64` 的链接（实际载入的 `steamclient.so` 是 Valve 提供的 x86-64 ELF）。没有覆盖现有链接。

FEX 使用官方 `ArchLinux/2026-08-11/ArchLinux.sqsh`，验证 XXH3 `23350f949fc1413d`，实测 SHA-256 `5d0c1a38590c68e5c2597c2c8a26d2f80170b1b738c857d63e1cdadada5f5f2a`。用 `unsquashfs` 解到用户私有目录，`FEX_ROOTFS` 指向该树；独立运行其中的 `vulkaninfo` / `glxinfo` 已分别测到 Turnip 和 Adreno 硬件 OpenGL。游戏本身日志明确记录 `FNA3D Driver: OpenGL`、`OpenGL Renderer: Adreno X1-85`、`SDL Audio Driver: pipewire`。初始黑帧之后，实际画面已经过主菜单、进入 `Select World`，随后用户开始生成世界。证据在 Surface 的 `~/.local/state/denali-steam/terraria.QzdHei0O/`；不提交截图和含账号标识的日志。只验收启动和可见界面，不将此结果当作帧率、长期稳定性、音频质量或 Proton 验收。

## 12 月 6 日复查：声音与再次启动

机主确认实际游玩流畅，但无声；从库里再次启动也失败，**不算完整验收**。两条故障分开取证：

| 问题 | 实机证据 | 持久修复方向 |
| --- | --- | --- |
| Steam 库点「开始」后立即返回 | Steam 下载的 FEX-Emu AppID `3127680`、build `27157181` 自报 `FEX-2612` / `76adaa0f…`。五次 `fex-compat-tool` 日志均指明 `STEAM_COMPAT_GRAPHICS_PROVIDER=/run/fex-emu/rootfs/graphics_provider.json` 不存在；它生成的 `compatdata/105600/fex-emu/Config.json` 也确实写了这个空 rootfs。工具代码在解析游戏参数前就从环境读取 provider，再用其父目录重写 `RootFS`。这个失败不是 FEX 版本旧。 | **在 Steam 客户端启动时**把 provider 指到已固定并真实存在的 Arch rootfs，保证 pressure-vessel 也能读取 provider 和对应图形库。别把路径修在 Terraria 的游戏参数或手改正在使用的 `compatdata`，那里太晚或下次会被覆盖。 |
| 游戏能运行但无声 | 游戏三个音量为 `1.0`。取同一份 Terraria 的 x86-64 `libSDL3.so.0`（SHA-256 `c7c192a674ce1baf39283614b62a1c414100f6c0ae4a9760c520ac88a630f4da`），同一个 FEX 2612 + Arch rootfs，选择 SDL 后端 A/B。`pipewire` 能枚举扬声器，但 `SDL_OpenAudioDeviceStream` 报 `Pipewire: Failed to connect stream`；`pulseaudio` 成功打开，PipeWire 图中出现 `running` 播放节点和至 `alsa_output.platform-sound.HiFi__Speaker__sink` 的两条 `active` 链接。零样本探针没证明可听声音，也没有定位 PipeWire 连接失败的底层原因。 | 先让 Terraria 单独使用 `SDL_AUDIO_DRIVER=pulseaudio`，通过本机现有的 **pipewire-pulse** 到保护扬声器。不换全局音频服务，不走直出 ALSA，不改默认输出、0 dB、GainStep 30、MicArray 或 FullIO 保护。 |

### 候选：Nix 只固定环境，游戏由 Steam 安装

`flakes` 的 `experiment/denali-steam-fex` 分支在 Surface 原生构建了启动器、官方 Arch rootfs 和 `steam-fex-upstream`。rootfs 从已记录 SHA-256 的 `.sqsh` 解到只读 Nix store；同时检查 XXH3、x86-64 loader、Mesa 与 Vulkan ICD。旧测试目录不是运行时依赖；用本机内容预填的下载对象与公开 URL 的 `fetchurl` 共用同一哈希。`sdk64` helper 实测了首次更新前缺文件、补有效 x86-64 目标、保留原有效和冲突链接；不替换 `sdkarm64`。Surface 已构建完整候选系统闭包，和 Gen 23 的 `kernel`、`initrd`、`kernel-modules` 链接一致；未激活或切系统代。

- `steam-fex-upstream` 来自上游 PPA 的 FEX 2612，宿主 loader 和 `libstdc++` 由 Nix 提供，默认 guest rootfs 与 Steam 相同。实机静态 x86-64 探针返回 42；独立 Vulkan 探针显式选 guest `freedreno_icd.x86_64.json`，枚举到 Adreno X1-85 / Turnip Mesa 26.2.0。该命令与 Steam 一起安装，但**不替代 Steam 的 emulator depot**，也不注册 binfmt。
- 不启动客户端、不读账号的 Soldier 探针：用候选 Steam FHS 与未改动的 Valve FEX depot，在独立 compatdata 下确认容器可读 store 内的 provider，运行 x86-64 探针输出 `DENALI_FEX_2612_X86_64_OK`；分别调用 `x86_64-linux-gnu-vulkaninfo --summary`，枚举到 Adreno/Turnip（另列出 llvmpipe 和不适用于 x86 的宿主 ICD 警告）。试验故意跳过 locale 生成，避免诊断超时；不把这个开关写进正式配置。路径过长会触发 FEXServer 的 Unix socket 限制，应使用短 compatdata 路径。仅验证容器/枚举，不等于库内游戏启动、实际硬件渲染或音频。无需新增 `/nix/store` 导出。
- **Valve Proton 构建：** 在原生 AArch64 的 `~/Repos/flakes` 运行 `nix run .#steam-proton-arm64-build -- build "$HOME/.local/state/denali-steam/proton-9b2d233"`。私有工作目录须为 `0700`。构建入口固定完整 Git 提交 `9b2d233cff80aa4070bcd0b75eb784bee7d691e4`（`experimental-11.0-20261203b`）与 63 个递归 gitlink，SDK 为 `registry.gitlab.steamos.cloud/proton/steamrt4/sdk/arm64-llvm:4.0.20260714.251823-0` 对应的 `sha256:3a8199ffdd54c51f47e1b0d059e6fe583745214043f1f8c2e2e18377e72a3776`，不从浮动 tag 启动。使用工作目录专用 Podman `vfs` 存储和现有 unprivileged UID/GID 映射，不开启 Docker/Podman 系统服务。Gen 23 缺 `CONFIG_TUN`，SDK 构建容器仅在该命令使用 rootless host 网络下载，不改内核、防火墙或 Steam 运行环境。宿主 make 通过生成的 `Makefile.host` 调 Nix Bash，SDK 仍用自己的 `/bin/bash`，不改 Valve 源码。已确认 SDK 摘要和 ARM64 架构，并进入 `make ... redist` 的构建步骤。Valve 上游构建仍联网下载附加依赖并写入时戳；目前是固定源码和 SDK 的构建入口，不声称离线或字节级可复现。`flakes/pkgs/steam-proton-arm64/redist.nix` 按哈希导入完整归档，检查 SteamRT4 ARM64 AppID、启动入口、AArch64 Wine/FEX 和已生成的默认 prefix 模板，保持原始 ELF 和布局；缺件的归档已实测拒绝。原参数干净重建产出 `Proton-Experimental-11.0-ARM64-9b2d233.tar`（2,094,428,160 字节，SHA-256 `36a73bd0f043e26f7d05966e1a3cba1255970e78bf4981a953fe60cefa965e55`）；机主确认同时播放 Chrome 无滋啦或掉声，扬声器 ERR 无新增，详见 [FullIO 构建负载记录](fullio-audio-acceptance.md#concurrent-arm64-build--chrome-2026-12-06)。`flakes` `d7d05be` 的完整 Surface 候选已从该归档构建，`extraCompatTools` 导出独立工具路径，运行闭包无 Podman。新装时从保存的同哈希归档导入（构建脚本见前文；重编输出并非保证字节一致）；不从旧 home 静默取工具。候选已按标准 NixOS switch 安装（`flakes` `d7d05be`）。实际 AArch64 Steam 进程继承固定 provider 与独立工具路径；其 `compat_log.txt` 确认注册 `Proton-Experimental-11.0-ARM64-9b2d233` 并读到了 manifest。用正式客户端的 `steam://rungameid/105600` 走库内启动，Valve FEX 生成的配置使用 Nix rootfs，Terraria 原版 x86-64 窗口出现并获得焦点，游戏日志确认默认 Vulkan 路径使用 Adreno X1-85 / Turnip Mesa 26.2.0；无需加入 OpenGL 或 PulseAudio 专用参数。真实游戏音频节点通过 Steam 的 audio namespace 双声道链接到 protected FullIO sink，尚待机主确认听感、游戏画面与重开。Steam 已下载《辐射：新维加斯》`22380`，build `1510068`、`StateFlags=4`，实机 `FalloutNV.exe` 为 PE32 Intel i386。下载期间自动解析的是默认工具，而非候选 ARM64 Proton；在游戏属性的兼容性页选中 `Proton-Experimental-11.0-ARM64-9b2d233` 后才开始 Windows 验收。18:59:41 Steam 记录 `AppID 22380` 映射到独立 ARM64 Proton，并自动安装 ARM64 SteamRT4 `4185400`（build `26116077`，`StateFlags=4`）。机主随后确认《泰拉瑞亚》和《辐射：新维加斯》均实测正常。本次结论不替代另行记录的工具回退、商店、重启后持久性，也不覆盖尚未选定的 Windows x64 样本。

### 启动及验收边界

1. **固定官方 rootfs，不依赖 `~/.local/state` 的实验目录。** 在 `flakes` 的 Surface 模块把上述官方 Arch `.sqsh` URL 与 SHA-256 固定；用 `unsquashfs -no-progress` 构建只读 Nix store 树，断言 `graphics_provider.json`、客体 x86 loader、Vulkan ICD 和关键图形库存在。宿主无需新增内核 SquashFS/EROFS 选项，不往宿主 `/usr/share` 手工建链接。干净机器可重建；若希望避免大闭包，再用同等固定哈希的显式安装器管理只读版本目录，而不能静默用 home 残留。
2. **修正式 Nix 启动器，而不是改 Valve 客户端或工具目录。** 现有上游 `launcher.sh` 把 provider 导出为固定路径，单设会话环境会被覆盖。让 `hosts/surface/steam-arm64.nix` 把该点替换为包内绝对路径（用 `substituteInPlace --replace-fail` 或同等受检改动），缺文件即报错；另在启动时核验 x86-64 `~/.steam/sdk64/steamclient.so`。缺链接时仅当 Valve 的 `linux64/steamclient.so` 经核对是 x86-64 才建立，保留现有有效链接，对冲突显式警告、不覆盖。保持 `sdkarm64` 不变。需要验证容器侧，不把宿主 `test -f` 当作容器测试：看 FEX 日志和生成的 `RootFS`，在同一个 Soldier/pressure-vessel 中分别测 x86 ELF 和 GPU 枚举；只有确知容器看不到 provider 时才加同路径的只读导出，不打开写入权限或全局 binfmt。
3. **验收不预设游戏参数。** 不在 Nix 打包游戏、按 AppID 改配置或固定单款游戏的图形/音频后端。`SDL_AUDIO_DRIVER=pulseaudio`、`FNA3D_FORCE_DRIVER=OpenGL` 只是可以单独隔离原因的诊断变量，不是第一轮验收条件。先验证原版从库下载后直接启动；若仍无声，查实际 Steam 容器到现有 `pipewire-pulse` / PipeWire 会话的路径，不借修改 FullIO 或默认设备掩盖问题。Proton 的 Windows 路径不用于掩盖 Linux 原生路径问题。
4. **验收以实际游戏为准。** 拿同一台机器在正常 Niri 会话里从库点「开始」，看到主菜单/世界并确认游戏流确实连到保护扬声器，再由机主听到菜单音乐和游戏音效；退出游戏，再启动至少一次；退出 Steam 后重开再从库启动。最后确认普通重启后同样可用，保留既有存档。若只有节点没有可听音频，继续查游戏混音/静音和输出路由，别调放大器增益来试。回退时去掉该游戏选项、切回上一系统代；不要删除游戏、账号、prefix 或存档。

音频探针记录保存在同一实机目录的 `audio-probe.bhYbuvPk/`。复查时，在现有 Niri 用户会话保留实际 `XDG_RUNTIME_DIR`，分别用 `SDL_AUDIO_DRIVER=pipewire` 与 `pulseaudio` 执行 `FEX /usr/bin/python /绝对路径/tests/denali-sdl-audio-probe.py /绝对路径/libSDL3.so.0 /新的私有探针目录/<后端>.ready`，其中 FEX 是前述版本，`FEX_ROOTFS` 为解开的 Arch 树。成功时在约 3 秒内用 `pw-dump` 查询应用名 `Denali FEX SDL Audio Probe` 的节点与链接。探针只提交零 PCM，没有改变任何系统音频配置或启动游戏。正式持久化配置尚未部署。

## 怎么验收（不要把系统 FEX 当成 Steam FEX）

1. **只验客户端。** 实机先核对 `getconf PAGESIZE` 为 `4096`，在本地 Niri 会话以普通用户运行 `steam-arm64`，不加禁用沙箱参数。核对日志选择 host，以及 `readelf -h ~/.local/share/Steam/steamrtarm64/steam` 的 `Machine: AArch64`；还要看运行中的进程、商店/库页面能渲染、退出后能再开。上游启动器会维护 `~/.steam/{root,steam,bin64,sdkarm64}`；已有安装先核对目标，不覆盖现有库或链接。账号认证只由机主在客户端完成。
2. **Windows 样本：《辐射：新维加斯》。** [Steam AppID `22380`](https://store.steampowered.com/app/22380/Fallout_New_Vegas/) 只提供 Windows 版；原版 `FalloutNV.exe` 是 32 位 x86（PE32），使用 [Direct3D 9](https://www.pcgamingwiki.com/wiki/Fallout:_New_Vegas)。它与 Linux x86-64《泰拉瑞亚》覆盖两条互补路径，不是性能 A/B，也不覆盖 Windows x64 / D3D11。由 Steam 安装游戏和匹配的 Steam Linux Runtime 4.0 arm64（AppID `4185400`）。首次测试原版、无模组、无额外 DLL 或启动参数；实际进入 3D 游戏场景（配置启动器或菜单不算）、听到游戏声音并从库再次启动。核对所用的 ARM64 Proton 构建、32 位 PE 和实际 DXVK → Turnip 路径；必要时临时用 `PROTON_LOG=1 %command%` 取证，不能用软件渲染冒充硬件验收。游戏只由 Steam 安装，Nix 不包含游戏或按 AppID 修改运行配置。尚未实测。
3. **单独验 Linux x86 FEX。** Steam 库显示“工具”，确认 `FEX-Emu`（AppID `3127680`）已下载，定位 `steamapps/common/FEX-Emu/fex-compat-tool`（自定义库位置以实际为准）。它不是一个随便放进 `PATH` 就能替代的系统 `FEX`。还需 x86 客体根文件系统及其 `graphics_provider.json` 在游戏容器内可见。[Armbian 安装源码](https://github.com/armbian/configng/blob/4bc97a91e209983a9af241f4076b678d66814e00/tools/modules/software/module_steam.sh) 用 FEX 的 Arch rootfs、`/usr/share/guestos/fex-mesa` 和 `STEAM_COMPAT_GRAPHICS_PROVIDER`；Nix 启动器却直接导出 `/run/fex-emu/rootfs/graphics_provider.json`。两者**不能照抄拼起来**。优先固定 rootfs 版本和校验值，把解开的树只读映射进 Steam FHS 所需位置，并验证 pressure-vessel 内可见。不要移植 Armbian 临时开关宿主 binfmt 的脚本。

   在 Steam 提供的环境内，先走该工具的 `waitforexitandrun --` 运行一个已用 `readelf` 确认架构的 Linux x86-64 小程序，校验固定输出与退出码；再跑 x86-64 Vulkan 枚举和一个实际 Linux x86 游戏，核对硬件渲染。若遇 `ENOEXEC`，区分是客体缺 loader、根文件系统/容器不可见，还是子进程确实需要 binfmt。该社区模块的 `hostBinfmt = true` **会注册 `${pkgs.fex}/bin/FEX` 为全机解释器**；这不是 Steam 管理的版本，不作为隐式补救。`steam-arm64 --doctor` 也会测这些全局项，不能把单一总退出码当作客户端或 Proton 成败。
4. **激进版本并存，不覆盖官方目录。** 官方已有 ARM64 版本优先由 Steam 安装、逐游戏选。社区或自建的完整 ARM64 Proton 发行包放 `~/.steam/root/compatibilitytools.d/<独立版本名>/`，确认 `compatibilitytool.vdf`、`toolmanifest.vdf` 和实际入口在工具目录的正确层级，完全退出并重开 Steam 后逐游戏选择（[Valve 的目录示例](https://github.com/ValveSoftware/Proton/blob/proton-11.0-3/README.md#install-proton-locally)）。单独的上游 FEX 源码/二进制不是可选的 Steam 工具。记录来源、版本、SHA-256、运行时和配套 FEX；不替换 `steamapps/common/Proton*` 内部文件，实验 prefix/存档先隔离或备份，失败切回上一工具。

结论按 **客户端 / Linux x86-64 / Windows x86（32 位）** 分别记录。游戏项记录 depot/build、实际工具 build、GPU/驱动、分辨率、持续运行时间与异常退出/GPU fault；不开全局凭据日志。宿主配置可回滚不等于 Steam 用户目录也回滚。首次范围不含 D3D12、联网反作弊或游戏库兼容率，不动已验收的触摸、FullIO 和休眠基线。
