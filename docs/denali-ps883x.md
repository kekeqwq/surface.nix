# Denali OLED：USB 3 反插、固件交接和空口参考时钟

**结论（2026-12-16）：** 两口都空时，本机两颗 PS8830 的六路供电使用计数都为零，两个参考时钟仍各有一个准备和使能引用。Linux 的睡眠指令列表即使没有这两个时钟的记录，也不能证明它们在睡中关闭。尚未测得它们消耗多少电，不能用这个现象解释之前约 2 W 的电池夜。下面的修改**只供检查**，不选择新启动内核，不替换模块，不参与日用、回退或 Live。

## 本机证据

非 5G X1E80100 OLED，Gen 52，`7.4.0-rc4-Surface`。20:46:46（UTC+8）清醒快照：磁吸、USB 等四项输入和两项 UCSI sink 视图均离线，仅四个 USB 根 hub，两个 Type-C 口均无伙伴，DP-1/DP-2 断开，eDP 连接且启用。两表均在放电，但 BAT1 仍为 100%，不满足[配对电池筛查条件](denali-platform-qualification.md)。以下不是睡前、睡后差分。

| 端口与已绑定器件 | DT 时钟 → CCF | prepare / enable | `_ao` 同伴 | `VREG_RTMR{0,1}` 使用数（1P15 / 1P8 / 3P3） |
|---|---|---:|---:|---:|
| 下口 0，`1-0008`，`i2c3` | `RPMH_RF_CLK3` (10) → `clk3` | 1 / 1 | 0 / 0 | 0 / 0 / 0 |
| 上口 1，`3-0008`，`i2c7` | `RPMH_RF_CLK4` (19) → `clk4` | 1 / 1 | 0 / 0 | 0 / 0 / 0 |

当晚同一 boot 的[裸机短测](denali-platform-qualification.md#12-月-16-日晚裸机筛查)，在 60 s 预检前、醒后 +60 s 随访结束后分别复读，上表 14 个数两次都与 20:46 一致。它们说明空口引用在恢复后仍可见，没有新增计数；两次都在清醒时，不是平台入睡、退出时的采样，也不能推断期间是否曾释放。

此前接上口 DP-2 时，上口三组计数为 3 / 1 / 2，下口均零。[板级 DTSI](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi#L791-L887)每颗六个 supply 句柄共用三组 [GPIO 控制的固定电压 regulator](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi#L162-L262)，与下文 RPMh 时钟的 VRM 请求不是同一资源。`regulator-boot-on` 不等于 `regulator-always-on`；`num_users` 是 `rdev->use_count`，不是电压或电流。复位分别用 PM8550 GPIO10、TLMM176，均为低有效；它们不是已证实的 VBUS 开关。时钟计数也不是频率读回，不能单凭引用数确定唯一消费者。

复核只需已正常启动的设备和有权读取 debugfs 的本机终端。在清醒且没有电池测试进行时，先记录 [拓扑快照](../scripts/denali-battery-cycle.py)，再读以下计数；缺项、权限不足都不补零。不要读写 `clk_prepare_enable` 控制文件，也不要强制解绑、改方向、写 regulator 或手动复位。

```sh
set -eu
for c in clk3 clk3_ao clk4 clk4_ao; do
  for k in clk_prepare_count clk_enable_count; do
    printf '%s %s ' "$c" "$k"
    head -n 1 "/sys/kernel/debug/clk/$c/$k"
  done
done
for r in /sys/class/regulator/regulator.*; do
  name=$(head -n 1 "$r/name")
  case "$name" in VREG_RTMR*) printf '%s ' "$name"; head -n 1 "$r/num_users";; esac
done
```

## 为什么 trace 里没写不等于时钟已关

[rc4 的 PS883x](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/usb/typec/mux/ps883x.c) 在 probe 时使能电源和 XO，`ps883x_reset()` 只断言复位、释放六个 supply 引用；时钟保留到错误清理或移除。它没有按系统挂起释放 XO 的回调。这里的 XO 是这颗器件的参考时钟句柄，不是要关全机晶振。

1. [clk-rpmh.c](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/clk/qcom/clk-rpmh.c) 的 X1E 表选择 `clk3_a2` / `clk4_a2`。普通句柄请求 sleep、wake、active，`_ao` 仅请求 wake、active；同伴按位或，只发相对上次成功聚合值发生变化的状态。驱动从 Command DB 取 `clka3` / `clka4` 的基址，VRM enable 偏移为 4。本机历史两份表中基址分别为 `0x45000`、`0x45100`，各有同址的 `rfclka3` / `rfclka4` 别名，故核查的是 `0x45004` / `0x45104`，不是只按基址查名字。重装后重新核对表，不据此操作硬件。
2. [rpmh.c](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/soc/qcom/rpmh.c) 的单请求路径把 sleep 存在 `sleep_val`，wake **和 active** 都更新 `wake_val`。仅 active 当场交给 RSC。时钟开启的 active 请求走同步 API，撤销走异步 API。`rpmh_flush()` 在缓存未变时复用；重建时先失效旧表、处理批请求，再用 `is_req_valid()` 筛单请求。只有两个值都已知且**不相等**才写一对 sleep / wake 指令。
3. [rpmh-rsc.c](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/soc/qcom/rpmh-rsc.c) 的 `rpmh_rsc_write_ctrl_data()` 只是找槽并写入缓冲，不当场触发。本机所用 `hamoa.dtsi` 的 `apps_rsc` 有 `system_pd`，配置 3 active、2 sleep、2 wake、0 control TCS。是否注册 genpd / CPU PM 通知还取决于硬件 solver 和实际域绑定；不能从 DTS 断言某夜调用了哪条路径。

在请求成功、无其它投票变化的单资源模型中：

| 普通 / `_ao` 引用 | active | 缓存 sleep / wake | 本次重建的这项单请求 |
|---|---:|---:|---|
| 有 / 任意 | 1 | 1 / 1 | 跳过 |
| 无 / 有 | 1 | 0 / 1 | 写 sleep 0、wake 1 |
| 无 / 无 | 0 | 0 / 0 | 跳过 |

所以即使完整抓到一次重建，第一行与第三行都可能**没有**这项指令。历史两段 trace 未找到上述 enable 地址，无法区分这两行。另有失败边界：模拟 active 提交失败，缓存已经更新，时钟层的上次发送值却不更新；`unprepare` 没有错误返回给消费者。请求、CCF 引用、缓存、TCS 编程、固件合并结果和物理功耗必须分开。

## 四个可比较的版本

12 月 16 日同时复查 kernel.org 的 mainline、linux-next 和 stable 标签：v7.3、v7.4-rc7、next-20261215、v7.3.9。rc4 与 rc7 的该文件相同；v7.3.9 还缺 X1E USB4 限制、配置后 30 ms 等待以及 DP F 处理，不能当作同一基线。`usb-linus` 是 rc7 的 `0c2bc7e77f8a`，`usb-next` / `usb-testing` 均为 `ed33571be246833f63e637e6333cceede7be2ab3`。只比较目标文件，不据此升级整棵内核。

| 阶段 | 相对前一阶段的变化 | `drivers/usb/typec/mux/ps883x.c` SHA-256 |
|---|---|---|
| `rc4` | 锁定 `b6a9fa34ce41`；已有 `b38fa168a848` 的闲置复位 | `e73d203dc2ebba71547668c41719b7b10901f09b550327831e51018adca234e0` |
| `usb-next` | 已合入 USB 开发树的两项，结果逐字节等于该树和 `next-20261215` | `a0863a20c11a70b97c752c2f897bbf7e1bb8e9b57cf58dc602c7255cc65600ea` |
| `cleanup`（对照） | 两项邮件列表提案，12 月 16 日均获 Ack，以上快照尚不含 | `9024742b3adfd96dfeab8318af89b882ccd3b93695dbb4d3fa66c5b1d18e2edd` |
| `idle-xo`（实验） | 仅多一份[本地检查补丁](../pkgs/patches/denali-ps883x-idle-xo-check.patch) | `ca0869858dad0dee2110ab5b84c65c121c82912451ce37fb00db99202323db70` |

- [1f9d65e06cab](https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/commit/?id=1f9d65e06cab8736476b144401bf67db85e920c8)：每次解除复位前给 VDDIO 20 ms，之后给固件 60 ms。[640d4a56958f](https://git.kernel.org/pub/scm/linux/kernel/git/gregkh/usb.git/commit/?id=640d4a56958f9ff49ec2b1bba4f7f88dd1eedef8)：从复位恢复时先清三个连接状态寄存器，等 10 ms 再写目标配置，针对反插 USB 3 不识别。两者均抄送 stable，不代表已进本机或稳定版。
- [交接提案](../pkgs/patches/denali-ps883x-keep-firmware-link.patch)在 probe 确认 `CONNECTION_PRESENT` 时保留固件链路；读取报错不等于确认，仍可能复位。[清理提案](../pkgs/patches/denali-ps883x-balanced-disable.patch)避免已在复位时重复释放电源。二者来自 Jens Glathe 的 12 月 13 日 v1，补丁内有原邮件链接；[交接 Ack](https://lore.kernel.org/linux-usb/ayJaXPETQI6dwiUv@black.igk.intel.com/)、[清理 Ack](https://lore.kernel.org/linux-usb/ayJaoyTG3Bf8lq81@black.igk.intel.com/)。
- 本地实验须同时匹配 `microsoft,denali-oled`、`qcom,x1e80100` 和 `parade,ps8830`。只在原有闲置复位路径中，先断言复位、释放持有的 XO，再按原顺序释放供电；恢复时先使能供电，再申请 XO，成功才解除复位和写寄存器。申请失败则撤回供电，不写配置。GPIO 方向或电平设置报错后，本实例不再做实验性闲置时钟释放；这不修正上游忽略 GPIO 错误的所有后果。驱动卸载仍释放自己持有的引用。
- PMIC GLINK 先通知方向再切模式。`SAFE` 且方向仍有效时不复位；方向变 `NONE` 本身也不复位，随后 `SAFE` 才复位。驱动的显式 USB2 模式同样复位；不能把所有 USB 2 设备都等同于收到了这个模式。未改变现有 USB4 限制、系统睡眠、唤醒、充电、角色或 [VBUS](denali-vbus-cutoff-implementation.md) 策略。

## 从空白环境复核

只依赖仓库、`flake.lock`、[固定来源与哈希](../pkgs/denali-ps883x-check.nix)和公开 Linux 源码，不需要 MSI、旧盘、私有回执或已安装模块。AArch64 Linux 上逐条执行：

```sh
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-ps883x
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-ps883x-control-compile-object
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-ps883x-idle-xo-compile-object
```

第一项从实际源码[提取 C 函数和结构](../tests/denali-ps883x.py)，在用户态模拟硬件边界。[生命周期](../tests/denali-ps883x-lifecycle.c)每阶段交替两个方向跑 100 轮，覆盖 USB、DP C–F、瞬时 SAFE、重复闲置、固件交接、移除、六路供电使能、时钟、注册、GPIO 及寄存器故障。前两阶段特意要求复现已闲置时多余的六次 disable；后两阶段禁止。初始清零失败会回到复位，最终写入失败并不保证回到复位。[RPMh 回放](../tests/denali-ps883x-rpmh.c)覆盖两个时钟、同伴聚合、缓存重用、写入失败及同值省略。没有模拟总线电气、并发调度、固件仲裁或真实插拔。

Mac 上 GNU patch 零 fuzz 与 `git apply` 逐步结果相同；四阶段 AArch64 内核头语法检查、宿主 GCC、Clang ASan/UBSan、19 项故意破坏的反例（含固定电压 supply 错接、缺失或驱动类型改变）和 Nix 求值通过。日用仍是 64 份补丁；后两项在相同配置上分别追加 4 / 5 份补丁，仅请求 `ps883x.o`。12 月 16 日 `047a572` 在 Surface 原生执行三项均返回 0，四阶段各 100 轮及 RPMh 回放通过。两份 AArch64 ELF 可重定位对象 SHA-256：对照 `632f9a70e5f3b171aea29a5902d3cf98b8eb5eddd809eb98608c4a4e9cd335b3`，实验 `75c5e53f8621859ddef148a65530df4867f3ed2240864975ab6ffdb6ac99ade1`。不再有 Kconfig EOF，仍有 nixpkgs 替换种子的弃用警告。`next-20261216` 的 PS883x 与上表 `usb-next` 相同。未加载；`.o` 不是可加载模块。

**实机判断顺序：** 保留 Gen 52 历史对照，Gen 54 正式栈未启用上述改动。具备独立回退条件后，先独立验证 USB 修复、交接和对照，再比较只差闲置 XO 的两版；不热换模块。每口正反插都要验证实际 SuperSpeed 速率和数据、DP 热插拔与睡醒、输入充电、带设备冷启动和重复断开重接；480 Mb/s 的 U 盘不够。任一丢链、复位/投票告警、异常电源引用或恢复回归均停止候选，回到已知可用启动代。只有同拓扑、同表、实睡与恢复均合格的重复电池测量，才能讨论节电效果。
