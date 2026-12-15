# Denali USB-C VBUS 休眠断电：启用 runbook（分支 A）

状态：2026-12-14。**前置未满足前不得执行**：gate-0 探针
（`scripts/denali-vbus-cutoff-probe.sh`，v2 chardev 载体）已在清醒态单口验证
开关语义与极性。EN 的 chip/line/电平来源二选一（均需收据）：

1. **ACPI 候选路径（新增）**：DSDT GPIO 台账给出固件声明的 USB 输出候选
   chip9 line 170 → 6 → 184 → 7（见 `denali-vbus-board-probe-plan.md`
   “ACPI DSDT GPIO 台账”与收据 `acpi-gpio-ledger/`）；gate-0 逐条验证，
   坞失电即命中。ACPI 声明 ≠ 电气连通，命中后仍建议板级确认。
2. 板级通断取证（`denali-vbus-board-probe-plan.md` 前半）：最硬证据。

设计依据：`denali-vbus-cutoff-implementation.md`。对象级编译门槛已过（Surface scratch
构建，收据 `~/.local/state/denali-sleep/vbus-module-compile.d2ff44/`）；选项接线 eval 门槛
5/5（`tests/denali-vbus-cutoff-eval.nix`）；**.ko 链接门槛在本文第 1 步的首次启用构建关闭**。

## 0. 前置检查（只读）

```sh
# 基线与启动链仍安全（ESP 审计收据 esp-audit.*）
readlink /run/current-system; readlink /run/booted-system
# 台账收据在案（gpio-ledger.*）：TLMM=chip9，无 Linux VBUS 消费者
ls ~/.local/state/denali-sleep/ | grep -E 'esp-audit|gpio-ledger|vbus-module-compile'
```

## 1. 首次启用构建（owner 在 Surface 执行；sudo 走 Rex 认证标签页）

在 `~/Repos/flakes` 的 surface 主机配置中加入（值来自板级取证收据，不得猜）：

```nix
surface.devices.denali.vbusCutoff = {
  enable = true;
  port0Gpio = <取证口0 line>;   # TLMM chip9 的 line
  port1Gpio = <取证口1 line>;
  offLevel = <取证电平 0|1>;
  maskUsbWake = true;            # 默认 true：掩蔽 a600000/a800000 唤醒
};
```

然后普通部署流程：

```sh
sudo nixos-rebuild switch --flake .#surface
```

**编译门槛验收**（构建产物，switch 前）：

```sh
# 结果闭包里的模块存在且 vermagic 与运行内核一致
find /nix/store -maxdepth 4 -path '*lib/modules*denali-vbus-cutoff.ko' 2>/dev/null
modinfo <该 .ko 路径> | grep -E 'vermagic|parm'
# vermagic 必须含 7.4.0-rc4-Surface；parm 应见 port0_gpio/port1_gpio/off_level/mask_usb_wake
```

断言保护：无取证 GPIO（两值均 -1）或 offLevel ∉ {0,1} 时 eval 期即失败，不会产出半启用配置。

## 2. switch 后验证（只读 + 模块自述）

```sh
lsmod | grep denali_vbus_cutoff
dmesg | grep -i 'vbus-cutoff'   # 应有 "vbus-cutoff: loaded (port0 gpio X, port1 gpio Y, off L)"；唤醒态不可读会出 warn
cat /sys/module/denali_vbus_cutoff/parameters/{port0_gpio,port1_gpio,off_level,mask_usb_wake}
# 唤醒掩蔽生效前的基线（probe 保存的原值）应在 dmesg/收据中
cat /sys/devices/platform/soc@0/a600000.usb/power/wakeup
cat /sys/devices/platform/soc@0/a800000.usb/power/wakeup
```

模块 probe 只保存状态并注册 notifier，**不驱动 EN**；EN 只在 PM_SUSPEND_PREPARE 被驱动。

## 3. 电气验收门槛（逐项实测，缺一不可宣称成功）

1. 每个母座 `deep` 期间源侧 VBUS 实测撤除（万用表/夹具跨 VBUS-GND）。
2. 预接无回供负载的坞：每口单独验证失电，不需拔插。
3. 两口各插关反向供电的手机：不充电、不唤醒。
4. 实体电源键唤醒后：不重插恢复供电与枚举。
5. 挂起失败回滚：人为制造 prepare 失败，验证恢复原状（NOTIFY_BAD → 内核自动跑 POST 链）。

LED、USB 去枚举、名义 `voltage_now`、role、wake 掩蔽、ACK、静态签名、哈希收据、mock 测试
**均不算**电气证据。

## 4. 回滚

- 配置级：`vbusCutoff.enable = false` 后普通 rebuild（模块不再进 kernelModules）。
- 运行时级：`rmmod denali_vbus_cutoff`（模块 exit 路径恢复 EN 电平与唤醒掩蔽）。
- 挂起中失败：内核 robust notifier 链自动跑 POST 恢复；无需人工。
- 不改动睡眠基线、不保留临时启动项；最近已知可用代保留。

## 5. 证据与收据归档

每次试验的脚本、readout、SHA-256 收据入 `~/.local/state/denali-sleep/<name>.<rand>/`；
板级取证照片/通断记录与本文第 0 步检查一并归档后才可进入第 1 步。