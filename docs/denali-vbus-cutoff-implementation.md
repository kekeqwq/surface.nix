# Denali：休眠 VBUS 断电实现设计（条件化；等待板级取证分支）

状态：2026-12-14。本文是 `denali-vbus-board-probe-plan.md` 的下游实现设计，
**不是部署物**；启用前提是该计划拿到机主实板证据并落在分支 A。当前睡眠基线不改动。

## 分支门槛

- **分支 A**：母座 VBUS 开关的 EN/ON 由 AP 可访问且无其它驱动占用的 TLMM GPIO 驱动。
- **分支 B**：EN 由 ADSP/PMIC 或不可控点驱动 → 无 AP 路径；不写代码，转母板级改线
  （机主决定）或厂商接口议题。

## 分支 A 载体：显式 notifier 模块（非 regulator 框架）

锁定内核源（v7.4-rc4-Surface）核实，排除上游风格 DT 载体：

- `drivers/regulator/fixed.c`：`fixed_voltage_ops` 为**空**（无 `enable/disable/
  set_suspend_disable`）；`enable-gpios` 由 regulator core 泛化控制。
- `drivers/regulator/core.c` `__suspend_set_state()`（约 1082 行）：`DISABLE_IN_SUSPEND`
  仅在 `ops->set_suspend_disable` 存在时生效，否则**静默返回 0**；`regulator_suspend()`
  （6338 行）对无 state-mem 约束的 regulator 直接返回 0。
- 零消费者时 `enable-gpios` 在 probe 后保持**释放**电平：若现在给 Denali 加
  `regulator-fixed`（DT 无 TCPC 消费者），EN 会被拉到释放态——若 EN 实为
  上拉/硬件默认接通，等于**开机即断 VBUS**，破坏日用基线。

结论：分支 A 用**默认关闭的显式内核模块**（`denali-vbus-cutoff` 形态），经
surface.nix 选项显式启用；不经 regulator 框架、不加 DT 节点。

模块代码与接线已就绪（未启用、未部署）：
`pkgs/denali-vbus-cutoff.c` + `pkgs/patches/denali-vbus-cutoff.patch`
（`patch -p1` 已对锁定源 Kconfig/Makefile 验证干净应用，且应用结果与源文件
逐字节一致；**对象级编译门槛已过**：见下节）+
`modules/denali/vbus-cutoff.nix`（选项 `surface.devices.denali.vbusCutoff`，
默认关；启用时 kernel 变体加 `CONFIG_DENALI_VBUS_CUTOFF=m` 并经 modprobe
options 传参；assertion 拒绝无 GPIO 启用）。回滚依赖
`pm_notifier_call_chain_robust`（suspend.c:385）：PREPARE 返回 NOTIFY_BAD
即由内核自动跑 POST 回滚；xHCI 唤醒掩蔽在 probe 时读 sysfs 精确保存/恢复。

## 12 月 14 日：对象级编译门槛（scratch 构建，未部署）

在 Surface 本机用锁定源 `linux-v7.4-rc4-source`（pin
`b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f`）+ 固定 clang wrapper 21.1.8 做
`O=` 外置 scratch 构建（单线程 `nice -n 19`，产物全在 `/tmp`，结束后清理；
只读 store 未触碰）。scratch config 仅关闭依赖宿主 libcrypto 的 hostprogs
（`MODULE_SIG`/`MODULE_SIG_ALL`/`MODULE_SIG_FORMAT`/`ASN1`），**不是**部署配置。

结果：

- `CC [M] denali-vbus-cutoff.o` **零诊断通过**（18480 B 对象已存收据）。
- 门槛抓出并修复两个真实缺陷：缺 `<linux/delay.h>`（`msleep` 隐式声明）；
  `wake_saved` 误为 `bool` 使 `read_wakeup_state` 的负 errno 分支成死代码且
  失败态被误判为“已使能”——改为 `int`。补丁 SHA 因之更新为
  `d5ed8712c97cd873f1feea2273503cc1c85f6ea19558b2be3417ec19e5c7261c`。
- MODPOST 因 scratch 树无已构建 `Module.symvers` 报未解析符号（预期）；
  **.ko 链接门槛留给首次完整启用构建**，对象级通过不等于可加载。
- 收据：Surface `~/.local/state/denali-sleep/vbus-module-compile.d2ff44/`
  （compile.log、prepare.log、notes.txt、denali-vbus-cutoff.o、SHA256SUMS）。
- **Mac 交叉构建尝试（12 月 14 日，已止）**：欲在 Mac 上交叉构建启用变体
  提前关掉 .ko 门槛；eval 通过后 `nix build` 失败于
  `installkernel.drv: platform mismatch (required aarch64-linux, host
  aarch64-darwin)`——nixpkgs 内核从 darwin 交叉不可行，属工具链边界。
  但尝试抓到真 bug：`kernel build.nix:47` 在 **eval 期** `builtins.readFile
  configfile`，`pkgs.writeText` 输出在构建期才存在 → 首次启用构建必炸
  （“path ….drv is not valid”）。已改为仓内真实文件
  `pkgs/config-denali-vbus-cutoff.aarch64`（= 主 config +
  `CONFIG_DENALI_VBUS_CUTOFF=m`，SHA `0ae40554…befc51`）。
  .ko 链接门槛仍留给 Surface 上的首次启用构建（owner 执行）。
- **选项接线 eval 门槛**：`tests/denali-vbus-cutoff-eval.nix`（evalModules +
  stub，不构建）5/5 通过：带证据 GPIO 启用时双断言真；无 GPIO 或 offLevel
  非法时断言拒绝；cutoff 关或 denali 总开关关时 `boot.kernelModules` 为空
  （双门控生效）。输出：`{ t1_ok = true; t2_no_gpio_fails = true;
  t3_bad_level_fails = true; t4_disabled_empty = true; t5_denali_off_empty = true; }`。

模块行为（选项：每口 GPIO 编号、关断电平、启用开关）：

1. **suspend prepare**（有序）：
   a. 记录并掩蔽 xHCI 唤醒源：`a600000.usb`、`a800000.usb` 的 `power/wakeup`
      （见下方唤醒源普查；这是"插手机不唤醒"的已知唤醒路径）。
   b. gpiod 驱动两口 EN 到关断电平，**回读校验**。
   c. 回读不符或 gpiod 报错 → 中止挂起：恢复 EN 原电平、解除唤醒掩蔽，
      干净失败（不进入半断电状态）。
2. **suspend complete / resume early**：恢复 EN 到开电平并回读；解除 xHCI 唤醒
   掩蔽；校验两口重新枚举（lsusb / port status），不满足则报警不静默。
3. **挂起失败回滚**：与 1c 同一路径；唤醒后任何中间态都恢复原状。
4. 唤醒掩蔽**只含 xHCI 两口**；`gpio-keys`（实体电源键）保持唤醒；热传感器、
   remoteproc 唤醒属性不动。

## 唤醒源普查（2026-12-14 live read-only）

wakeup-enabled：`gpio-keys`、`32300000.remoteproc`、`6800000.remoteproc`、
`a600000.usb`、`a800000.usb`、4× thermal-sensor。**无** ucsi/typec/pmic_glink 独立
wakeup 节点；中断面仅 `pmic_pwrkey`(232) 与 `ipcc/glink-smem`(254) 相关。
推论：手机插入的唤醒路径是 **xHCI 端口 connect**（HS/FS 设备插入中断），掩蔽
a600000/a800000 即覆盖；ADSP attach 唤醒（Rp pull-up 若在常供电轨上）为**待验证项**：
在基线 build 上做有监督试验（deep 中插手机观察是否唤醒）即可判定，无需新硬件。

## 验收门槛（分支 A 启用后，逐项实测）

0. **机制预试验**（无需重建内核）：取证确认 EN 后，先跑
   `scripts/denali-vbus-cutoff-probe.sh --chip N --line M --off-level L`。
   **载体更正（12 月 14 日）**：运行内核 `CONFIG_GPIO_SYSFS=n`（`/sys/class/gpio`
   空），旧版 sysfs export 探针在本机不可用；改用 gpio 字符设备载体
   `scripts/denali-vbus-gpio-chardev.c`（v1 ioctl，按锁定源 uapi 头编译，
   Surface 上 `cc -Wall -Wextra -Wno-cpp` 零告警通过）。探针先 `info` 打印
   线名/consumer 供人工确认，GO 后才驱动；TLMM 为 `pinctrl@f100000`
   （gpiochip9），其余 chip 为 `gpio@8800` 系与 aux。Surface 上探针副本
   SHA-256 `f6ba6a7e…3b0db7`。清醒态单口驱动 EN 关断电平 + 回读 + 超时恢复，
   验证开关语义与极性；通过后才做模块集成与挂起试验。

1. 每个母座在 `deep` 期间源侧 VBUS 实测撤除（万用表/夹具跨 VBUS-GND）。
2. 预接无回供负载的坞：每口单独验证失电，不需拔插。
3. 两口各插关反向供电的手机：不充电、不唤醒。
4. 实体电源键唤醒后：不重插恢复供电与枚举。
5. 挂起失败回滚：人为制造 prepare 失败，验证恢复原状。

以上未全过之前，目标不标记完成（电气验收优先于逻辑/状态/ACK 信号）。

## 已排除载体（含既有证据）

- `regulator-fixed + regulator-state-mem`：本文源核实，无效且危险（见上）。
- UCSI `SET_CCOM`/`SET_PDR`/`CONNECTOR_RESET`/`SET_POWER_LEVEL`：ADSP 拒绝或仅重连
  （`typec-prswap.90d9e625/`、`ucsi-cap.kp9bT1So/`）。
- xHCI 口级禁用：负对照（坞仍亮），且只断数据口电源描述不等于母座 VBUS 开关。
- sysfs `power_role`/efivars/`ucsi-source-psy-*`：只读或 ADSP 拒绝（`typec-sw-surfaces/`）。
**12 月 14 日：gate-0 实机排除 TLMM 候选集（port0）。** 有监督两轮（坞长亮灯确认 VBUS 在位，收据 `gate0-round1.20261214/`、`gate0-round2.20261214/`）：第一轮驱 chip9 line 6/184/7 到 0、170 到 1——但 6/184/7 空闲电平实测已为 0（census 时的 1 已随睡眠周期消失，flags 0x8→0x4），驱 0 等效未改变，仅 170 真实翻转 0→1 且坞无反应；第二轮把 6/184/7 翻到空闲反方向 1，各保持 20 s、回读收敛、恢复释放，坞仍无反应。结论：{6,7,170,184} 对 port0 的 VBUS EN 整体排除，两个驱动方向均实测。含义：母座源 VBUS 开关不由 AP 可见 TLMM GPIO 控制，与既有证据链自洽（47 项 regulator 无 VBUS 轨、GPIO ledger 无 usb/vbus consumer、role swap 与 OTG 归 ADSP/UCSI PPM）。剩余原生路径候选：(a) `deep` 睡中 VBUS 现状实测（坞灯 + 手机插入，零风险）判定睡中是否已断电；(b) UEFI Setup（HII）USB 睡眠供电选项，Linux 侧不可见，owner 一次重启可扫；(c) 板级确认层：trace FPF2495C 类开关 ON/C3 脚实际驱动源（PMIC/ADSP 引脚即闭环解释）。UCSI  opcode 面已证无 sustained VBUS-off 命令，不再重复。

**12 月 15 日：睡中现状、gate-0 排除与固件侧线索闭合。** 有监督 `deep` 试验（收据 `deep-vbus-state.20261214/`）：坞灯睡中常亮、手机插 port1 可充电、插入不唤醒、电源键唤醒正常 ⇒ 原生 `deep` 不清任何一口 VBUS，目标行为不满足；gate-0 两轮（`gate0-round1/2.20261214/`）已双向排除 TLMM chip9 {6,7,170,184}。固件侧新线索同轮闭合：UEFI capsule（`Surface_UEFI_175.449.235.bin`，高熵、全图 0 条 UTF-16 串 ⇒ HII 数据库非明文）ASCII 串层出现 `usb-suspend`、`wls-usb-prior-swap`、`usbpd-enable`、`boot_usb_handle_charger` 等名字表成员，但 efivars 130 项中**无**任何 usb/suspend/charg/power 名字 ⇒ `usb-suspend` 不是本机 EFI 变量，无可写固件变量杠杆；HII 字符串不可读使 Setup 选项存在性只能靠 owner 目视 UEFI Setup 一次重启闭环（概率低）。同轮处理唤醒后静音回归：`fullio-endpoint-keeper` 对 EAGAIN 终态退出改为等严格更新 trigger 在新窗口重新施加绝对集事务（收据 `audio-keeper-eagain.20261215/`、`keeper-fix-deploy.20261215/`，push `1f4f1a7`、lock `bda7370`、REBUILD-RC=0、运行态字节一致）。剩余原生杠杆仅 owner 动作：目视 UEFI Setup、板级 trace FPF2495C 类开关 ON/C3 脚驱动源。
