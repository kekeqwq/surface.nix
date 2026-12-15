# Denali：母板级 VBUS 源支路取证计划（裸口断电的前置证据）

状态：截至 2026-12-14，标准软件路径已逐项关闭：SPMI OTG 不归 AP 写
（`spmi-owner.M25nv1PE/`）；UCSI 1.2 无断电命令；`SET_CCOM`（0x08）被 ADSP
派发拒绝；`SET_PDR` 实机证伪——PPM 对非 PD 伙伴返回
`UCSI_ERROR_CONTRACT_NEGOTIATION_FAIL`（内核映射 `-EPROTO`），不换向、不撤电、
不发 `CONNECTOR_RESET`（`typec-prswap.90d9e625/`）；`CONNECTOR_RESET` 是重连不是
保持断电；xHCI 口级禁用是负对照（坞仍亮）；UEFI 源控只在启动期且被锁定；SAM 不拥有
Denali 的 USB-C；efivars 无 USB/电源策略变量；GLINK 除 ucsi 外无 USB 电源通道；
`ucsi-source-psy-*` 全只读。剩余能改变结论的证据只有**同版板的双口 VBUS 源支路、
开关 EN 及控制权映射**。本计划描述如何以最小侵入采集该证据；它本身不是实现。

## 目标与验收

- 在机主实机 X Elite OLED 板上（记录 PCB 丝印编号与日期），对两个 USB-C 母座分别确定：
  真正切换母座 5 V VBUS 的元件（负载开关或集成开关）、其 EN/ON 引脚、以及驱动 EN 的
  控制者（AP TLMM GPIO / PMIC GPIO / ADSP 侧信号）。
- 证据门槛：两口开关区域放大照片 + 万用表连通性测量（EN 引脚 ↔ 控制者引脚或测试点），
  同板、双口。商品照、零件编号、搜索摘要不计入（见板级资料复核）。
- 结论分支：
  - EN 由 AP 可访问且无其它驱动占用的 TLMM GPIO 驱动 → 存在软件断电路径：实现
    suspend 断电 + 挂起失败回滚 + 唤醒恢复，再走四项裸口验收。
  - EN 由 ADSP/PMIC 或不可控点驱动 → 无 AP 路径；选项只有母板级改线（机主决定）、
    厂商接口或接受现状。不猜 GPIO、不写 PMIC 寄存器。

## 采集步骤（机主执行；可选侵入，机器平时仍可日用）

1. 记录板号并拍双面板照。现有 `/tmp/denali-board-*-1750.jpg` 是 iFixit X Plus 样板的
   缩放标注图（`M1262480-006`），不是机主板，不能替代。
2. 定位两个母座；对每个母座旁的芯片区拍放大照读标记。参考（iFixit Chip ID 全文，
   2026-12-14 复核）：USB-C 母座在**主板 Side 2**（step 7–8 区：NX20P0407UK ×保护
   CC/SBU、MAX4983 USB2 DPDT、FPF2495CUCX、DG2723、NX3P1108UK、TPS22964C、
   AP22800HB-7）；SAM 为 NXP **MIMXRT633SFFOB**（Cortex-M33 + HiFi4 DSP），同在
   Side 2，邻 Winbond W25Q512NW 64 MB NOR（印证 SAM 反汇编用 LPC55S69 Cortex-M33
   布局做比较器的选择）；样板每个母座旁有 SMB2360 与 PS8830，另有一颗 SMB2361；
   NX20P0407 的 `SBUEN` 不关 CC、不切 VBUS；FPF2495C 类 5 V 负载开关是源侧候选
   （样板只标出一颗，未连到双口）。样板照为 X Plus 板，机主 X Elite 板仅作定位参考。
3. 每口找 VBUS 开关：从母座 VBUS 引脚沿铺铜/0 Ω 电阻追到开关 VOUT；记录元件标记与
   封装方向，按数据手册定位 EN/ON 引脚。FPF2495C 本地手册
   （`board-audit/denali-FPF2495C.pdf`）：**ON = C3**（active HIGH、GPIO 兼容，
   VIH≥1.15 V / VIL≤0.65 V）、ISET = C2（对地电阻设 0.05–2 A）、OCFLAGB = C1
   （开漏低有效）、VIN = A1/B1/A2、VOUT = A3/B3、GND = B2；WLCSP 1.21×1.21 mm，
   带反向电流阻断（RCB 典型 2 ms）、关断无输出放电。WLCSP 焊球极小：用显微镜＋沿
   ON 走线追到过孔/测试点/驱动者引脚再测连通性，不 lift 引脚。
4. 连通性测量：开关 EN 引脚 ↔ 候选控制者（TLMM 测试点 / PMIC / ADSP 侧过孔或测试点）；
   照片可见的过孔、测试点记录坐标。
5. 不通电 probing；不 lift 引脚、不断线；连通性不明即停并记录，不猜。

## ACPI DSDT GPIO 台账（12 月 14 日，新证据）

UEFI capsule 的 DSDT（`10000.DSDT.aml`，iasl 20260930 解码）给出 Windows 侧
的 GPIO 资源声明。控制器映射：**`\_SB.GIO0` = QCOM0C0C，_CRS 基址
`0x0F100000` = TLMM = Linux gpiochip9**；`\_SB.PM01` = QCOM0C2D（无 MMIO，
SPMI 基，引脚号非 TLMM 偏移）。

与 Linux 台账（TLMM 已消费：2,18,48,51,64,70,116,117,121,123,152,154,175,
176,186,188）交叉后的 **USB 相关 OutputOnly 且 Linux 未消费** 候选：

| 设备 | 引脚 (TLMM/chip9) | 声明 | 备注 |
|---|---|---|---|
| USB3 (QCOM0D08) | 6, 184 | Exclusive/PullUp/OutputOnly | xhci 控制器级输出 |
| USB4 (QCOM0D09) | 7 | Exclusive/PullUp/OutputOnly | xhci 控制器级输出 |
| UCS0 (QCOM0CA4) | 170 | Exclusive/PullUp/OutputOnly ×多 | 连接器设备输出，重复声明 |
| UCS0 | 176, 186, 188 | OutputOnly | **排除**：Linux 已作 reset/regulator 消费（驱动会破坏 retimer 轨） |
| UCS0 | 217, 218, 417 | PM01 OutputOnly | 次级候选，需先映射 PM01→Linux chip |
| UCS0 | 121, 123 | Shared/PullNone | 输入（orientation，与 Linux 一致，非候选） |

收据：`~/.local/state/denali-sleep/acpi-gpio-ledger/`（`gpio-descriptors.txt`
SHA `0448dcd0…56d9`、`DSDT.dsl` SHA `50ff2183…d28d2`）。注意解析器对
Shared 条目的 restrict 标签可能有窗口串扰，引脚/控制器归属以 .dsl 原文为准。

**gate-0 候选顺序（有固件声明依据，非按型号猜）**：chip9 line 170 → 6 →
184 → 7。每条仍须清醒态、单口、预接坞、有监督、自动恢复；坞失电即命中。
板级通断取证仍保留为确认层（ACPI 声明 ≠ 电气连通）。

## SAM 文本侧有界复核（12 月 14 日）

- `0x10097834` = 16 位→4 字节头打包器：bit15→byte2 bit0、bits3:0→byte3、
  bits14:4→半字@0。调用者（`0x1008bbc0` 起的循环）把 16 位条目列表逐个打包，
  头 byte2==1 时再用 `0x1009784a` 补字段并交给 `0x1008bc62` 发送——是 SAM 的
  消息转发/分发逻辑，不是电源开关面。
- `0xca9c` 字面量的值**不可读**：`sam-analysis.dis` 只含 .text 段，字面量池在
  数据段；要读需回到 SAM 原始 ELF（当前收据内没有）。
- 结论：SAM 文本侧未发现可改变 VBUS 结论的开关面；EN 仍是板级硬件问题，
  门槛不变（本文前半部分的通断取证）。

## 12 月 14 日：软件侧 GPIO 台账（只读，不改变本计划门槛）

运行内核 `CONFIG_GPIO_SYSFS=n` 且 `CONFIG_GPIO_CDEV_V1=n`（仅
`CONFIG_GPIO_CDEV=y`），故用 v2 chardev 的 `GPIO_V2_GET_LINEINFO_IOCTL`
（不占线、纯读）对 chip0–13 做台账（chip9 查 0–199，其余 0–63）：

- TLMM = **chip9**（of_node `pinctrl@f100000`），200 线全查。
- 被消费的 TLMM 线：2=gpio_keys、18/64/70/175/186/188=regulator-*、48/176=reset、
  51=interrupt、116=bt-enable、117=wlan-enable、121/123=orientation、152=PERST#、
  154=无标签输入（gpiolib.c:2666 `desc_set_label(desc, label ?: "?")` 所致）。
- **任何 chip 上都没有 usb/vbus/otg/typec 命名的消费者**：VBUS 开关 EN 不被
  任何 Linux gpiod 消费者请求，与“ADSP/SAM 管理”推断一致；台账排除“已有
  Linux 线可直接用”的捷径，同时给出 gate-0 的候选池（TLMM 未消费线）。
- 收据：Surface `~/.local/state/denali-sleep/gpio-ledger.6add35/`（ledger.txt、
  notes.txt、SHA256SUMS）；helper `scripts/denali-vbus-gpio-chardev.c`（v2）。

结论不变：EN 的确认仍只能来自板级通断取证（本计划主体）。

## 禁止事项

- 不把 SMB2360/SMB2361 当口控制器或 VBUS 开关（iFixit Chip ID 清单：二者为双电池
  充电 IC）；不把 SMB2360/PS8830/NX20P0407 当 VBUS 开关（数据通路/CC 保护/retimer）。
  `AP22653FDZ-7`、`TPS22964C`、`NX3P1108UK`、`AP22800HB-7` 等为低压轨负载开关，
  不当母座 VBUS 开关；VBUS 侧候选仅 `FPF2495CUCX` 一类过流保护负载开关。
- 2026-12-14 复核：仍无公开原理图/boardview（微软只发布服务指南，主板按整体
  替换件处理）；网络搜索与 iFixit Chip ID 全文复核（Side 2 母座区、SAM=
  MIMXRT633SFFOB）不改变本计划门槛。
- 不按型号猜 GPIO 或 PMIC 寄存器；不写任何未证实的使能。
- 不把外置夹具或 Windows 对照当前置条件（既有约束）。
- 不因取证改动睡眠基线或已部署配置。

## 拿到证据之后

- 下游实现设计（分支化、载体选择与验收门槛）见
  `denali-vbus-cutoff-implementation.md`；分支 A 载体为默认关闭的显式
  notifier 模块，regulator-fixed 路线已源核实排除。
- 取证与 gate-0 之后的逐步操作（首次启用构建、编译门槛验收、switch 后验证、
  电气门槛、回滚）见 `denali-vbus-enable-runbook.md`。

- EN 可达：先清醒单口有监督试验（预接无回供负载、已知恢复），再双口 `deep`：睡中实测
  源撤、两口各插关反向供电的手机（不充电、不唤醒）、实体键醒后不重插恢复供电与枚举、
  挂起失败回滚。按 `denali-battery-standby-next-round.md` 验收表执行。
- 不可达：记录结论，保留基线，不改动睡眠行为；断电需求转为母板级改线或厂商接口议题。

**12 月 14 日：板级 trace 升级为主确认手段。** gate-0 两轮实机（收据 `gate0-round1/2.20261214/`）已排除 TLMM chip9 {6,7,170,184} 作为 port0 VBUS EN（两方向驱动、坞灯长亮在位、20 s 保持均无反应）。ACPI DSDT 的 GpioIo 声明因此确认只是 pin 身份证据而非 VBUS 控制证据。板级任务改为：在 owner 自有 X Elite OLED 板上找到 USB-C 母座旁的 VBUS 开关（FPF2495C 类或同封装），trace 其 ON/C3 脚到实际驱动器件（PMIC GPIO / ADSP 引脚 / 其它），闭环"EN 归谁控"；该确认不阻塞 deep 睡中现状试验与 UEFI Setup 扫描。
