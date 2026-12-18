# Denali OLED 整机适配与验收路线（2026-12-18）

**最新：[Gen 55 外屏夜](#gen-55-外屏电池夜)实睡约 9 小时，电源键唤醒，BAT1 下降 16.510 Wh。没有 U 盘也有约 1.82 W 的整机耗电。下一步是同代裸机长测。**

范围：Surface Pro 11 **非 5G OLED**，X1E80100（SoC 555）、Adreno X1-85、SDC4195、UEFI `175.449.235`。本文区分本机实测、源码核对和其他机器的报告。机主在同一 Gen 52 boot 完成了带外设的电池夜和一次裸机短测。两轮之间未更换内核或唤醒策略。之后已依次切换到 [Gen 54](denali-kernel-config.md#gen-54-deployment-2026-12-16) 和 [Gen 55](denali-kernel-config.md#gen-55-deployment-the-adc-gen3-module-and-a-retention-fix-2026-12-17)，12 月 17 日机主在场时正常重启到 55，[八个 PMIC 温区均已可读](denali-kernel-config.md#gen-55-boot-verification)；未在实机启用 Iris、笔、参考时钟或新增 GMU 实验。

**12 月 17 日 Gen 55 清醒验收：** 机主确认触屏、键盘、触控板及扬声器正常。双屏指针返回内屏仍会闪，改成[软件光标](denali-oled-resume-candidate.md#cursor-crossing-while-awake)后机主复试未再闪烁。随后[清醒合盖对照](denali-oled-resume-candidate.md#awake-lid-controls-on-gen-55)中，机主确认双屏锁屏再开盖可稳定复现红闪。此时仍接电，挂起成功/失败 `0/0`；无需睡眠即可触发。这组清醒对照与随后离电夜分开。

**同晚，拔坞、接磁吸电源，单屏清醒操作。** [单屏合盖 DPMS 对照](denali-oled-resume-candidate.md#last-output-blanking-is-a-separate-requirement)保留逻辑输出，机主未见红闪。随后机主确认磁吸键盘反折时按键停用、手指触控正常，翻回和拆下再吸回都立即恢复。前后 `045E:09AE` 键盘、`09AF` 触控板的节点分类和数量相同，不代表期间从未重新枚举。G6 Touch 的 HEAT 和输出帧各从 1,671 增至 4,068，面板复位、协议和传输错误、恢复失败均为 0。系统与用户失败单元均为 0，挂起仍为 `0/0`。未读取键值或坐标；帧数覆盖整个取样间隔，不能细分反折阶段或证明反折时触控板也停用。

**拆装期间确有重新枚举。** 取前后快照夹住的 262.374 秒已有内核日志，限同 boot、kernel transport、LOG_KERN、`hid` 子系统、`+hid:` 设备与消息前缀一致的 `0019:045E` 四个型号，只取 `hid_connect()` 的版本公告。按 printk 时钟相对首条依次为 `09D3` +0、`09AE` +28.376、`09B0` +28.852、`09AF` +29.073 ms；前三者为 `hid-generic`，最后为 `hid-multitouch`。这是公告跨度，**不是**吸附到可输入的延迟。四个 `surface_hid` 的实际父链都经过 `00:00:01:0e:00`。rc4 的 `drivers/platform/surface/surface_aggregator_hub.c` 对 KIP 接入安排 250 ms 延迟工作，给设备和控制器准备时间；不是 Surface Book 的 BAS 2,500 ms。此次未对物理接入或首次按键打点，不由此调整延时。

**单屏媒体回归。** 同晚保持接电、无坞及深色热载配置，请机主试亮度键、视频全屏和窗口切换、暂停再播放。机主反馈亮度、视频、音量都正常。结束时仅内屏启用，2880×1920、120 Hz、2 倍缩放，DPMS On；Niri、PipeWire、WirePlumber、FullIO keeper 和 holder 均 active、重启数 0，挂起仍为 `0/0`。以目视和听感为准，不从首尾亮度读数推断中间变化，也不把日常播放当成硬件解码、PCM 重新开图、麦克风双工或睡醒首播证明。

**触屏手势（单屏、离电、清醒）。** 机主确认每天使用，双指缩放和左右边缘拖动正常。日用验收通过，不再安排手势复测。同期两次快照间隔约 62.17 s，HEAT 和输出帧均保持 4,614，累计上报触点保持 2,147，未新增错误或复位。该窗口没有采到手势增量，既不能据此证明同帧多点，也不据此判定触控故障。

## 顺序与完成条件

1. **先解决离电待机。** 当前能整夜留在 `deep`，但接着 DP-2 时，有无 U 盘的两次电池夜消耗都远超目标。同栈裸机短测已取得配对电量与驻留，仍缺边界短、可重复的裸机长测。不要把两口物理断电设为前置条件。
2. **把恢复质量纳入每次验收。** 一次睡醒既要核对系统和电量，也要验内屏、触控、键盘、声卡、网络、USB-C 和根盘。稳定启动、回退、救援和扬声器保护不能降级。
3. **按依赖补功能。** Iris 硬解和保留原生手指的笔通路各自独立试验；自动旋转和自动亮度须先解决传感器配置与休眠；相机单独做 CAMSS 项目。HDR、CDSP/NPU、TPM 不与这些实验捆绑。

每次只改变一个可回退项。硬件支持和诊断在 `surface.nix`，默认不改变普通启动；主机选择、桌面策略和输入锁在消费仓库 `flakes`。本机结果优先于其他系统的功能表。

## Gen 55 外屏电池夜

**2026-12-17 → 18，UTC+8。只接上口 DP-2、无 U 盘，仍耗掉 16.510 Wh，读表窗均值 1.824 W。** 因此这一级别的耗电不需要有 U 盘，也不需要发生 Linux 提前唤醒。不能由此把差额归给坞、显示头、VBUS、某个驱动或某路电源。与 Gen 52 的版本、电量起点、时长和附件不完全相同，不能相减算 U 盘功耗。

### 这次实际怎样入睡和醒来

- 机主在场确认接线并授权代发一次正常挂起。第一次 `systemctl` 的会话检查直接拒绝，返回 1，服务没有启动，只有两个预检样本。另存原件，**不是两个睡眠周期**。新采集在同代、锁屏、开盖、深色软件光标及合盖配置下重新核对会话、抑制项、双预检和日志就绪。没有绕过抑制项。
- 23:23:14.797 记录 logind 请求，SSH 超时。醒后在原件核实 `SuspendWithFlags(1)` 返回 0，记录到 PM entry 为 9.497 s。PID 1 只有一次挂起服务启动，任务完成于 PM exit 后 225 ms。**23:23:24.293 → 08:26:25.018** 只有一组 `deep` 边沿，同一 boot、启动与当前系统均 Gen 55，成功/失败 `0/0 → 1/0`。按 BOOTTIME 减 MONOTONIC，**实睡 32,578.053 s（9 h 02 min 58 s）**。IRQ 229 `pmic_pwrkey`，logind 短按消息收在 exit 前 214.938 ms，属于恢复侧，不能当入睡按键或物理按下的精确时刻。
- 五个快照均为四路外电与两路 UCSI 输入离线、两表放电、仅四个 USB 根 hub、上口 `port1` normal / source，eDP-1、DP-2 连接且启用，DP-1 断开。没有逐时记录接线、盖子、睡中输出或端口电流。电量阈值缓存 `0/0` 不代表固件已恢复默认值。

| 电量计（满充均为 46.680 Wh） | 静置起点 | 睡前读表 | 醒后首样 | +30 s | +60 s |
|---|---:|---:|---:|---:|---:|
| BAT1（Wh） | 37.390 | 37.190（79%） | 20.680（44%） | 20.570 | 20.480 |
| Qualcomm（Wh） | 37.811 | 37.344（80%） | 21.006（45%） | 21.006 | 20.539 |

睡前至首样两表分别下降 **16.510 / 16.338 Wh**，均值 **1.824 / 1.805 W**。两表差从 0.154 到 0.326 Wh；Qualcomm 跨 35 个整数百分点，每格 0.4668 Wh。没有上次带盘夜起始 8.744 Wh 的大分歧。BAT1 窗 32,590.467 s，含约 12.41 s 清醒；首读开始距 exit 约 86 ms，可能命中 SAM 缓存。其后一分钟再降 0.200 Wh，另列，不并入夜间耗电。

首样还可对照两表的 `power_now`：Gen 52 带盘夜 **+1.891 / −1.882 W**、裸机短测 **+0.149 / −0.148 W**，这次只带 DP-2 为 **+1.865 / −1.857 W**。本次两表首样电压均为 7.615 V，+30 s 读数已为 +10.684 / −11.404 W。三组都保留驱动原始符号；数值接近不是独立仪表校准，更不能把首样当作睡中读数。

以 0.30 W 为参照，本次实睡对应 **2.715 Wh**，实际读表损失约为其 **6.08 倍**。若把超出的 13.795 Wh 全算给清醒边界，需要这十几秒平均约 **4,000 W**，与相邻清醒段约 12.0、13.2、10.8 W 不相称。这是对解释的量级核对，不是扣除清醒开销后的睡眠功率，也不是裸机验收。

### 固件和恢复证据

APSS 末次闭合 32,578.044 s，比 OS 少 9.176 ms；累计比 OS 多 0.822 s，Count +44 **不等于唤醒 44 次**。按各状态闭合增量和同窗最大清醒时长限制睡中占比，分母为 OS 实睡，界限向外取整，不能相加：

| 状态和配对终点 | Count 增量 | 累计增量（s） | 占 OS 实睡 |
|---|---:|---:|---:|
| CXSD，首样 | 696,357 | 29,258.763 | 89.77%–89.82% |
| AOSD，首样 | 323,093 | 28,768.734 | 88.26%–88.31% |
| DDR，首样 | 696,744 | 29,890.063 | 91.71%–91.75% |
| ADSP，另配 +30 s | 697,583 | 30,454.655 | 93.35%–93.49% |

首样 ADSP 区间仍开放，保留通用回放唯一标记 `unpaired:adsp`，不拿补时值作差。上表 ADSP 来自 `denali-battery-edges.py` 独立闭合对，清醒上界 42.445 s。Gen 52 裸机短测 CXSD、AOSD、DDR 的下限比本轮上限分别高至少 1.32、1.32、0.36 个百分点（用未取整的数计算），ADSP 范围重叠。跨代短长窗只是线索；先做[同代裸机夜](#gen-55-裸机夜先核对再由机主启动)，不重跑高耗电外屏夜。

本轮 CXSD、AOSD、DDR 末次退出相对 APSS 分别为 **+0.228、+0.051、+1.020 ms**，方向与 Gen 52 带盘夜一致。但本轮 CXSD 末次进入早于 APSS 退出 85.895 ms，带盘夜仅早 0.600 ms。不要把末次退出接近当成整夜状态或唤醒源相同的依据。

- [主控与 USB](denali-usb-standby.md#gen-55-仅外屏的电池夜)：两条 HS-PHY 告警仍在，未见所选 USB 复位；外屏控制器的 runtime 时间只比较相邻清醒快照。[恢复时间线](denali-resume-timeline.md#gen-55-外屏夜复核)仍见 WLAN 比 NVMe 晚 416.012 ms，[Wi-Fi](denali-wifi-recovery.md#gen-55-外屏夜)约 +16.61 s 报连接。
- [显示与触控](denali-oled-resume-candidate.md#gen-55-dp-2-night)：exit 后 4.096 s 有解锁日志；从 entry 前 60 s 到 exit 后 90 s 未见合盖、开盖或内屏重建日志。不能据此判定是否闪红。醒后检查 ZFS ONLINE、NVMe 已绑定、四个键盘盖 HID 都在、59 个温区含 8 个可读 PMIC，延迟探测和失败单元均为零。FullIO keeper 在 exit 后 90 s 内有一对尝试和成功消息，不能代替听感、手指或键盘实测。

**复核边界。** `flakes` `e4370bb` 锁定 `surface.nix` `7773630`。拒绝与成功两份采集各六个私有文件分别核对 SHA-256；请求摘要匹配原始前两行（含换行），独立上下文的核对码、四个录制脚本及两轮预检基线均匹配。成功回执七行，随访至 +60 s。用同一锁定源码对原件运行 `denali-battery-cycle.py --replay`，与采集器结果一致；另运行 `denali-battery-edges.py`、`denali-apss-window.py` 及三份日志投影。**这是通用 `--dp2-only` 命令发起样本**，无入睡按键、无机主本机入口的内嵌核对记录。专用回放如期拒绝，不改写、不参加 `--compare`。

### 驻留时间和次数能解释多少耗电

**若 BAT1 的两次降幅准确，仅靠每秒驻留和每次计数消耗固定的能量，难以解释差距。** A 是 [Gen 52 裸机短测](#12-月-16-日晚裸机筛查)，B 是上述 Gen 55 上口 DP-2 夜。B 的实睡时长是 A 的 **13.735 倍**，BAT1 首对读数的下降量却是 **53.258 倍**（16.510 / 0.310 Wh）。这是总量之比，不是功率之比。两次的 boot、系统、满充量（48.530 / 46.680 Wh）均不同，还有不同的[限充历史](#充电阈值写入记录2026-12-17)，不是匹配 A/B。

| 状态 | A：新增次数 / 每秒次数 / 平均时长 ms | B：新增次数 / 每秒次数 / 平均时长 ms |
|---|---:|---:|
| CXSD | 25,097 / 10.278 / 88.922 | 696,357 / 21.367 / 42.017 |
| AOSD | 23,697 / 9.705 / 92.669 | 323,093 / 9.914 / 89.042 |
| DDR | 25,099 / 10.279 / 89.836 | 696,744 / 21.379 / 42.900 |
| ADSP | 25,868 / 10.465 / 88.172 | 697,583 / 21.385 / 43.657 |

每秒次数用各项 ΔCount 除以**对应的整段采样时间**，含清醒边界。前三项到首样（A / B 约 2,441.818 / 32,590.465 s），ADSP 两次首样均开放，另取睡前到 +30 s 的闭合对（2,471.821 / 32,620.498 s），核对 +60 s 不变。平均时长是闭合累计增量除以新增次数。CXSD、DDR 和 ADSP 的平均区间变短，AOSD 变化小。不能从中读出纯睡时的次数、固定周期、Linux 唤醒次数或事件来源。

**上界怎么算。** 令 S 是 OS 实睡秒数，某状态落在其中的秒数范围为 [l, h]（见[采样边界](#配对采集的共同条件)）。B 对 A 的各项比值上界分别取 `S_B/S_A`、状态内 `h_B/l_A`、状态外 `(S_B−l_B)/(S_A−h_A)`；另一组再加入各状态整对计数比。分母必须为正。取最大值 K：每项都有 `B_i ≤ K × A_i`，所以给每项任取一个两轮共用的非负系数（每秒或每次耗能），乘后相加仍满足该式。无需拟合，也不把重叠的驻留当成可累加的物理时间。APSS 只用于校验。

| 允许的模型项 | K 和决定项 | 用尽 A 的 0.310 Wh 后，B 模型上限 | 下降量准确时 B 清醒均值下限 | B 无清醒耗电时所需误差界 |
|---|---:|---:|---:|---:|
| 实睡及各状态内外时间 | 23.800，ADSP 状态外 | 7.378 Wh | 约 2,648 W | 约 0.368 Wh |
| 再加整对计数作为代理 | 27.760，DDR 次数 | 8.606 Wh | 约 2,292 W | 约 0.275 Wh |

后两列是**两种替代假设**。即使把 A 含约 70 s 清醒的损失全分给模型，仍差 `G = max(0, 16.510 − K × 0.310)` Wh。若两次下降量准确，B 最多 12.41415 s 清醒，至少需要约 `3600 × G / 12.41415` W；若改假设 B 无清醒耗电、每次下降量的绝对误差都不超过 e，则必须有 `16.510 − e ≤ K × (0.310 + e)`，即 `e ≥ G / (1 + K)`。这不是实测清醒功率或误差。0.275 Wh 已接近 A 的整个降幅；[Qualcomm 一格](#双表的台阶和功率读数)不是 BAT1 的误差界。

模型不覆盖联合状态、不同退出代价、只发生在睡中的部分计数、非线性或外设新增负载。例如两项边际计数差 `ΔCXSD − ΔAOSD` 从 1,400 到 373,264，比值 266.62；相减引入负系数，不受上界限制，也不能当成某种已识别的独占转换。**不能把 G 归给外屏或据此排除固件因素。**

**离线复核。** 从硬件仓库根目录运行[分析器](../scripts/denali-standby-scaling.py)，参数按角色而非时间顺序传入两份完整私有回执。先做通用回放，再校验拓扑、表计、时钟、固件历史与前后稳定性。A 保留长清醒边界及 Qualcomm 不降、至多一格两项标记，两轮均保留 `unpaired:adsp`，均无内嵌入睡按键。缺睡前计数的 Gen 52 带盘夜不能代替 B。结果仅为 `conditional_only`，不能替代[两晚裸机对照](#两晚独立对照)。

```bash
python3 -IB scripts/denali-standby-scaling.py "$bare_cycle" "$dp2_only_cycle"
```

`d26cda1` 的 `checks.aarch64-linux.denali-battery-cycle` 在 Surface 原生通过七组共 120 项（含 [11 项新测试](../tests/denali-standby-scaling.py)），不使用私有数据。另以 Mac 归档和 Surface 原件分别回放，输入 A、B 的 SHA-256 分别为 `49d3fb61b458b1bd6816dcce80e6decd360a969b2b55314b62511548fca6585f`、`fc2997bd5baec9d1d8eec948fa3d87e6e0c2e93def6e94f1bfa82fc7c539116b`，两端 JSON 逐字节相同（`f7a9a7480746cb80639dc44c3ed01efdfb379e478aa84f60052bc7a36c457116`）。

## 12 月 16 日晚裸机筛查

**机主反馈：本次唤醒未见闪红，一切正常。没有接外屏，不算闪红已修复。** 五次快照都是 eDP-1 连接且启用、DP-1/2 断开且禁用；没有覆盖 DP-2 dummy、双输出或外接显示器。不能从 `enabled`、触控就绪或一次肉眼观察推断其他拓扑的首帧正常。

同下文 Gen 52、同一 boot，采集器来自 `92f32e5`。机主手动短按，21:18:05.756 → 21:57:40.300（UTC+8）仅一组 `deep` 边沿，成功/失败 `1/0 → 2/0`，IRQ 232 `pmic_pwrkey`，**实睡 2,371.828 s（39 分 31.828 秒）**。两次预检均通过；五次均为四路外电和两个 UCSI sink 视图离线、两表放电、仅四个 USB 根 hub、无 Type-C 附件。醒后触控 `mode_enabled=1`、恢复失败 0，FullIO holder 于 21:57:40 启动，keeper 保持运行，NVMe Gen4 ×4，ZFS 池健康。未取得这次完整的音频事务日志，不把总体反馈拆成各项专项验收。[Wi-Fi](denali-wifi-recovery.md) 仍等到约 +16.4 s 才见 SME 尝试认证。

| 电量计（均满充 48.530 Wh） | 静置起点 | 睡前读表 | 醒后首样 | +30 s | +60 s |
|---|---:|---:|---:|---:|---:|
| BAT1，Wh | 41.450 | 41.250 | 40.940 | 40.860 | 40.780 |
| Qualcomm，Wh | 41.736 | 41.251 | 41.251 | 41.251 | 41.251 |

BAT1 睡前读表开始至 PM entry **67.215 s**，两个 PM 边沿之间还含 **2.716 s** 清醒时间，exit 至首样读表约 **83 ms**。两次 BAT1 读开始相隔 **2,441.841 s**，共下降 **0.310 Wh**，区间均值 **0.457 W**。它包含约 **70.013 s** 清醒，既不能当成纯睡功率，也不宜外推 8 h。前一清醒分钟下降 0.200 Wh（约 11.99 W），醒后两个 30 s 各降 0.080 Wh（约 9.60 W），不是缺失的那段清醒耗电。

复核原 boot 的 journal MONOTONIC：这 67.215 s 中，约 **57.627 s** 在 logind 记录短按之前；短按到 PM entry 另有 **9.588 s**，其中 PID 1 开始启动挂起服务至 PM entry 为 **9.323 s**（带坞夜为 9.120 s）。不能把 67 s 都算作系统挂起延迟。FullIO 关闭和 WSA 已空闲两行在入口前 28 ms 同时送到日志，不能据此划分各自耗时，更不能取消保护或自然空闲等待。

**12 月 17 日修正日志来源。** 先前跟随命令带 `journalctl -k`，即使正则包含短按也会漏掉 logind。新命令按同一 boot 选择内核记录，或 `systemd-logind.service` 的原生 journal 记录且 `MESSAGE_ID=b72ea4a2881545a0b50e200e55b9b071`，再验证来源和消息。用 Gen 52 上一轮 PM exit 的游标做**一次性历史读取**，旧筛选只得两条，新筛选依次得到短按、deep entry、唤醒短按、exit。第二次短按不是入睡请求。两条内核边沿和原始回执精确匹配，内存回放得到 `before_to_press_s=57.626807`、`press_to_entry_s=9.588273`；两表窗口、标记和边界分析不变。没有改写旧回执，没有重新布防或睡眠。

新回执按实际记录拆分；缺入睡短按时只报 `before_to_entry_s`。超过 60 s 的按键等待、5–15 s 以外的系统转换分别标记 `power_key_operator_delay_over_60s` 和 `press_to_entry_unexpected`。这些是筛查提示，并不从读表区间扣减时间或电量。

- **什么样的清醒耗电才可能达标？** 暂假定 BAT1 差值准确。若实睡 S 秒均值不高于 P 瓦，清醒部分就至少要消耗 `max(0, ΔWh − P × S / 3600)`。取从睡前开始读到醒后读完的最大清醒秒数作分母，0.30 / 0.20 W 两档分别至少需要约 **0.112 / 0.178 Wh**，即清醒均值约 **5.78 / 9.16 W**。这两种情况都不能靠邻近样本排除，也不能据此认定达标。这个计算不涵盖固件缓存或校准误差。
- 首样 BAT1 `power_now` 为 **0.149 W**，带 DP-2 和 U 盘那晚为 **1.891 W**。两次窗口长度、起点表差、拓扑都不同，不能把两数的差归给扩展坞。[BAT1](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c#L591-L633) 读取 BST `present_rate`，[Qualcomm](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c#L1322-L1347) 取状态回复 `rate`，两者各乘 1000，不是区间积分。裸机 Qualcomm 首样和两次随访一直是 −0.148 W、8.285 V，BAT1 后两次已到 8.199 / 9.096 W、8.086 / 8.115 V。Qualcomm 一格 0.4853 Wh 在本窗相当于约 0.715 W；持平不代表零耗电。

### 按键到 deep：两次都能看到约 5 秒和 3.5–3.7 秒的准备阶段

只读重放 Gen 52 两份回执对应的 journal。每列相对本次 PM entry，单位秒；只用 `__MONOTONIC_TIMESTAMP`，负数表示在进入前，缺短按就留空。不是纯硬件时间。

| 记录 | 带 DP-2 和 U 盘夜测 | 裸机短测 |
|---|---:|---:|
| logind 入睡短按 | 未见 | −9.588273 |
| PID 1 开始启动 systemd-suspend | −9.119891 | −9.322733 |
| 用户管理器确认 holder 停止 | −8.886227 | −9.077744 |
| WSA TX0–TX3 时钟关闭读回 | −3.876962 | −4.072956 |
| GRAPH_CLOSE ACK | −3.835767 | −4.043952 |
| CLOSE 和 UNMAP 后释放 render ring / GainStep 页 | −3.835180 | −4.043322 |
| SoundWire 确认帧发生器已停（iface gate 前） | −0.280263 | −0.322965 |
| helper 同批报告 PCM closed、WSA suspended | −0.031024 | −0.027927 |

复核时先按原 boot、睡前快照到 PM exit 的范围精确比对两条内核 PM 记录。PID 1 的 `UNIT=systemd-suspend.service` 启动记录与 helper 的 `_SYSTEMD_INVOCATION_ID` 配对；用户管理器另查 `USER_UNIT=fullio-graph-holder.service` 的 `JOB_TYPE=stop JOB_RESULT=done`。内核限 `_TRANSPORT=kernel SYSLOG_FACILITY=0`，按 [TX 关闭](../pkgs/patches/fullio/wsa-speaker-protection.patch)、[图释放](../pkgs/patches/fullio/audioreach-fullio.patch)和[帧停读回](../pkgs/patches/fullio/soundwire-transport.patch)的固定成功消息取值。另用 printk 自身时间相减，释放至帧停为 **3.555 / 3.723 s**；不跨时钟相减。两轮 clock-stop 命令返回均为 0，裸机当时帧仍开，随后第二次读才确认停帧，不能用 ACK 代替读回。

- holder 停止至 TX 关闭读回约 **5.009 / 5.005 s**。本机 WirePlumber 0.5.21 的 `scripts/node/suspend-node.lua` 对空闲节点默认等 5 s 再发 Suspend；清醒检查 card 0/device 0 播放节点无 `session.suspend-timeout-seconds` 覆盖。与首段相符，不是当时计时器实测。ASoC 两条 Playback 的 `pmdown_time=5000` 也不能直接相加，[内核会按 link 和组件判断是否忽略](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/sound/soc/soc-pcm.c#L391-L405)。
- 图释放到帧停的 journal 间隔约 **3.555 / 3.720 s**。运行系统的 SoundWire 控制器、master 和两颗 amplifier 的 `autosuspend_delay_ms` 都为 3000，WSA macro 只有 100。rc4 [runtime PM 定时器](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/base/power/runtime.c#L623-L639)以各设备的 last_busy 为基准，可加 25% 宽限；不是四段串行 3 s，也没读到各自的 last_busy。
- [部署的 helper](../scripts/denali-fullio-suspend.py)在首轮流检查、PCM 已关、WSA 首次观察到 suspended 后分别借 runuser 查流。裸机三次会话开始分别在 −9.150、−3.810、−0.101 s；后两次给出检查顺序，不是 PCM 和 WSA 状态改变的精确时间。Gen 52 / 55 用同一 drop-in 和脚本（SHA-256 `51482de9fe9ab5c8ae932f3d35292fc37a7990484cb33b29ae63b748a95a85d9`）。

这是入睡前的一次性清醒开销，**不是**探测时 APM 超时、运行中端点 `EAGAIN` 或睡中持续耗电的解释。保留 PCM 关闭、自然空闲和二次校验，不为缩短时间强制停钟或改系统音频空闲策略。

### 配对驻留：本次不是没有进低功耗状态

APSS 末次闭合 **2,371.819 s**，比 OS 少约 **9.2 ms**；累计却多约 **0.419 s**，Count +111，不是 Linux 醒了 111 次。下表按 `sleep_overlap_s` 和 OS 实睡算界，百分比向外取整；不是后文旧夜的 APSS 区间算法。状态之间可能重叠，不能相加。

| 计数器及配对终点 | Count 增量 | 累计增量（s） | 清醒上限（约 s） | 占 OS 实睡 |
|---|---:|---:|---:|---:|
| CXSD，首样 | 25,097 | 2,231.679 | 69.990 | 91.14%–94.10% |
| AOSD，首样 | 23,697 | 2,195.971 | 69.990 | 89.63%–92.59% |
| DDR，首样 | 25,099 | 2,254.803 | 69.990 | 92.11%–95.07% |
| ADSP，**另配 +30 s** | 25,868 | 2,280.827 | 99.993 | 91.94%–96.17% |

- CXSD、AOSD、DDR 末次退出分别**早于** APSS 退出 8.484、9.742、7.744 ms。这次也是电源键唤醒，和带外设那晚的方向相反，不能用几个末次退出时刻识别唤醒源。
- 原始首样 ADSP 的进入戳晚于退出戳，[驱动会临时补时](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/soc/qcom/qcom_stats.c#L93-L106)，仍标 `unpaired:adsp`，不计算这对的比率。睡前和 +30 s 两端闭合，+60 s 四字段与 +30 s 相同，APSS 未再变化。**独立**用睡前到 +30 s 的 43,791,870,584 ticks 和该对的完整清醒上限重算，实睡内 2,180.83–2,280.83 s（向外取整）。没有用开放读数作差，没有延长电池计量窗口。
- 主观察和回放成功；附加的 `denali-apss-window.py` 因 `long_awake_boundary` 返回 2，保留拒绝结果。以下[离线边界分析](../scripts/denali-battery-edges.py)仅重放完整的配对回执，保留原标记；首样开放之后的 ADSP 补充窗口只在计数、时钟、退出顺序、+30/+60 s 一致性均通过时显示。无须再挂起或读取硬件。

```sh
python3 -IB scripts/denali-battery-cycle.py --replay cycle.jsonl
python3 -IB scripts/denali-battery-edges.py cycle.jsonl
# 仅用于前一轮是同 boot 首次挂起的旧回执，且保留了中间的固件补读：
python3 -IB scripts/denali-battery-edges.py cycle.jsonl --compare-first receipt.jsonl review/counters.txt
```

### 和前一晚相比，哪些驻留差异能确定？

**两次都以各自 OS 实睡为分母。** 前一晚缺睡前基线，不补造。核对同一 boot、内核、系统闭包和 PM 计数；前一晚随访至本次预检间双时钟未见新增睡眠。下午补读的五组计数器各四个字段，和本次两次预检逐项一致。假设计时基准正确、累计量完整且未清零，即使把下午补读的全部累计都算给前一晚，旧夜占比也不超过 `min(1, 累计秒数 / 35,660.875)`。只与本次已扣除最大清醒影响的**下限**比较，不拿旧 APSS 比率和新 OS 比率相减。

| 状态 | 带 DP-2 和 U 盘夜测上限 | 裸机短测下限 | 可以确认的差异（百分点） |
|---|---:|---:|---:|
| CXSD | 89.89% | 91.14% | 至少 +1.25 |
| AOSD | 88.39% | 89.63% | 至少 +1.25 |
| DDR | 91.80% | 92.11% | 至少 +0.31 |
| ADSP | 93.61% | 91.94% | 范围重叠，方向不明 |

界限向外取整，差值用未取整的数相减后向下取整。三项下限高于旧上限，说明本次短测在这三种状态的占比更高；**不是**已量出省电瓦数，也不证明拔坞是原因。两轮时长、外设组和电量起点不同。`--compare-first` 先执行原始旧档验证；中间换过系统、额外睡过、补读与两次预检计数器不一致就拒绝比较。

## 12 月 15–16 日电池夜（UTC+8）

`surface.nix` `76d3950`，消费端 `8cc0971`。普通部署日志返回 0，`current`、`booted`、Gen 52 和睡前/醒后记录指向同一个系统。日用 `7.4.0-rc4-Surface` 已包含 GMU 绑定和 ACWake 对照代码，不能只按 release 后缀识别。实机 `adreno_gmu` 绑定，GCC/GPUCC 的 `state_synced` 都是 1，`denali_deep_ac_wake_compare=Y`，WSA 自然空闲等待生效，触屏走 OFF/冷初始化。与 12 月 8–9 日的 `-Surface-ACWake` 不同。

| 检查 | 观测 | 判定 |
|---|---|---|
| 连续性 | 22:12:53.262 进入 `deep`；08:07:16.995 退出。同 boot，成功 0→1、失败 0→0，下午仍是 1/0。IRQ 232 对应 `pmic_pwrkey`，logind 同时报短按 | 本次通过；未见半夜恢复再睡。IRQ 号码不能跨 boot 固定 |
| 实睡 | `ΔCLOCK_BOOTTIME − ΔCLOCK_MONOTONIC` = 35,660.875 s（9:54:20.875）。APSS 末次退出减进入，按 19.2 MHz 为 35,660.864 s | 相差约 11 ms，不把 journal 跨度或整段读表时间当实睡 |
| 电源与拓扑 | 睡前、醒后首样和 +30 s：ADP1、Qualcomm AC/USB/WLS 均离线，两表均放电。DP-2 和 eDP-1 均 `connected`，USB 除四个根集线器外有 `3-1 0781:557d` | 是离电样本，**不是裸机样本**。夜间只记连接状态；下午 DP-2 enabled、eDP disabled、SanDisk active 不证明睡中状态或耗电 |
| 固件驻留 | 下午同 boot 补读 CXSD/AOSD/DDR 累计 32,054.097 / 31,518.033 / 32,735.337 s；三者末次退出时间与 APSS 末次退出时间相差 0.225 / 0.051 / 1.024 ms | 与恢复边沿吻合；缺睡前计数，不能报告精确驻留率或唤醒频率。可约束 APSS 区间内的占用量，见下文 |
| 恢复 | 睡前 `GRAPH_CLOSE`、UNMAP ACK、SoundWire 停钟、WSA suspended；回来触控初始化成功，FullIO 静音回读及 SP/SPVI 校验通过，08:07:19 GainStep 和 unmute 均 ACK。稍后 `mode_enabled=1`、恢复失败 0，keeper、holder、PipeWire、WirePlumber、Sunshine active，Wi-Fi up，ZFS 池健康 | 软件链路有证据；未实测当次手指、可听播放、独立录音、蓝牙重连、屏幕首帧或首次可用联网；[同 boot 补读](denali-wifi-recovery.md) NM `LastScan` +16.366 s、SME 尝试认证 +16.387 s、最近关联 +16.624 s、supplicant CONNECTED +16.686 s、当前 IPv4 创建约 +18.90 s |

### 恢复瞬间能确认什么

[11 次恢复日志与三次旧回调](denali-resume-timeline.md)把 WLAN 挂起时的 L2 超时、两个主控的串行重训、无线端点和触控恢复分开。PCIe 链路日志相差约 416 ms，不是睡中功耗或已能省下的时间。

以同一份 `qcom_stats` 的 APSS 末次退出为 0，直接相减整数 tick 后按 19.2 MHz 换算。Gen 52 的 CXSD 最后区间为 **−0.600 至 +0.225 ms**，AOSD **−0.370 至 +0.051 ms**，DDR **−0.798 至 +1.024 ms**。三者的最后一次进入都在这次 APSS 长区间之内，且都跨过其退出边沿。这比只看本次开机的累计值多确认了一点：**这晚并非从未进入这三种状态**。不能由最后几百微秒推算整晚深度或耗电。ADSP 末次进入已在 +2,719 ms 之后，不能把它当作唤醒时的区间。

重新校验两次 12 月 10 日短测和六次 GMU 试验的原始配对文件与各自 SHA-256。两次分钟级 PMIC 按键对照的 CXSD / AOSD / DDR 末次退出相对 APSS 分别是 **+0.228 / +0.052 / +1.022 ms** 和 **+0.228 / +0.052 / +1.020 ms**；两次 USB PHY 抢先返回则为 **−0.193 / −1.457 / +0.532 ms** 和 **−0.189 / −1.455 / +0.537 ms**。不是通用唤醒指纹；源头仍需独立的 IRQ、日志和机主操作证据。12 月 10 日裸机末次 ADSP 读数是开放区间，未作已闭合驻留处理。

### 缺睡前计数时，能排除哪些解释

**这是对 APSS 末次闭合区间的条件推算，不是补造睡前值。** 同 boot 的下午快照仍为 1/0。APSS 末次进入距硬件计数零点 **4,430.232 s**，末次闭合长 35,660.864 s，与 OS 实睡相差约 −11 ms，其余 APSS 历史累计仅 4.778 s。即使把进入前的 4,430 s 全部算给某个状态，其累计值也有很大一部分只能落在这段 APSS 区间里。反过来，各自的累计量也容不下整段时间。

| 状态 | APSS 区间内占用秒数（向外取整） | 占该区间（向外取整） | 至少不在该状态的时间 |
|---|---:|---:|---:|
| CXSD | 27,623–32,055 | 77.46%–89.89% | 3,606 s |
| AOSD | 27,087–31,519 | 75.95%–88.39% | 4,142 s |
| DDR | 28,305–32,736 | 79.37%–91.80% | 2,925 s |
| ADSP | 28,947–33,381 | 81.17%–93.61% | 2,280 s |

前提是各项共用 19.2 MHz 计数坐标、从零点起没有跨代残留或重置、同一状态区间不互相重叠、累计量包含已结束区间且末次读数完整。**不同状态可以重叠，缺口不能相加。** 不假设每个状态都严格嵌在 APSS 内；ADSP 的末次区间在 APSS 之后，之前也可能有醒后的活动。若只相信累计量覆盖了这次 APSS 内的全部占用而不相信共同起点，仍可用累计量作上限，不能沿用表中下限。不能把空档解释为 Linux 提前唤醒，也没有由此测到任一器件的瓦数。

[离线算法](../scripts/denali-apss-window.py)：取 APSS 为 `[a,b)`，目标状态最后闭合区间为 `[c,d)`，二者交集长度为 L。扣除末次完整时长 `d−c` 后的累计为 R，剩余区间只能在 `[p,c)` 内：缺睡前数据时 p 为计数零点；有已核验的配对时 p 为旧退出，R 还要扣除旧累计。令 `[p,c)` 在 APSS 内外分别有 I、O 个 tick，则占用介于 **L + max(0, R−O)** 和 **L + min(I,R)**。先用整数计算，最后再换单位。不使用下午墙钟猜睡醒分界，也不把下午之前的全部清醒时间都当成可能的误差。

```sh
# 离线，无须 sudo。新采集器完整回执用第一条。第二条仅复核旧首轮格式。
python3 -IB scripts/denali-apss-window.py cycle.jsonl
python3 -IB scripts/denali-apss-window.py receipt.jsonl --late review/counters.txt
python3 -IB tests/denali-apss-window.py
```

新回执仍优先用下面的配对 `sleep_overlap_s`（OS 实睡，含每项采样时钟约束）。此处的 `apss_fraction` 只针对硬件 APSS 末次区间，不能相互替代。旧档只接受首次挂起的五条记录，晚读文件首两行是日期与内核 release，随后是 `/proc/sys/kernel/random/boot_id`、`/proc/uptime`、`/sys/power/suspend_stats/{success,fail}` 等的 `路径:值` 和 `--- /sys/kernel/debug/qcom_stats/模式 ---` 下的原始四字段。须先核对私有归档摘要。错 boot、多一次睡眠、无唯一匹配长 APSS 均拒绝；空计数、开放区间或不自洽的状态不填零。

[合成测试](../tests/denali-apss-window.py)枚举九个 tick 的 511 种非空历史 × 45 种 APSS 窗口，共 22,995 个组合；真实交集均同时在无配对和配对界内。另以八组旧配对回执的原始计数直接核对数学函数：32 个模式中 25 个可比较且配对区间被无配对区间包含，6 个全零、1 个开放，后两类不出界限。三组不足一分钟的只检验算术，不用作实睡匹配。以上不验证固件的物理语义。

### 为什么报告 2.00 W 而不是精确睡眠功率

第一对快照 22:12:43.274 → 08:07:17.074，时间差 35,673.799 s，包含清醒边界 12.925 s（首样时间戳在内核 exit 后约 78 ms）。两表的 `energy_full` 在这对快照中均为 48.580 Wh。用同一表的 `Δenergy_now / 10⁶` 算 Wh，再除以采样相隔小时数，不用瞬时 `power_now`。+30 s 的读数只检查表计滞后。

| 同一电池的读数 | 睡前 | 首次返回 | 下降 | 区间均值 | +30 s |
|---|---:|---:|---:|---:|---:|
| SAM/BAT1（日用口径） | 38.864 Wh / 80% | 19.050 Wh / 39% | 19.814 Wh | 2.000 W | 18.950 Wh |
| qcom-battmgr-bat | 47.608 Wh / 97% | 19.432 Wh / 40% | 28.176 Wh | 2.843 W | 19.432 Wh |

- BAT1 掉 **41 个显示百分点**，按能量为满充的 **40.79%**。线性折算 8 h **16.00 Wh / 32.93%**，约为首档预算的 6.7 倍。两种口径都否定当前组合达标；不能精确量化物理瓦数，更不能把两者相加、平均或交叉拼接。
- 两表睡前已差 **8.744 Wh**，醒后只差 **0.382 Wh**。耗电估计相差的 8.362 Wh 来自这个差值的变化，并非另一块电池。rc4 的 [SAM 驱动](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c) 从 BST 取余量，BIX 取满充；[Qualcomm 驱动](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c) 从固件状态取容量，两路都把 mWh 转成 µWh。47.608 / 48.580 = 97.999%，整数截断解释 97% 显示，**不解释 8.744 Wh**。不能因此推定存在 80% 充电上限或指定哪一表绝对准确。
- [历史窗口](denali-battery-standby-next-round.md#电池实耗对照先分清拓扑和计量窗口)：11 月 30 日长测约 2.448 W；12 月 8–9 日约 2.60 W，睡前两表亦相差 10.684 Wh；旧栈无外设 30 分 49 秒约 0.43 W。时长、起始电量、外设及内核不同，不能宣称本轮已省 0.6 W，或把差额归给扩展坞。

### 电量计分辨率：先按原始能量复核

重新验过四组机内回执的哈希：12 月 8 日 S2 首尾、12 月 10 日两组短测（含较早的 USB Key 拔出样本与后续裸机）、12 月 15–16 日夜测。对有配对满充量的 **14 个时点**，分别用每表自己的满充量 `F` 和余量 `E` 算 `k = round(100 × E / F)`，检查 `|E − k × F / 100| ≤ 0.5 mWh`（原始字段为整数 mWh）。包括醒后复读，不是 14 个独立睡眠周期。

- Qualcomm **14/14** 匹配（7 种不同的满充量/余量组合，最大残差 0.4 mWh），BAT1 **2/14** 匹配（两次恰好 80%）。这支持在这些样本中把 Qualcomm 当作粗粒度参照，不证明固件内部精度或哪个表更准。两驱动的显示百分比都是整数除法。Gen 52 的 47.608 Wh 距满充量的 98% 只差 −0.4 mWh，显示仍为 97%；不要改写显示或用最近整数百分比替代能量。
- 12 月 10 日裸机首对 Qualcomm 41.856→41.375 Wh，满充量 48.110 Wh，约一个百分点；一格在 1,862.32 s 读表窗相当于 **0.930 W**。不能据此声称能分辨 0.30 与 0.20 W，更不能用这一格纠正 BAT1 的 0.220 Wh 下降。Gen 52 满充量 48.580 Wh 时，一格在 8 h 也相当于 0.0607 W。两表睡前的 8.744 Wh 差距远超一格，原因仍不明。
- [SAM 驱动](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c#L209-L278)在本机的读缓存是 1,000 ms，恢复时主动重读 BIX/BST；[X1E 的 Qualcomm 路径](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c#L473-L536)对各属性请求状态，仍不保证固件这时更新读数。两个 sysfs 文件不是同时采样的精密电表。

### 读表有多新？（2026-12-17）

Gen 52 裸机回执的五次 BAT1 `energy_now` 调用依次耗时 **3.504 / 3.476 / 0.093 / 3.508 / 0.128 ms**。第三次虽在 PM exit 后约 83 ms 开读，**不能当作固件在那一刻新采的样本**。

- rc4 [SAM 状态缓存](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c#L209-L264)：`spwr_battery_get_property()` 在锁内以 `cached=true` 查 BST。若尚在有效期内就复用；过期且电池在位则读 STA、BST，成功后以 jiffies 记时间。满充量来自 BIX，不保证每次读取都刷新。Gen 52 此次检查 `/sys/module/surface_battery/parameters/cache_time` 为默认 **1000 ms**，`CONFIG_HZ=1000`；旧回执没有记这个参数。
- [正常系统恢复回调](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c#L811-L815)走 `spwr_battery_recheck_full()`，在位时重读 STA、BIX、BST 并更新时间戳。正常调用发生在 [dpm_resume_end 阶段，早于打印 exit](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/kernel/power/suspend.c#L538-L650)。所以快速返回可以是在用**恢复时**重读的值，不等于睡前旧值。两轮 PM 边沿之间的内核日志都没匹配到电池设备或恢复失败提示，没记录逐次请求，不能凭时延判定命中或回调成功。
- X1E 用 [Qualcomm 的 SC8280XP 更新路径](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c#L473-L531)。`info.valid` 省略的是信息请求；即使有效，正常读属性仍会发状态请求。返回相同也不能推定没有请求、固件刷新过或耗电为零。多项属性是分次读取，不是原子快照。裸机睡前同为满充 **48.530 Wh**，BAT1 **41.250 Wh / 84%**，Qualcomm **41.251 Wh / 85%**，恰在 85% 的 **41.2505 Wh** 两侧，整数截断就能造成显示差一档，实差仅 **1 mWh**。
- 下述清醒时间约束的是**读调用**，不覆盖此前 Linux 缓存、固件采样延迟或校准误差。不以缓存期限平移读表窗，不改参数、不额外轮询。新回执记录 `policy.bat1_cache_ms`；Gen 55 核对要求实读 1000，和限充缓存是两件事。

### 双表的台阶和功率读数

12 月 18 日用原件 SHA-256 复核上面 14 个时点，另加 [ACWake 电池夜](denali-long-sleep-plan.md#l-p-首个-acwake-电池夜2026-12-0809)首尾 2 点、Gen 52 裸机和 Gen 55 外屏各 5 点、Gen 55 被拒请求的 2 个清醒预检。共 **28 对读数**，包含复读，不是 28 次挂起。每对的两路满充量相同。

- 用整数 mWh 计算：就各表自己的余量 E 和满充量 F，取最近整数百分点 `k = floor((100E + F/2)/F)`。Qualcomm **28/28**（16 种 E、F 组合）符合 `E = floor((kF + 50)/100)`；BAT1 仅 **3/28** 距整数百分点不超过 0.5 mWh，但 **26/28** 恰是 10 mWh 的倍数。两个例外恰是旧测的精确 80% 起点 38.648、38.864 Wh。不是 10 mWh 的精度保证，也不是限充证据。
- 两路的显示百分比在这些时点都等于各自的 `floor(100E/F)`。例如外屏夜 +60 s，Qualcomm 20.539 Wh 是 46.680 Wh 的 44% 舍入到 mWh，显示却为 43%。**不能由 BAT1 推算另一表。** Gen 52 裸机和 Gen 55 外屏回执 10/10 的 Qualcomm k 恰等于 BAT1 的 `ceil(100E/F)`，但全组只有 21/28。Gen 55 同晚被拒请求的预检就是反例：BAT1 38.020 → 37.820 Wh，向上取整均为 82%，Qualcomm 保持 38.744 Wh（k=83）。两表差 0.724 → 0.924 Wh，仍未超过 2% 准入线 0.9336 Wh。准入不等于校准。
- 全部 28 对 `power_now` 都是 BAT1 正、Qualcomm 负。rc4 [sysfs](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/power_supply_sysfs.c#L366-L442) 逐属性经 [power_supply 核心](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/power_supply_core.c#L1389-L1428)取值，数值按有符号整数输出。[SAM](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/surface_battery.c#L543-L635) 的 mW 路径直接放大 BST 的 `present_rate`，放电由状态位另报；[X1E](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c#L1322-L1377) 将 GLINK 回包的 `rate × 1000` 存进 `int power_now`，也另解状态位。两驱动都没按放电状态自行反号，余量也不是由 Linux 积分这些瞬时值算出。
- [采集器](../scripts/denali-battery-cycle.py)先分别计时读取两表 `energy_now`，读固件和输入后才逐项读状态、百分比、满充量、电压和功率。Gen 52 裸机首样、+30、+60 s，Qualcomm 三次同为 **41.251 Wh / 8.285 V / −0.148 W**，BAT1 从 40.940 降至 40.780 Wh，功率从 +0.149 到 +9.096 W；Gen 55 外屏首样到 +30 s，Qualcomm 余量不动，电压和功率却从 7.615 V / −1.857 W 变为 7.430 V / −11.404 W。既有多字段重复，也有只见电量平台的情况。不能反推固件刷新周期，更不能用首样功率乘以实睡时长。反过来，[12 月 8 日的清醒拔电记录](denali-long-sleep-plan.md#s2-电池短测2026-12-08)中，18 个两路 AC 离线样本跨约 85.5 s，BAT1 一直报 38.648 Wh，功率却从 5.663 升至 17.906 W。该档缺逐点满充量，不进上述 28 对。

### 充电阈值写入记录（2026-12-17）

12 月 16 日下午同一内核、外电在线，两表都报告 48.400/48.400 Wh，阈值缓存为 `0/0`。X1E 读取属性时虽会请求电池状态，阈值字段却来自驱动缓存；探测初始化调用在本机缺少 `charge_limit_*` NVMEM 引用时不能给出固件设定。[rc4 的两个 setter](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/power/supply/qcom_battmgr.c#L662-L758)即使传输失败也返回 0。[上游错误传播修复](denali-kernel-config.md#four-queued-qcom_battmgr-fixes-checked-on-rc4-2026-12-17)只通过了编译和对照，未部署，也不提供禁用或回读。

12 月 17 日我在没有验证可逆性的情况下写了阈值。缓存依次为 `0/0 → 75/80 → 50/55 → 50/100 → 95/100`。写 end=0 被钳制为 55，**不能关闭**；两个 setter 发出的请求均为 `enable=1`。最终请求为充至 100%、迟滞 5 个百分点，**不等于已恢复原策略**。接电且显示满电不能证明实际启停点。后续电池测量注明[这一历史](../TODO.md#charge-limit-probe-2026-12-17)，不再写入或安装策略。

**20:21（UTC+8）正常重启，Gen 52 → 55。** 重启前缓存 `95/100`，重启后两次只读均为 `0/0`。磁吸接电，重启后 ADP1 和 Qualcomm AC 在线，USB 与无线充电输入离线。BAT1 前后均为 46.680 Wh、100%，状态由重启前 Full 到首次核对 Discharging、复核 Full；Qualcomm 均为 46.213 Wh、98%、Not charging。两表满充量此时均为 46.680 Wh。**这只确认驱动缓存归零，不确认固件已撤销限充。** 仅在自然使用中跟进实际启停，不强制放电。

[Arch 社区的 75–80%](https://github.com/turbineBMW/surface-pro-11-linux/blob/15e590c3c3298dd75a0b79256efa815c15dc0897/rootfs/usr/local/share/doc/sp11-charge-limit/README.md)是主动设置的策略，其[配套补丁](https://github.com/turbineBMW/surface-pro-11-linux/blob/15e590c3c3298dd75a0b79256efa815c15dc0897/kernel/sp11-charge-limit-reliability.patch)修复错误传播、加锁并在服务恢复时重设，不能解释本机是否限充。

## 下一次怎样取得能做决策的样本

只在机主确认并保存工作后做。保留现有实体键策略，不改 RTC、唤醒源、充电阈值或音频保护，不设定时唤醒，不在睡中轮询。

1. **清醒预检。** 正常用到电量中段（首选 BAT1 75–90%、≥36 Wh，长测另确认安全余量）。拔磁吸和两口所有附件，包括 DP dummy、U 盘、FIDO Key，固定键盘姿态和系统配置。首轮要求两个外屏 disconnected、内屏连接、仅 USB 根集线器、没有 Type-C 伙伴；记录 DRM `enabled` 和 `status` 两列。离电稳定后，间隔约 1 分钟复读两表的 `energy_now/full`、`status`、电压及所有外电输入。若仍一表近满、一表 80%，或出现跳变，只留作计量诊断，不拿它比较小幅优化。
2. **同一周期采集。** 入睡前和第一次恢复时优先读两表并记各自时间戳；同一采集器同步保存 boot ID、系统闭包、内核、PM 成败计数、双时钟、USB/DP、IRQ 及 `qcom_stats/{apss,cxsd,aosd,ddr,adsp}` 的 Count、Last Entered/Exited 和 Accumulated Duration。+30/+60 s 分开列示；电量不足优先接电。核对单次 journal entry/exit、主动按键时刻及是否有第二次挂起。缺字段、计数回退、开放区间、早醒、补电、拓扑变化分别标注，不补零。
3. **裸机筛查已完成一次。** 短窗能区分瓦级差异，不能验收 0.30 与 0.20 W。已另有一次[上口 DP-2 离电观察](#gen-55-外屏电池夜)，不接 U 盘或其他 USB 设备；不能把接入整条链的差异归给单颗 retimer。分别记内屏和 DP 是否启用、机主是否能看到内屏点亮瞬间；没有目击就写未观察，不因 DRM 已启用而记无红闪。不要为红闪单独加测，也不重跑已知高耗电组合的无人夜。
4. **长测。** 有短测改善和正常恢复后再由机主选夜，直接做约 8 h，不安排 2–3 h 中间档。分别报告裸机与日用拓扑；首档 ≤2.4 Wh/8 h（0.30 W），进阶 ≤1.6 Wh/8 h（0.20 W）。同一组合至少两次独立长测再谈重复性，单夜或仅一个指标达标不结项。

### Gen 55 裸机夜：先核对，再由机主启动

[专用入口](../scripts/denali-gen55-night.py)调用原有[配对采集器](../scripts/denali-battery-cycle.py)，不沿用 Gen 52 私有启动器、计数或脚本。**只在机主正常重启并验收 Gen 55 之后**使用。开始前确认解锁、桌面、存储、音频、无线和触控正常，已备妥回退。脚本不能替代这些验收。另记当前主题、[软件光标](denali-oled-resume-candidate.md#cursor-crossing-while-awake)和[单屏合盖绑定](denali-oled-resume-candidate.md#last-output-blanking-is-a-separate-requirement)是否仍生效，两晚保持一致。核对码不覆盖 Niri 会话的临时重载。

12 月 18 日 `flakes` `60305a5` 只把 `surface` 输入从父提交 `2aedabb` 所用的 `39ab87e` 更新至 `502d7c3`（`sha256-z3UzFXKeKlWLO1pjtUa+JAMxJXMlCm34XIYpEn3nvRc=`）。两端核对源码和[外屏诊断](denali-usb-standby.md#旧外屏跟踪里的-57-组短请求)输出路径，四个录制脚本与外屏夜的 `7773630` 逐字节相同。改锁前后整机与内核求值相同；消费端此前已独立刷新，求值结果不是实装 Gen 55。没有切换系统或沿用旧核对码。

同日 `flakes` `03c7adc` 只更新 `surface` 锁至 `d26cda1`（`sha256-XBRM8ryDjo6VB341ExGBtoJS8Et08Jg6Cr65IjDPv9M=`），新增[离线比较](#驻留时间和次数能解释多少耗电)。四个录制脚本及 `denali-apss-window.py`、`denali-battery-edges.py` 与 `7773630` 逐字节相同。本次改锁也未改变整机或内核求值，未部署新一代。

在 Surface 的 **Bash** 中从消费端锁定的只读源码取脚本，先做一次只读核对。无需 Key，无需提前开服务。源尚未缓存时先按仓库锁获取，不能回退到别处的旧脚本。

```bash
cd ~/Repos/flakes &&
src=$(nix eval --offline --raw --impure --expr '(builtins.getFlake (toString ./.)).inputs.surface.outPath') &&
[[ $src == /nix/store/* && -r $src/scripts/denali-gen55-night.py ]] &&
sudo -n python3 -IB "$src/scripts/denali-gen55-check.py" &&
sudo -n python3 -IB "$src/scripts/denali-gen55-night.py"
```

核对输出的 PM 成败基数、两表、外电、阈值**缓存**、两台外接 DP 控制器的 `dp_control`、四项 PCIe 唤醒许可（`pcie_wake`）及 [USB 两条主机链的策略](denali-usb-standby.md#复现和新回执)（`usb_pm`、`pre_suspend_wake`）。接电可核对，但此时的 `bare_preflight_errors_now` 应有未离电提示，不许开始测量。只有运行、当前和选中代一致，Gen 55 的 ADC 与温区检查通过，且阈值、两条 PCIe 路径根端口和端点的唤醒许可、两组 DWC3 / xHCI / 根 hub 的 `control` 与唤醒许可、`gpio-keys` 唤醒许可以及两台外接 DP 控制器的 `power/control` 都可读，才有 `review_code`。这是本机核对用的短摘要，**不是密码、授权或策略恢复证明**。摘要包含 boot ID、系统路径、内核、成败计数、策略、两项缓存、[写入历史](#充电阈值写入记录2026-12-17)和四个脚本的 SHA-256，不含会正常变化的电量、时钟、USB / DP 运行状态或累计时间。重启、另一次挂起、脚本或策略变化后必须重查。

**下一条只供机主当晚在 Surface 本机交互终端手动执行**。不要通过 SSH、定时器或粘贴整段流程提前启动。保存工作，按上述要求拔线，保持键盘姿态。示例 `open` 是打开使用；键盘反折用 `folded`，已取下用 `detached`，这是人工声明，不是传感器推断。

```bash
sudo -n systemd-run --pty --wait --collect --unit=denali-bare-owner --service-type=exec \
  --property=UMask=0077 --setenv=PATH=/run/current-system/sw/bin \
  /run/current-system/sw/bin/python3 -IB "$src/scripts/denali-gen55-night.py" --observe open
```

在前台提示中输入本次 `review_code`。只读重查通过后才创建新的 0600 文件 `/var/log/denali-bare-gen55.*.jsonl`，并用真正的静置起点复核基数。这个单次临时单元不安装驻留服务，避免图形用户会话冻结时采集器一起冻结；固定名字也避免按此命令重复启动。TTY 和可见的 SSH 环境标记仅是防误用检查，不能代替机主在场。**不按键直到出现 Ready**；未出现就停止，保留失败回执。不要关闭终端，醒后等 +60 s 随访结束。不会自动查无线或改充电策略。

回执第一行 `settling.review` 保留核对依据和键盘声明，不增加测量行。将 `receipt` 设为本轮实际打印的新路径，结束后离线复算：

```bash
sudo -n python3 -IB "$src/scripts/denali-gen55-night.py" --replay "$receipt"
sudo -n python3 -IB "$src/scripts/denali-battery-edges.py" "$receipt"
sudo -n python3 -IB "$src/scripts/denali-apss-window.py" "$receipt"
```

专用回放要求完整裸机随访，重算摘要并与实际静置起点核对。它不证明机主声明、固件行为或记录未被人为重写。没有 Gen 55 核对记录的旧档和通用 DP 对照仍用 `denali-battery-cycle.py --replay`，不伪造 Gen 55 上下文。旧 [ACWake 跟随器](../scripts/denali-acwake-night.py)只适配 `-Surface-ACWake`，不用于这里。

### 两晚独立对照

只有分别完成上述核对、测量和单轮复算后，才按先后给出两个私有文件名。使用录制时同一套脚本；离线操作不启动服务、不读真机，权限足够时无须 sudo。

```bash
sudo -n python3 -IB "$src/scripts/denali-gen55-night.py" --compare "$earlier" "$later"
```

- 每份先独立验证。要求同一系统、同一组脚本摘要、键盘声明、两项限充缓存、裸机拓扑和政策。只有两个 DWC3 父设备及 `gpio-keys` 的睡前唤醒许可可跨轮不同：挂起服务会重设这三项，要求三项均可读，且每次首样和随访均已禁用。xHCI 和根 hub 的唤醒许可、节点归属及八个 `control` 都要稳定。两台外接 DP 控制器的 `control` 在五个快照和两晚之间也须相同。运行状态只作诊断，明确的 `error` 转单轮复查。`dp_awake` 只对静置分钟、首样至 +30 s、+30 至 +60 s 分段，缺数据保留未知，不跨睡眠相减，不换算瓦数。[PCIe 四项](denali-resume-timeline.md#wlan-超时能反推出什么)不适用此例外：必须在五个快照中稳定、两晚相同，不指定 enabled 或 disabled。权限不是实际唤醒源或供电读回。要有起始短按、PMIC 键唤醒证据、APSS 对齐、BAT1 两次读调用间清醒上界 ≤30 s（含 PM 过程），随访不得出现 BAT1 回升或表差超过较小满充量的 2%。只容许 `unpaired:cxsd/aosd/ddr/adsp` 这类非 APSS 驻留缺口，保留标记，不当零。其余标记均转为单轮人工复核。
- 同 boot 时后一轮的静置起点须晚于前一轮 +60 s 的两表读取结束，双时钟和 PM 计数不能回退，成功数不变时不允许有未解释的实睡。改文件名或重排 JSON 不能把一轮变两轮。跨 boot 只核对各自记录和共同条件，不跨启动比较时钟原点。摘要用于找回原件，不证明两次确为不同夜、期间从未插拔或没有人改过记录；还须核对机主记录和恢复表现。
- 两轮各报 BAT1 原值、读窗均值、清醒边界、首样后的额外掉电、两表差和独立的 Qualcomm 诊断。按各自 OS 实睡秒数 S 算 `budget_uWh = 目标毫瓦 × 1000 × S / 3600`，`remaining_uWh` 是预算减去**整段** BAT1 下降，不扣清醒耗电，不把 +30/+60 s 纳入主窗口，不在两夜间抵消。负数表示这个保守口径超支，不等于纯睡必然超支；非负也不消除电量计误差。`covers_8h` 仅表示该轮实睡是否达到 28,800 s，不外推早醒短窗。没有自动通过结论。
- [合成反例](../tests/denali-gen55-night.py)：实睡 8 h、清醒 13 s、掉 2.401 Wh，读窗均值略低于 0.30 W，但首档仍**超出 1 mWh**。另一轮掉 2.000 Wh 也不能替它达标。`c3768e5` 在 Surface 串行运行 `denali-gen55-check`（19+20）、`denali-battery-cycle`（86）、`denali-battery-journal`（2）和 `denali-wifi-recovery`（24）共 **151 项**通过。Gen 52 启动、Gen 55 当前的只读核对仍以 2 拒绝。当时尚无真机 Gen 55 电池夜数据。
- `3299a86` 加入根端口与端点权限后，以上四项原生检查分别通过 41、101、2、24 个测试。Gen 52 两份原件仍按旧字段回放，报告与更新前完全相同。旧记录不能补入今天的权限参加新对照，录制脚本变化后重新核对，不复用旧码。

### Gen 55 上口 DP-2 离电观察

**以下是机主本机按键流程，不是已完成的[命令发起样本](#gen-55-外屏电池夜)，不据此安排重测。** 仅在机主明确说「我准备睡了」后核对，由机主在本机启动。上口原坞只留 HDMI 显示头，拔掉 U 盘、Key、接收器、其他 USB 和一切外电，坞不能反向供电。单拔显示头后 DP-2 曾在约 3.27 s 后重现，必须由机主确认实际接线，不能靠软件猜。开盖、内屏和 DP-2 均启用，在内屏操作；先保存工作，停止播放、串流和其他测试，确认无其他观察器。记录主题和热载配置。沿用[共同预检](#配对采集的共同条件)和电量要求（BAT1 75–90%、至少 36 Wh，两表放电）。不能为了赶时间改阈值、放宽条件或换成裸机码。

按[裸机步骤](#gen-55-裸机夜先核对再由机主启动)从消费锁取 `src`，核对 Gen 55 后，将最后的只读核对命令改为：

```bash
sudo -n python3 -IB "$src/scripts/denali-gen55-night.py" --dp2-only
```

确认 `requested_topology=dp2-only`，`dp2_only_preflight_errors_now` 为空。摘要另含申请的拓扑、实际端口方向、角色、附件、显示连接和启用、USB 清单及 UCSI 两路输入。摘要与静置起点逐项核对，静置分钟内不许变化。只在机主准备好后使用以下单次前台命令，**与裸机共用同一临时单元名**防止两路并行，不据单元名给样本分类：

```bash
sudo -n systemd-run --pty --wait --collect --unit=denali-bare-owner --service-type=exec \
  --property=UMask=0077 --setenv=PATH=/run/current-system/sw/bin \
  /run/current-system/sw/bin/python3 -IB "$src/scripts/denali-gen55-night.py" --dp2-only --observe open
```

输入外屏核对码；未见 `Ready` 不按键。见到后 10 秒内短按一次实体电源键，记下随后合盖时间。次日由机主确认确需唤醒时短按，另记开盖、内屏首帧颜色、锁屏及解锁；如果已经醒来，不再按键。不以开盖代替电源键。保持离电、接线不变到 +60 s，安全优先。将 `receipt` 设为实际打印的私有 `/var/log/denali-dp2-gen55.*.jsonl` 路径，用同一份 `src` 回放：

```bash
sudo -n python3 -IB "$src/scripts/denali-gen55-night.py" --dp2-only --replay "$receipt"
sudo -n python3 -IB "$src/scripts/denali-battery-edges.py" "$receipt"
sudo -n python3 -IB "$src/scripts/denali-apss-window.py" "$receipt"
sudo -n python3 -IB "$src/scripts/denali-display-journal.py" --cycle "$receipt"
```

专用回放要求原四个脚本及完整随访。保留通用采集器所有标记；起始按键缺失或早于读表完成另标。五个 `dp2_samples` 逐一列内外屏启用状态；`same_route_except_edp_enabled` 只容许内屏启用状态与起点不同，不免除供电、策略或其余检查。结合实际盖子和 PM 边沿解释，不从快照推断中间未断链、睡中扫描、首帧或实体键唤醒。裸机回放和 `--compare` 均拒绝此类回执。若专用回放拒绝，保留原件作诊断，不重标或重做。

`flakes` `e4370bb` 仅更新 `surface` 输入至 `7773630`（`sha256-9nL9Ex9i+VEGvNw4uCBo/mwbEfheiHkAqmh9jC3OmqA=`）。两端核对源码及 NAR，消费端系统及内核求值与改锁前一致，未切代。Surface 原生四项检查 `denali-gen55-check`（19+33）、`denali-battery-cycle`（109）、`denali-battery-journal`（2）、`denali-wifi-recovery`（24）通过；[模拟测试](../tests/denali-gen55-night.py)覆盖核对码互斥、反向供电及附件拒绝、内屏变化与外屏断链，两个 Gen 52 旧档的通用回放结果未变。专用本机按键入口尚未用真机挂起验证。

### 配对采集的共同条件

必须用新的私有回执名（不覆盖，权限 0600）。两次相隔 60 s 的预检都须通过：实际 GMU、时钟同步、WSA 等待、ACWake、PMIC 键和触控状态符合预期，四路外电和两路 UCSI 输入视图都离线，只有四个 USB 根 hub，且五项固件计数可读。裸机还须两口无伙伴、仅内屏连接；DP 对照的接线条件见下。UCSI `online` 只反映连接且处于 sink 角色，不说明端口是否对外供电。把表差超过较小满充量的 2%、任一表一分钟回升或掉超过 0.5 Wh、满充量变化、BAT1 完全不动（不要求 Qualcomm 一分钟跳格）视为不适合比较的起点；这是排除明显跳变的工程阈值，不是电量计精度。第 50 秒提示准备，不要提前按键。静置前后策略变化、计数回退或 APSS 末次区间仍开放时不放行。采集器等待 systemd 262 的 journalctl 完成初读并发出 `READY=1`；3 s 超时、提前收到边沿、进程退出、最终快照到就绪超过 5 s 或中间睡过均拒绝。看到 `Ready` 后争取 **10 s 内**短按一次电源键；错过就让观察器自行结束。90 秒清醒时间内未见完整一轮就退出，不触发睡眠、不设闹钟、不重试。等机主按键唤醒，允许时再离电 60 秒。每条记录落盘；补电要优先于测量。

**通用 DP 链对照**（已用于上面的命令发起样本）：仅在明确选择该项时，给通用 `denali-battery-cycle.py` 的快照和 `--observe` 加 `--dp2-only`，使用另一个新回执名；`--replay` 只认回执中的选择，不允许命令行改写。除以下差别，沿用裸机条件：仅上口 `port1-partner`，方向 normal / reverse、角色 `[source] sink`，DP-2 connected 且 enabled，DP-1 断开且禁用。内屏须连接，启用与否独立记录。两个配置都只许四个 USB 根 hub；若坞另枚举 USB hub 或其他设备，不按这个配置放行。由机主核对原坞与 dummy，不读 EDID 或序号，不把逻辑角色当作 VBUS 实测。睡前两次状态必须一致，醒后首样和两次随访逐项标出变化；即使后来恢复也不能抹去中间的断链。

回放的 `interval_mean_W` 使用各自读表窗口，`sample_fraction` 只表示**两次固件读取之间**的计数增量占比，含清醒边沿。开放区间、计数回退、时间边沿陈旧或不可信均不能据此报告睡中百分比。`percent_grid_fit` 只在两端均匹配且满充量未变时显示，`at_most_one_grid_step` 提醒不要细分一格内的差异；不改变原始耗电值或混表。`apss_alignment` 分开列出 APSS 末次闭合区间、累计增量与 OS 实睡之差，末次相差超过 1 s 或累计比实睡少超过 1 s 会标出供复核，不用固件时间覆盖 OS。12 月 10 日裸机只睡醒一次，APSS Count 却 +4，末次 1,849.111 s、累计增量 1,849.162 s，分别比 OS 少约 12 ms、多约 39 ms，不能把固件计数当作 Linux 唤醒次数。

有成对时间戳且 APSS 对齐时，另报 `sleep_overlap_s`：令 OS 实睡为 S，某状态的闭合累计增量为 D，自其睡前读开始到醒后读完成的 MONOTONIC 差为 A，则落在睡眠内的时间满足 **max(0, D−A) ≤ 驻留 ≤ min(S, D)**。这只限制清醒边沿的影响，假定时基正确、固件不重置、同一状态不重叠，不是仪表精度或能耗校正。首个读操作须在 PM 入口前完成。末次闭合长度不能超过增量；只新增一次时须相等，多次时剩余增量必须能容纳在旧退出与末次进入之间。异常不出比例。

`mean_completed_ms` 为整个采样窗内 D 除以新增次数，不是 Linux 唤醒周期；例如 372.982 s 与 229.884 s 两组中，CXSD 分别平均 12.12 / 29.89 ms，AOSD 79.83 / 86.64 ms。`last_vs_apss` 只比较末次闭合区间；不以末次不重叠否定更早的驻留。以上旧档没有新采集器的读时戳，不补算边界。

返回零表示回放成功，不代表电池夜、按键或恢复验收通过。`92f32e5` 在 Surface 原生运行 `nix build --no-link -L .#checks.aarch64-linux.denali-battery-cycle` 成功，当时为 27 项采集、8 项 APSS 窗口和 15 项共用读回测试；随后机主完成上述裸机实测。新增 DP 条件和边界分析后，Mac 通过 [31 项采集](../tests/denali-battery-cycle.py)（含 4,096 种驻留和睡眠边界组合）、[11 项边界](../tests/denali-battery-edges.py)、APSS 和共用读回测试。加入 [Niri 日志检查](denali-oled-resume-candidate.md#locked-output-reconnection)后，`eba955b` 原生共通过 74 项。两轮 Gen 52 私有原始记录另在 Mac 回放，不进 Nix 检查。旧回执缺少的睡前计数、UCSI 输入、IRQ 名称、+60 s 不凭空补齐。

12 月 17 日 `17bd775` 在 Surface 原生通过 `denali-battery-cycle`（15+42+8+12+9 项）、`denali-wifi-recovery`（15+8 项）和 `denali-gen55-check`（19 项），共 128 项。合成测试覆盖通知成功、提前事件、EOF、启动失败、重复按键及不完整随访。实机仅验证历史筛选与一次性 `sd_notify`，随后 `3fae6e7` 又要求内核 PM 记录为 LOG_KERN，旧回执历史复算结果相同。Surface 原生 `denali-battery-journal` 用 [systemd 262.2 真实 journalctl 和隔离的合成文件](../tests/denali-battery-journal.py)通过两项：就绪后追加起始短按、entry、唤醒短按和 exit（含错误来源干扰）；就绪前已有短按即拒绝。没有跟随实机 journal 或触发挂起。新模式仍待机主实际操作；旧 Gen 52 私有启动器固定旧脚本哈希、代号和计数，不能复用。

`7681fdf` 的四项原生 AArch64 Nix 检查共 **142 项**：`denali-gen55-check` 19+11、`denali-battery-cycle` 15+42+8+12+9、`denali-battery-journal` 2、`denali-wifi-recovery` 15+9。[新入口的合成测试](../tests/denali-gen55-night.py)覆盖八小时样本、核对后计数变化、非交互输入、缓存缺失、脚本变化、新文件权限和不访问设备的离线回放。Gen 52 运行、55 已切换时默认核对如期拒绝，未启动采集。当时未在 Gen 55 实测此入口；后来的外屏夜用通用采集器，不是此入口。

**为什么值得继续：** [另一台 X Elite OLED 的对照](https://github.com/geocausa/sp11-suspend-resume-public/blob/289d4a820760059494134a77af2be3308713d04e/docs/01-standby-power-cxsd-aosd-pld.md) 在受限 QCE 和 WSA 释放、未加 PLD 时记录 0.430 Wh / 8,721 s ≈ 0.178 W，不是整夜。另一份 [5G OLED 的多晚记录](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/sleep.md) 有 0.25–0.32 W、DDR 约 93%，CXSD/AOSD 仍零，也出现过 WLAN L2 超时；其电量计、外设和唤醒策略不同，部分夜间有早醒。它们说明低功耗值得验证，也说明没有一个计数或警告能代替本机电量验收。无需发送 PLD 私有消息。

## 先守住日用功能

| 路径 | 已核查 | 下一项实机验收 |
|---|---|---|
| 启动、NVMe、LUKS、ZFS | 本轮 `1bf8000.pcie` 恢复 Gen4 ×4，后续池健康。当前 OpenZFS 用户态/模块均 `2.4.99-1` | 正常冷启动、重启、FIDO2/独立恢复口令、可用旧代及独立救援读盘分别验；ESP 先核对引用和剩余空间，保留当前四代（52–55），部署前重新审核回退窗口。不改池特性、`stateVersion` 或解锁链 |
| 显示、触控、键盘 | 既有 2880×1920、120 Hz 与 [Adreno 渲染验证](gpu-rendering-investigation.md)；G6 Touch、09AE/09AF、POS tablet switch 已枚举，清醒反折时键盘停用、触屏可用，翻回及拆装恢复；机主确认双指缩放与左右边缘拖动正常、Sunshine 日用合格 | 内屏首帧/红闪、60/120 Hz、双屏布局；HHKB、反折时触控板防误触及睡醒后恢复。保留 [OLED 有界恢复](denali-oled-resume-candidate.md)，红闪和提早醒分开判断 |
| 声音、麦克风 | 保护静音、校准和解除静音均有回执；Gen 55 另经机主确认清醒播放、音量和[左右声道及 MicArray 短双工](fullio-audio-acceptance.md#gen-55-attended-duplex-check)正常 | 醒后首播、静置重开、持续双工、语音质量和长播失真分开。保持 v19c Q28、0 dB/GainStep 30、PA/保护门；不重放同一不确定 trigger。参见 [FullIO](fullio-audio-acceptance.md) |
| 无线及存储恢复 | `1c08000.pcie` 是 WLAN；两条 PCIe 都重新训练。[WCN7850](denali-wifi-recovery.md) 有 API 2 精确匹配；32 位 coherent DMA、全高区 CMA 和 order 10 上限可解释大块失败，已回放 QMI 拆分路径 | 细分 SME 认证前 16.4 s、首次可用连接和重试，验证 hwmon 恢复。12 月 17 日机主确认暂无蓝牙外设，配对、输入、音频和重连暂缓；控制器可用不等于外设通过。不动 NVMe，不把告警直接当 2 W 原因 |
| USB-C、供电与温控 | 两个 PS883x 已绑定，电池夜的 SanDisk 枚举 480 Mb/s。[Gen 52 清醒裸机对照](denali-ps883x.md)：两口六路供电使用数为零，`clk3` / `clk4` 仍各有一次引用；睡中功耗未知。USB 与盖子唤醒许可关闭，PMIC 键保留 | 每口正反向 USB 3、DP Alt Mode、充电及复合坞在睡醒前后的链路；480 Mb/s 盘不能验证 SuperSpeed。保留 CPU 温控，记录实际负载/温度/降频与离电亮屏续航。物理 VBUS 仍未切断，维持默认禁用 |

## 补齐缺口：先最少依赖，再做跨子系统改动

### 1. Iris 视频编解码：优先的独立功能候选

- 当前 `CONFIG_VIDEO_QCOM_IRIS=m`，`qcom-iris.ko.zst` 有 `qcom,sm8550-iris` 匹配，VideoCC 已绑定。读取 Gen 52 部署 DTB（SHA-256 `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379`）：`/soc@0/video-codec@aa00000` 有时钟、供电域、ICC、IOMMU、OPP 和保留内存，但 `disabled` 且没有 `firmware-name`，运行树亦禁用。没有 `/dev/video*`。这与 3D 加速是不同通路。
- [linux-next Denali DTSI](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/tree/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi?id=25e3826fd0e2526f64bf8b664a2da5ea970c2ef0) 和 [社区 OLED DTS](https://github.com/FadyAckad/linux-sp11/blob/b7793e2fa5ffecffc18ace2fd02472be1ef81f73/arch/arm64/boot/dts/qcom/x1e80100-microsoft-denali-oled.dts) 都选 `qcom/x1e80100/microsoft/Denali/qcvss8380.mbn`。已有官方 MSI 清单含 `SurfaceUpdate/qcdx/qcvss8380.mbn`，不是 `_pa.mbn`；[提取器](../scripts/surface-install-usb.py) 默认仍只允许三件，`--with-iris` 显式增加第四件；尚未取得第四件实物哈希或完成固件加载。
- [Iris 实施与复现](denali-iris.md)：已实现显式选项、离线格式与哈希检查和部署前检查。对 Gen 52 的真实部署 DTB 离线试改，确认仅两项差异，撤回后排序 DTS 完全一致。Mac 软件对照 120 帧逐帧一致；日用配置及内核不变。确认签名固件加载后，先比较 VP9 profile 0 测试片硬解与软解的帧数和内容，再测 H.264/H.265 格式协商、编码、实际播放器/浏览器、功耗和关闭后 runtime suspend。V4L2 节点不代表应用使用硬解。

### 2. 手写笔：保留原生手指路径

[当前部署](../modules/denali/native-touch.nix) 仍是 finger-only，关闭通用 iptsd。本机只有 G6 Touch，没有笔输入节点；[当前驱动的能力说明](https://github.com/geocausa/SP11X1e-touchscreen/blob/1cb0ce2b3cc95821433410081b6cbba634eddc41/docs/TOUCH_PEN_PARITY.md) 也区分手指压力估算与真实笔压。不能靠打开服务或增加空输入设备解决。

[另一实现源码](https://github.com/FadyAckad/linux-sp11/blob/b7793e2fa5ffecffc18ace2fd02472be1ef81f73/drivers/input/touchscreen/mshw0485_touch.c) 让原生驱动独占控制器和手指处理，只通过 HIDRAW 子设备把描述符和 DFT 报告交给 iptsd，挂起时销毁子设备、恢复后重建。本仓库的[默认关闭实验](denali-pen.md)保留 IRQ、冷初始化和面板重试，只复制四种报告，独立绑定每一代 HID 子设备。17 项 Nix 求值、桥接故障模拟和真实 iptsd 3.1.1 合成 DFT 回放已过。原生 Kbuild 和独立验签已过，未加载。尚需实测单一手指事件源、笔悬停/笔压/倾斜/侧键/橡皮、掌拒、旋转后映射及多次睡醒无重复设备；蓝牙快捷键和触觉另列。

### 3. 自动旋转和环境亮度：先解决 ADSP 文件服务

实机有 POS 平板模式开关、`/dev/fastrpc-adsp`，此前在本地 Linux QRTR 名称表见过 `(service=400, instance=1, node=5)`，对应 SSC；**不是已读到加速度**，也不保证下次启动仍有该服务。MSI 的 `SurfaceUpdate/prosnscfgcrd/` 含 65 个 JSON、`json.lst` 和 `sns_reg_config`。不能靠只装 `iio-sensor-proxy` 或直接接管 DSP 的总线解决。

**先分清本机入口（2026-12-17）。** Gen 52 无普通 IIO 设备。Gen 55 实测新增的 PMIC 温度和电压通道也不是加速度计或环境光传感器。四个 TID=2 的 SAM HID 实例都绑定 `surface_hid`，`045E:09AE/09AF/09B0/09D3` 的报告描述符均不含 Sensor usage page 0x20。`microsoft,denali` 的 `ssam_node_group_sp11` 未列其他机型用的 TID=1 传感器节点 `01:15:01:06:00`。不能据此假定本机 SAM 有该端点，更不能照抄注册表。

实际 OLED DTS 包含 `hamoa.dtsi` 和 `x1-microsoft-denali.dtsi`，不是 `x1e80100.dtsi`。rc4 的 [hamoa ADSP](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/arch/arm64/boot/dts/qcom/hamoa.dtsi#L4298-L4352) 使用 `adspslpi_mem`，下有非安全域 FastRPC。没有本机独立 SLPI 节点或直连惯性、光传感器声明；这**不排除** ADSP 的传感器域，也不代表内核不支持其他 SoC 的 SLPI。实机 `QCOM_PD_MAPPER`、`QCOM_FASTRPC`、`QRTR`、`QRTR_SMD` 均为模块；[x1e80100_domains](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/soc/qcom/qcom_pd_mapper.c#L609-L616)包含 `msm/adsp/sensor_pd`，[FastRPC](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/misc/fastrpc.c#L2291-L2293)有 `FASTRPC_IOCTL_INIT_ATTACH_SNS`。文件服务走 FastRPC，传感器客户端通过 QRTR/QMI service 400 请求数据；两者不是同一协议。未 attach 或发起传感器流。

[5G OLED 方案](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/sensors.md) 使用按机导出的注册表和校准，报告拒写曾导致 ADSP 崩溃循环；[LCD 方案](https://github.com/GeneralPawz/sp11-sensors/tree/46f434e7c1d0ace1d79f41d04e79abbfb6b48e19) 报告用驱动包和独立可写 persist 可工作，但 SoC 不同。先离线验证 MSI-only 初始化、换行、路径限制、原子改名、缺件和失败退出；不复制异机校准、冒用 SoC ID、停 ADSP 或盲启 daemon。无可复现的安全初始化就不进日用。

先拿到可信 lux 和方向数据，再用 libssc、支持 SSC 的代理、POS 和 Niri 联动，只旋转内屏与对应输入，保留方向锁。睡前必须有界停止传感器流、醒后按需恢复，复查音频、电池、网络与待机，不能靠不断重启代理维持工作。

### 4. 相机：不是缺一个应用

官方包的机型描述中有 `SONY0681/MSHW0490`、`OVTID858/MSHW0491`，与[社区相机记录](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/camera.md)和 [DT 端点](https://github.com/FadyAckad/linux-sp11/blob/b7793e2fa5ffecffc18ace2fd02472be1ef81f73/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi) 相符；不等同于探测到了实物。rc4 有 X1E CAMSS 资源代码，实际 `V4L_PLATFORM_DRIVERS`、`VIDEO_CAMERA_SENSOR` 关闭，缺板级 CAMSS/CCI/传感器图和可用的前摄驱动。next 的 OV13858 新增供电、复位及 I²C 匹配，不能视为已带齐 Denali 时序和模式。

按板级包含关系复查（2026-12-17）：rc4 与 rc7 的 OLED DTS、Denali DTSI、hamoa DTSI 各自相同；Qualcomm [arm64-for-7.5](https://git.kernel.org/pub/scm/linux/kernel/git/qcom/linux.git/tree/arch/arm64/boot/dts/qcom/hamoa.dtsi?id=457855803966543b2fa0d6407e87df50820ec572)、[for-next](https://git.kernel.org/pub/scm/linux/kernel/git/qcom/linux.git/tree/arch/arm64/boot/dts/qcom/hamoa.dtsi?id=fe13a9e3e62e03e2d6daa2754c77a6377b1b12da) 在该次查询的三份文件分别与 `next-20261216` 逐字节相同。两组均有 `camera_mem`、CAMCC 和相机热区，没看到 CAMSS、CCI 和上述镜头的设备图。本机运行树按 `compatible` 也只找到 `qcom,x1e80100-camcc` 这一相机时钟控制器。内核 `camss.c` 的 `x1e80100_resources` 只是资源描述，不证明驱动可直接运行。

社区板级树已有可比对的声明：CSIPHY0/1/2 分别接 IR、后、前摄，后摄在 `cci0_i2c1`、前摄在 `cci1_i2c1`，并用 PM8010、MCLK、GPIO 和隐私灯。它们是移植线索，尚未验证非 5G OLED 的板级匹配和缺失的 SoC 节点，不能猜引脚、盲扫 I²C 或直接启用。

按板型核对供电、时钟和隐私灯，先做单路后摄 D-PHY，再做前摄 IMX681 C-PHY；前摄工作必须有隐私灯联动。按 RAW 帧、曝光/颜色、libcamera 软件 ISP、PipeWire/浏览器、停流撤票与睡醒逐层验收。新增 CAMSS/时钟消费者后复核 `sync_state` 和功耗。IR 与人脸认证分开，不默认启用。HDR 还涉及 DRM、DisplayID、合成器和应用；CDSP 当前 offline，TPM 没有设备节点，均不因别的发行版已有支持而算完成。

## 内核与复现决策

2026-12-16 用 kernel.org 两棵树的 `git ls-remote --tags --refs` 核对：正式版 v7.3，最新 RC [v7.4-rc7 `0c2bc7e7`](https://github.com/torvalds/linux/tree/0c2bc7e77f8a46125d6da37a048612fe7dd4be24)，集成树 `next-20261215`（解引用提交 `25e3826f`）。对照当前 [rc4 `b6a9fa34`](../pkgs/surface-mainline.nix) 的源码，不按日期整体换 pin。

- **rc7 有可拆分的 GPU 修复。** [575c09d24b6b](https://github.com/torvalds/linux/commit/575c09d24b6b3759c4a15e6130788ac3dd7ca509) 改 GMU 关停空闲判断，从 bit 23 到覆盖 CX/GX/CPU 的 bit 30，超时从 10 到 100 ms；[0989920b0904](https://github.com/torvalds/linux/commit/0989920b0904cc27ee79dbcdc384aef49298bde3) 在 GMU 管带宽时清除启动带宽票。已把它们锁到单独的[对象检查](../pkgs/denali-gmu-upstream-check.nix)，未选入普通内核或 Live，见下方验证范围。
- **不要重复回移。** rc4 原始 `drivers/soundwire/qcom.c` 加本地已锁 [6c067677192f](../pkgs/mainline-soundwire-backports.nix) 与 rc7 该文件逐字节一致；这不覆盖另外八项回移或 FullIO。rc7 的 Denali DTSI、OLED DTS、Samsung 面板、PS883x、两套电池驱动、`qcom_stats`、PCIe host、ath12k QMI/thermal 和 `q6apm.c` 与 rc4 对应原文件相同。
- **next 有用但非无损替换。** [PS883x](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/tree/drivers/usb/typec/mux/ps883x.c?id=25e3826fd0e2526f64bf8b664a2da5ea970c2ef0) 加复位等待及清空连接状态，针对 USB 3 反插识别，不是撤电。SAM 延迟更新移到可冻结队列，不消除两表差值。Denali 的 eDP HPD 配置变化，OLED 的 enable GPIO 是从共用树移到 OLED 子树；ADSP/CDSP 第二固件名改成 `*_dtbs.elf`，与当前提取路径不兼容。next 虽已有 GMU 独立绑定，`a6xx_gmu_destroy()` 和失败路径中仍见先 `iounmap` 后 `free_irq`，不等价于本地保护。
- **Gen 52 补丁复核。** 旧构建日志里 WSA 的 fsgen PM 排序和 GMU 的 IRQ 释放分别用了 fuzz 2、1，另有六个末尾 hunk 缺一行空白上下文，IOMMU 补丁说明误用了字面 `\n`。Mac 上修好九份补丁，保留 WSA 在取得 fsgen 后加无运行时投票的设备链接、GMU 在最终 runtime suspend 后且在 MMIO 解除映射前释放两条 IRQ 的行为。OpenZFS `zfs-2.4.5` 和 [master `13be206b`](https://github.com/openzfs/zfs/blob/13be206b6537c2684c32f1d72058b61542f6571a/META) 都仍写 `Linux-Maximum: 7.3`，参见 [兼容性审计](denali-openzfs-upstream.md)。

当晚再查，两棵官方树均成功；主线不变，集成树新增 [next-20261216](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=7689e5ba871e9f586cf016f475187f3a31f645bd)。对 12 月 15 日快照逐字节比较 26 个文件，其中 Denali 两份设备树、hamoa、PS883x、两套电池驱动、qcom_stats、ath12k（core/QMI/thermal）、PCIe（DWC host/qcom）、两份 panel、GMU/GPU/HFI、SoundWire qcom、CAMSS、OV13858 和 Iris probe 等 25 份不变。panel-edp 首次查询返回 404，改用 kernel.org 固定提交的 plain 文件核对。第 26 份 q6apm.c 新增 [822f34b6506f](https://git.kernel.org/pub/scm/linux/kernel/git/broonie/sound.git/commit/?id=822f34b6506fa91bf943721487d75dc55693cfb7) 的发布/获取顺序，另涉及 q6prm。必须结合 APR 总线探测顺序核对，不能只摘这一个改动或认定它能消除待机功耗。未改 rc4 pin。

12 月 18 日再查官方 mainline、linux-next 和 stable 的 `git ls-remote --tags --refs`，分别为 v7.3 / v7.4-rc7、[next-20261217](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=4ec6bc80cce1534fe02ad10f031a47952b7affa7)、v7.3.9。对上一日 next 的 658 个变更文件按路径筛查，跟进了 [rpmhpd 的 NSP 修复](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=c1f9673c1f7bc4f6ae2077c5fd7253d0e5d6e04c)：在 `sync_state` 前不再把 NSP 票钳在最高档，修复另一台 X1E80100 在早起 CDSP 时可能 running 却无法建立 FastRPC 端点。Gen 55 清醒时 rpmhpd 已同步，不能倒推启动时序；本机 CDSP 尚未验收，不把这一项当成现有待机修复。另核对 [DP 训练与重试差异](denali-usb-standby.md#上游改动和不部署的理由)。保留 rc4 与现有 FullIO、GMU 保护，不整体换基线。

### 补丁栈复现（2026-12-16）

从 Gen 52 的内核 derivation 读取实际顺序和输入，包含 63 个项目选入的补丁及 nixpkgs 追加的 randstruct。用锁定的 rc4、这些补丁及 GNU patch 2.8.1 在 Mac 重放旧栈；再分别用 `patch --fuzz=0` 和 `git apply` 重放修正后的栈。原来 57/64 能由 Git 解析，现为 64/64，**73 个受影响文件的内容**在三次重放中逐字节相同。比较发生在 Nix 的 postPatch（替换种子和 shebang）之前，不是已重编内核或二进制相同。保留行号偏移与丢弃上下文是两回事，前者可接受。

在原生 AArch64 上用 `nix build --no-link -L .#checks.aarch64-linux.denali-mainline-patch-stack` 复查。[检查器](../tests/denali-mainline-patch-stack.py) 仅取实际补丁与对应的公开源码，不需要旧系统、固件或编译好的内核。以文件相对路径排序，逐行写 `<SHA256>  <路径>\n`，清单 SHA-256 为 `be1b830bcd0d861dabc7ec456300b9086ab7169fc8cb83fe340f44f1444db8ca`。换基线时须先审差异再更新。Mac 上脚本实跑和 Nix 求值已过；Surface 上 `92f32e5` 原生构建检查通过，73 行清单摘要相同。两个旧模糊 hunk、缺失末行、损坏的 IOMMU 头及重复补丁的负例均拒绝。**补丁文件本身的哈希变了**，更新消费端锁后即使 release 不变，Nix 也会重建内核及相关模块；不要与 Gen 52 混装。随后 `8aedf28` 更新消费端锁，完成原生重建和 Gen 54 切换，未重启。

### GMU 候选检查（非部署）

Gen 52 上只读比对 `/sys/class/devfreq/3d00000.gpu/available_frequencies` 和 `/sys/firmware/devicetree/base/soc@0/gpu@3d00000/opp-table/opp-*`：按大端读 `opp-hz`、`opp-supported-hw` 和 `opp-peak-kBps`。对 [43050c01 的五个候选位](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/gpu/drm/msm/adreno/a7xx_catalog.c#L376-L417)，只保留与该位相交的行，再比较**整组**频率，只有 `0x4` 匹配 300–1250 MHz 的 11 档。不能将 687 或 1100 MHz 的不同分档混用。该 GPU 有 SH0/MC0/ACV，DT 只有一条 `gfx-mem`。将上述峰值按频率排序代入实际 `a6xx_gmu_build_bw_table()`，用 OPP 首个不小于目标的查找规则，得到含关闭档在内 9 档：0、2136719、3000000、6074219、8171875、10687500、12449219、14398438、16500000 kB/s。这支持 `bcms && nr_gpu_bws > 1` 可能生效，是**重建**而非读取熔丝、GMU 内存或固件实际票值。

rc4 在启动 GMU 前用 OPP 投票，成功初始化后非 legacy 路径若带宽索引非零则走 HFI，跳过后续 CPU 侧 OPP 更新。第二个修复在设初始频率后撤启动票；原 `a6xx_gmu_stop()` 正常路径本来就撤票，因而首先要看**清醒**和切换边沿，不能推导睡中节省 2 W。初始频率函数没有成功返回值，HFI 调用结果也未由此路径确认；测试只证明条件与顺序，不证明固件已接管、异常路径安全或 DMA 已隔离。

从本仓库锁定的 rc4 与同一日用补丁栈复现：在原生 AArch64 上用 `nix build --no-link -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-adreno-gmu-rc7-fixes-compile-object`，仅检查 15 个对象（含 HFI）与[故障桩](../tests/denali-gmu-bus-halt.py)，不生成启动项。两项 kernel.org 补丁的 SHA-256 锁在上述 Nix 文件。Mac 上已对相应源文件重放补丁，抽取实际 C 函数编译运行，读取同树 XML 并对 32 个单位置位逐个检查；基线 bit 23/10 ms、候选 bit 30/100 ms、带宽表和有无 BCM/有效带宽时是否撤票均通过。交叉使用两种策略、错超时、错状态位、错 XML、错档数条件和漏撤票均被拒绝。12 月 16 日晚，`047a572` 在 Surface 原生执行此检查返回 0。15 个对象均为 AArch64 ELF 可重定位文件；在输出目录运行 `printf '%s\n' *.o | LC_ALL=C sort | xargs sha256sum | sha256sum` 得 `660b49ec2b7a44eddc518d827b8206813fba46c05013e3f8fda5836229eb84df`。未链接或加载候选模块，Gen 54 不含这两项试验。

### GPU 性能采样和关停是两条路径（2026-12-17）

官方标签再次核对为 v7.3、v7.4-rc7、next-20261216，稳定版 v7.3.9。next 首次 TLS 连接中断，重试成功。Gen 55 的实际内核有 64 项补丁，第 44–63 项为本地 GMU 栈，并非看到文件名 `build-only` 就能排除。X1-85 的 `a7xx_gpu_funcs` 使用 `a6xx_gmu_sysprof_setup()`。以下讨论运行时电源管理（RPM）和帧间电源折叠（IFPC），**不是**前述关停 ACK、总线带宽票或整夜能量。

- rc4 日用栈和 rc7 在 `msm_postclose()` 中只要 GPU 已加载，就执行 `msm_context_set_sysprof(..., 0)`，包括从未启用性能采样的文件。上下文初值为 0，`sysprof_active` 以 1 为基数；1 档保留计数器并阻止 IFPC，2 档另持 RPM 引用。主动设置 `MSM_PARAM_SYSPROF` 和启用计数器流需 `perfmon_capable()`（CAP_PERFMON 或 CAP_SYS_ADMIN）。普通关闭不要求这些能力。**普通关闭不等于每次都唤醒 GPU**：原回调只尝试 `pm_runtime_get_if_active()`，已挂起且 RPM 启用时返回 0，跳过 GMU。
- [bc6a4bde](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=bc6a4bde38573449680d0787ba466008fe9d13f3) 跳过 0 档关闭，在 setter 外层加同步 RPM guard，并把 2 档的持久引用改为异步 get。把一次无关的 0 档关闭插在 `sample_worker()` 的临时置票与撤票之间，日用代码会提前清掉 OOB 性能票，候选保留到显式撤票。反过来，空闲挂起后设 1 档，无并发任务时，候选可在 `msm_gpu_hw_init()` 前发 OOB：`a6xx_gmu_pm_resume()` 置 `needs_hw_init`，RPM 恢复本身不等于硬件初始化完成。
- **不单摘。** `guard(pm_runtime_active)` 用 `pm_runtime_get_sync()` 和 `pm_runtime_put()`，不检查前者是否成功。模拟恢复失败时两版仍接受 2 档。另测 RPM 禁用时，条件 get 返回 **−EINVAL 且不加引用**；`if (!pm_runtime_get_if_active(...))` 没有拦住负数，两版都会尝试 OOB 和多余的 put。测试从零引用开始，实际 `rpm_drop_usage_count()` 检出下溢并回补。此分支不同于普通 runtime suspend；没有证明系统挂起期间会有调用者进入。Gen 52 本次 boot 内核日志未见相应下溢或 sysprof 调用栈，不证明没有采样。
- next 的最终实现不是这一笔：[8658d065](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=8658d065a4b6253de45ca300709ad6780420093e) 移到 hw_init 成功后才恢复采样，[3a75c64c](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=3a75c64cbcf4e4e70bfb19c497f1cb566cc098b9) 拆出 IFPC 票数，在 GPU 锁内分段取得 RPM 引用、调用 hw_init，再操作 IFPC；[1d83b8aa](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/commit/?id=1d83b8aa813d5f31d6ab2e8acdc21091fcd69e6f) 用作用域清理采样票。前两笔（bc6a、8658）在日用源码上依次零 fuzz 通过，但第三笔 `a6xx_gmu.c` 首个 hunk 与[保留关停错误](../pkgs/patches/denali-adreno-gmu-report-stop-status.patch)的 `force_off:` 分支冲突。不得丢掉原错误或采用部分应用的树。此外 next 的 setter 仍未按 RPM / hw_init 失败返回值分流，`sel_worker()` 也仍用上述布尔判断。在 **rc4** 系统恢复需要强制恢复 GPU 且有采样流时，`pm_runtime_force_resume()` 可先由回调入队 `sel_work`、后重新启用 RPM；单改判断还须核对重排队，不能仅以没有下溢作验收。

复现：在 Surface 的本仓库运行 `nix build --no-link --print-out-paths -L --max-jobs 1 --cores 2 .#checks.aarch64-linux.denali-adreno-gmu-sysprof`。[检查](../pkgs/denali-gmu-sysprof-check.nix)锁定 rc4 日用栈、bc6a 补丁和关键源文件，**仅对照第一笔**。[提取器](../tests/denali-gmu-sysprof.py)编译真实 close、setter、GMU 回调、RPM 计数和 guard，[测试桩](../tests/denali-gmu-sysprof.c)替代寄存器、锁、调度和电源结果。Mac 交叉指定期望版本两次均拒绝。Surface 原生 `4358702` 通过两版各九种档位切换及上述边界案例，**通过包括复现失败路径**。八个 AArch64 REL 对象中 `msm_drv.o` 33,592 → 33,624 B，`msm_submitqueue.o` 9,344 → 9,408 B，`msm_perfcntr.o` 与 `a6xx_gmu.o` 各自不变。输出为先日用后候选的八行 SHA-256 清单，清单 SHA-256 `84a6ef44a4ba61b12d9eadaf5e384669e82e806671757a7e81da3a0b9f851a3a`。未链接、加载、启用性能采样或注入真机故障；不改变 Gen 55 或电池夜条件。

### 外部证据与复现

社区 [Fedora 报告的范围](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/README.md#status-and-scope) 主要是 **5G OLED**，并明确没有非 5G OLED 构建报告。使用其功能分解和源码做对照，不采用其整套内核、私有镜像、固件收集方式或音频策略。

从空白存储复现仍以[本地安装介质流程](local-live-build.md)为准。既有 MSI `26.094.41119.0` 的 SHA-256 为 `8b299016027a4a87f50cf168f69ca1fb8dedc9a0612fcd6cff89b9bc64135ec2`；`python3 scripts/surface-install-usb.py --msi /path/to/owner.msi` 仅提取当前三件。新功能须补可核验输入、输出哈希和缺件测试，不读旧系统、旧 U 盘或个人注册表。原始回执和固件只保存在私有目录，不入 Git、Nix store 或公开缓存。后续在 Mac 修改两仓及锁，Surface 仅快进拉取并在 `~/Repos/flakes` 原生执行普通 `sudo nixos-rebuild switch --flake .#surface`，启动期改动经正常重启后验收。结构检查、已安装系统 A/B、空白盘首启分别记账。
