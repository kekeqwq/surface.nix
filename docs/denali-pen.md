# Denali OLED 手写笔实验（2026-12-16）

**默认关闭，未部署，未实笔验收。** Gen 52 上的是原生 G6 手指触控，不是本实验。只考虑非 5G OLED 的 `001C:045E:0C83`，不匹配 LCD `0C80` 或磁吸键盘触控板 `09AF`。不在[离电裸机基线](denali-platform-qualification.md)中夹带此变更。

## 为什么不直接启用 iptsd

[production-v1](https://github.com/geocausa/SP11X1e-touchscreen/blob/1cb0ce2b3cc95821433410081b6cbba634eddc41/production-v1/mshw0485_touch.c) 直接生成手指事件，未提供 iptsd 需要的 HID 描述符、Feature 和 DFT（笔的天线测量）报告。触点面积和手指压力估算不是笔压。旧的 [SPI-HID + 通用 iptsd](denali-touchscreen.md) 则由用户态同时生成触屏和笔，两套方案不能叠加。

参照 [SP11 补丁 0043](https://github.com/FadyAckad/linux-sp11/blob/b7793e2fa5ffecffc18ace2fd02472be1ef81f73/drivers/input/touchscreen/mshw0485_touch.c)、[Fedora 硬件记录](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/hardware.md)和 [OE 配置](https://github.com/ooaklee/linux-surface-pro-11-oe/blob/aba8c0b65ea73422c8e15868606bb934780a066e/userspace/iptsd-sp11/config/surface-pro-11-0c83.conf)。外部实测主要是 **5G OLED**；其默认最小 `05` 初始化和低电平 IRQ 与本机不同。这里不移植其整套驱动，不改本机单响应下降沿 IRQ、原生 HEAT 解析、A1/A5、`05` 和 `70` 握手、冷启动或 [OLED 有界重试](denali-oled-resume-candidate.md)。这些差异是否影响实笔报告速率仍未知。

- [驱动接点](../pkgs/patches/denali-mshw0485-pen.patch)只在现有设备描述符验证、1484 B 报告描述符和 119 B Feature `06` 几何验证后缓存数据；整次原生初始化成功才排队。非冷启动策略不建桥。没有额外 SPI 读写、配对、控制器固件更新或新唤醒源。
- [HID 子设备](../pkgs/denali-pen.h)只允许私有驱动以 `HID_CONNECT_HIDRAW` 接管。拒绝通用 HID 输入，检查两项 Feature 和四项输入报告位长。`GET 06` 只返回本代缓存；仅接受 iptsd 启停用的 `SET 05 {0,1}`，两种值都不下发。其他请求拒绝。只转发 DATA `0b/0c/0d/1a`，检查扫描时间后的外层帧长和描述符上限。`01/12/40/6e` 等不转发。用独立缓冲调用 `hid_safe_input_report()`，不让 HID 填充或改写原生手指数据。无读者不复制。DFT 仍属敏感输入，禁止公开原始包。
- 复位、传输错误或冷初始化立即使上一代失效。每次成功初始化后用可冻结工作队列延后 250 ms，最多尝试一次。注册前与发布前核对代号；注册、销毁不持有 SPI `io_lock`，Feature 回调不回取该锁。挂起、移除先停 IRQ、排空恢复，再同步取消笔工作并销毁旧子设备。注册失败只影响笔，不触发面板重置。挂起失败仍靠原生恢复路径重建。
- [专用规则](../modules/denali/72-denali-pen.rules)同时匹配 HID 父名和 `denali-g6-pen` 驱动。`$id` 是本代父设备名，例如 `001C:045E:0C83.000f`，不是可重用的 `hidrawN`。每代有自己的 `/dev/surface/denali/pen/$id` 和 [服务](../modules/denali/pen.nix)，`BindsTo` 跟随设备删除，`flock` 串行化新旧 uinput 所有者。没有恢复轮询、阻塞式睡眠钩子或对其他设备的探测。通用 `services.iptsd` 仍关闭，不增加用户的设备权限。
- [锁定的 iptsd](../pkgs/denali-pen-iptsd.nix) 3.1.1 与外部 3.1.0 [之间](https://github.com/linux-surface/iptsd/compare/a83bc1232f7096f8b33b50fdbda249cd640de670...106f944ac097f8eb779bdfee0487d58ae853c375)只有打包、依赖和 CI 变化。专用[小补丁](../pkgs/patches/denali-iptsd-pen-only.patch)拒绝机型、46×68 几何或[笔专用配置](../modules/denali/pen.conf)不符的设备，移除第二个触屏的创建路径，关闭触点运算。`Report::bytes()` 只计字段，编号报告读取时另留 ID 字节，按实际返回长度判定。合成 4349 B 负载需 4350 B 缓冲；未证明本机实报已截断。没有改变 DFT 算法或引入他机校准。

## 从空白存储复现

用仓库与 `flake.lock`，按[普通安装流程](local-live-build.md)准备基础系统。笔本身无需新增私有固件、旧系统描述符、抓包或个人目录。锁定输入、补丁顺序见 [flake.nix](../flake.nix)：

| 输入或结果 | 哈希 |
| --- | --- |
| geocausa `1cb0ce2b3cc95821433410081b6cbba634eddc41` 解包 NAR | `sha256-5kmgoD1n1AVCr2vt1oBsDsFkOf552lnyLU8h9/Alz5A=` |
| `mshw0485_touch.c` 经 regulator、transport、A1、panel-retry | `8d8a393db31a321848c2acc42ad3b21f66f31f1c07ad2526a6cf8c39a3d1c59b` |
| 再叠加 pen 后的 C 文件（不含外部头文件） | `4baa736221a953dff6dec55e19768f9e200f9e9d53470d4e1e53e295265813f3` |
| `pkgs/denali-pen.h` | `a2f12338f0394330554cb8448e3cc4fb600acb0702ae410398bb8ed1ceeb19d7` |
| iptsd `106f944ac097f8eb779bdfee0487d58ae853c375` 解包 NAR | `sha256-NoqHESTMXyIC9K2ZLzau8ZTdGxPW6Jsh0Y/9bQzcqtI=` |
| 专用 `daemon.hpp` / `runner.hpp` | `db51a68d471384371cc27183e0021ea2945f86c09c354483284a03803c34202b` / `39c981869bce7160cfae97b05161d6fe0bfd27dc0a2ff4052c8689645f658d61` |

除 NAR 外均为 SHA-256。原生 AArch64 在硬件仓库独立检查，不激活：

```sh
nix eval --offline --impure --json --file tests/denali-pen-eval.nix
nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-pen-bridge .#checks.aarch64-linux.denali-pen-rules
nix build --no-link -L --max-jobs 1 --cores 2 .#denali-pen-iptsd
nix build --no-link -L --max-jobs 1 --cores 2 .#denali-touch-pen
```

最后一项依赖匹配的内核开发树，可能引起内核重建，先核对 kernel.org 标签、补丁和恢复条件。每条保留完整日志和退出码。Mac 已核过两个解包哈希、GNU `--fuzz=0`、Gen 52 内核头下的 AArch64 Clang 语法和 [17 项求值](../tests/denali-pen-eval.nix)；开关只替换一个触控模块，原内核、最终 DTB、冷初始化参数不变。相对于此前补丁整理后的本地基线，不意味着可混装 Gen 52 的 `.ko`。

[桥接测试](../tests/denali-pen-bridge.c)编译实际头文件，模拟 HID、锁和工作队列；含分配/注册失败、过界、旧代失效、注册中复位和 100 次拆装。[用户态测试](../tests/denali-pen-iptsd.cpp)用合成 HID 和内存输出运行真实解析器、DFT、守护程序及手写笔事件生成；覆盖坐标、倾斜、悬停、笔压、过期组、侧键、橡皮、切换及抬起。两者在 Mac 通过 ASan/UBSan；单独撤回 runner 和 daemon 修改分别触发长度及重复触屏断言。**不是 100 次睡醒或物理输入测试。** `systemd-escape` 在本机核对了示例名；先前匿名内存文件不能验证规则，改为[规则包](../pkgs/denali-pen-rules.nix)中的普通文件。

12 月 16 日，硬件仓库 `92f32e5` 在本机原生 AArch64 跑完上面前三条：17 项求值全真，桥接测试通过，普通文件 `udevadm verify` 成功 1、失败 0，规则 SHA-256 `ec16e60fd16ae05847606f648505df849a944072ddceb10a6c5813f7295d48ed`。专用 iptsd 的 Meson/Ninja 构建和合成 DFT 可执行测试通过；该次生成的 AArch64 `bin/iptsd` SHA-256 `605165e43c76e1f0c652f8614bff4d4c84373a85765970126c184ad220bea2b7`。当时未执行第四条。

12 月 16 日晚 `047a572` 在本机接电串行完成第四条。Kbuild `W=1`、MODPOST、链接、strip、签名及 Zstd 安装均通过。匹配重建的 `7.4.0-rc4-Surface` 开发树（[配置和 ABI 比对](denali-kernel-config.md#gen-54-deployment-2026-12-16)）；`modinfo` 的 vermagic 为 `7.4.0-rc4-Surface SMP preempt mod_unload aarch64`，PKCS#7。该次候选 `mshw0485_touch.ko.zst` SHA-256 为 `ee666086e21bd28d1eb3ad844039765048bf0831c32998938fb5e8362a99efe7`，解压后为 `727a8b5165fa6774423050913cb8c9721367f2807b92086a074a759292038185`。按 Linux 模块签名尾部分出 DER 与原文，用 OpenSSL 3.5.9 CMS 对随附的 `.ko.cer` 离线验签成功（kmodigest、ECDSA/SHA-256）；不代表内核运行时信任该证书。Gen 54 仍是无笔的原生触控。未加载候选、安装规则、启动服务或验证实笔和功耗。

## 之后的独立试验与回退

仅在机主授权、首轮待机对照完成、回退代和救援入口已核对后，在消费端现有冷启动、A1、panelRecovery 上单独配置 `surface.devices.denali.touchscreen.native.pen.enable = true;`。通过正常锁、`sudo nixos-rebuild switch --flake .#surface` 和重启选择，不能热解绑触屏。回退只关此项并同样部署重启；必要时选择上一已知可用代。

1. 冷启动先查原生手指、OLED、磁吸键盘与触控板。`systemctl list-units 'denali-pen@*'` 只应有一个运行实例；`/dev/surface/denali/pen/` 仅本代别名。`/proc/bus/input/devices` 应有一个 G6 Touch、一个 `IPTSD Virtual Stylus 045E:0C83`，没有额外虚拟触屏。日志中的 `Touchscreen is disabled!` 指虚拟触屏，不是原生手指。
2. 用真实画笔应用逐项验悬停、四角、压力曲线、倾斜、按键、橡皮、同时手指与掌拒，独立检查方向和双屏映射。没有新增笔感知掌拒策略。Niri 映射、libwacom 识别、蓝牙快捷键和触觉不能从一个虚拟节点推定。
3. 另行确认后才做睡醒。核对旧代服务退出、新代唯一、无粘笔或重复事件、恢复失败计数、显示、手指、音频及待机能耗。不因桥接失败放宽握手或无限重试。空白盘首启、重复睡醒和长时功耗分开记。
