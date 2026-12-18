# Denali OLED：睡醒后的 Wi-Fi 与 WCN7850（2026-12-16）

仅限这台非 5G X1E80100 OLED，Gen 52，`7.4.0-rc4-Surface`。**不改 Wi-Fi、蓝牙、固件、地址、射频或睡眠策略。** 以下分别记录[带 DP-2 和 U 盘的电池夜与仅内屏的短测](denali-platform-qualification.md)，同一 boot、同一策略，不为无线单独挂起。PCIe `1c08000.pcie → 0004:01:00.0` 为 WLAN，`1bf8000.pcie` 是 NVMe。

[11 次内核恢复及三次旧回调](denali-resume-timeline.md)中，WLAN 主控链路、MHI 与 QMI 先于 PM exit 出现；其后的约 16.4 s 认证前等候另算。回放内核时间线不查网卡，不能用它推算空口扫描。

## 12 月 15–16 日电池夜：保留的时间戳

PM exit 取电池回执中 `PM: suspend exit` 的 journal `__MONOTONIC_TIMESTAMP`，不是按键时刻，更不是内屏首帧。原回执首个恢复样本距它约 78 ms。约 11 小时后，在**同一 boot、系统、内核，成功/失败仍为 1/0** 时只读查询当前内置网卡。当前有一个已关联且已授权的站点、一条有效的 global-scope IPv4 地址。

| 仍存的标记 | 相对 PM exit | 限制 |
|---|---:|---|
| NetworkManager 仍保存的 `LastScan` | **+16.366 s** | 距下项约 **258 ms**。是管理器扫描状态的标记，不是射频扫描的起止或耗时 |
| mac80211 最近一次 `AUTH → ASSOC` | **+16.624 s** | `iw 6.17` 与直接读 nl80211 的时间一致。不同于开始认证、四次握手完成和地址就绪 |
| 当前 IPv4 地址对象创建 | **约 +18.90 s** | 与上项相隔约 2.28 s。不是 DHCP 事务用时、DNS 或端到端连通时间 |
| IPv4 地址对象最近更新 | 两次分别约 +6 h、+11 h 27 min | 更新戳已改变，创建戳与关联戳保持不变；不把更新当成创建，也不靠这个数字猜租约 |

前三项都落在第一分钟，**不证明那是最早一次重连**，也不排除期间另有一次连接或短暂断线。随后在同一 boot 取得了下表的日志标记。优先细分认证前的时间，而非直接把 16.6 s 归给 DHCP、内核、扫描或某个固件警告。外部 [5G OLED 报告](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/sleep.md)不能代替这台的时间线。

### 同一次睡醒的实际日志

12 月 16 日晚经授权，在下一次挂起前用下述只读脚本核对原始电池回执的两个 PM 边沿，取到 14 个允许的事件，其中 9 个有内核源时间；只保存标签和相对时间，Mac 离线回放一致。下表每列各减**本列**的 PM exit，单位秒。负值先于该锚点，不是睡中的墙钟时间。

| 事件 | journald 收到 | printk 源时间 |
|---|---:|---:|
| WLAN 挂起路径 L2 超时 | −0.228168 | −2.480027 |
| PCIe link up | −0.227479 | −1.632826 |
| QMI 大块申请失败，准备拆分 | −0.227060 | −1.095717 |
| QMI 报告目标能力 | −0.226652 | −1.088010 |
| supplicant SME 尝试认证 | +16.387417 | — |
| 内核 authenticate / 发认证帧日志 | +16.611003 / +16.611167 | +16.611173 / +16.611184 |
| supplicant 尝试关联 | +16.615791 | — |
| 内核 authenticated / 尝试关联 | +16.616047 / +16.618200 | +16.616542 / +16.618121 |
| 内核 associated | +16.654337 | +16.654471 |
| supplicant 报已关联 | +16.657410 | — |
| supplicant 密钥协商完成 / CONNECTED | +16.685988 / +16.686048 | — |

**可见的主要等待在认证前。** journald 收到 SME 尝试认证至 CONNECTED 相距 **298.631 ms**；内核自身 authenticate 至 associated 日志间距 **43.298 ms**。内核的 associated 消息不是上表 mac80211 记录状态切换的那行代码。旧筛选在退出后未见重复的同类事件、失败或断线标签；也未见 NM 唤醒、扫描、完成、DHCP 开始/租约或激活。不能排除未记录的尝试或确认网络首次可用。

QMI 告警和目标能力两条 printk 相距 **7.707 ms**，均早于 PM exit。这个间隔不是 DMA 操作本身的耗时，更没有覆盖之后的 16 秒；journal 同两条只隔 408 µs，不能用聚集收件时间解释硬件过程。

### 12 月 16 日晚：拔掉全部外设后，认证前仍等约 16.4 秒

第二次 `deep` 实睡 39 分 32 秒。采集器在 +60 s 电池随访之后查询（观测点距 PM exit **60.252 s**）。两个回执均与电池记录摘要匹配，Mac 离线回放一致。下表按列出的各自时钟换算，均相对本轮对应的 PM exit，不将不同来源相减。

| 观测（单位 s） | DP-2 + U 盘夜测 | 仅内屏短测 |
|---|---:|---:|
| NetworkManager `LastScan`（BOOTTIME） | +16.366 | +16.409 |
| SME 尝试认证（journal 收件） | +16.387417 | +16.428674 |
| mac80211 最近关联（BOOTTIME） | +16.624484 | +16.636583 |
| supplicant CONNECTED（journal 收件） | +16.686048 | +16.679537 |
| IPv4 对象创建（近似） | +18.902 | +18.874 |

裸机同样有 14 个日志标签、9 个 printk 源时间。按 printk，L2 超时 −2.258877 s、PCIe link up −1.403818 s、QMI 延迟分配 −0.869744 s、目标能力 −0.862302 s；QMI 两条间隔 **7.442 ms**。authenticate +16.625372 s 至 associated +16.660615 s 相距 **35.243 ms**。按 journal，SME 到 CONNECTED 相距 **250.863 ms**。旧筛选在退出后同样未见重复、错误或断线标签，仍缺 NM 唤醒、扫描、完成、DHCP 和激活阶段。**这段认证前的等待不需要有坞才能出现**，但两次的相似时长不能证明是固定超时，也未测到首次可用网络。

### 认证前 16.4 秒落在哪里（2026-12-17，本机 journal，不新增挂起）

按两份电池回执的 boot 和两个 PM 边沿精确匹配，只重放已有 journal。下表是相对各自 PM exit 的 **journal 收件秒数**，不是射频事件时间。每格用斜线保留同一接口下相邻的两条记录，不合成一次操作；未记录国家代码、接口名或对端。

| supplicant 事件 | 带 DP-2 和 U 盘 | 裸机 |
|---|---:|---:|
| DRIVER / WORLD | +0.239409 / 0.239624 | +0.289816 / 0.290029 |
| STA 报 6 GHz 可用（在上面两条之间） | +0.239614 | +0.290009 |
| DRIVER / COUNTRY，第一对 | +7.477325 / 7.477963 | +7.526920 / 7.527437 |
| DRIVER / COUNTRY，第二对 | +16.384286 / 16.384896 | +16.424743 / 16.425182 |
| SME 尝试认证 | +16.387417 | +16.428674 |
| CONNECTED | +16.686048 | +16.679537 |
| DRIVER / COUNTRY，第三对 | +16.691144 / 16.691321 | +16.684333 / 16.684558 |

按每对第一条，WORLD → COUNTRY → COUNTRY 分别为 **7.238 + 8.907 s** 和 **7.237 + 8.898 s**。第二对首条到 SME 只有 3.131 / 3.931 ms。另有一对在 CONNECTED **之后**，不是认证前等待。两次 `LastScan` 分别落在 +16.366 / +16.409 s 附近，和等待结束相符，但它标记的是 NM 合并状态的变化，不能反推出扫描开始、持续时间、成功与否或次数。两轮相似不证明存在固定超时。

**为什么一对不是两次扫描。** 本机 [wpa_supplicant 2.12.2](https://w1.fi/releases/wpa_supplicant-2.12.2.tar.gz) 的 `src/drivers/driver_nl80211_event.c` 中，`process_global_event()` 对 wiphy 事件可遍历多个接口；`wpa_supplicant/events.c:5827` 中 `wpa_supplicant_update_channel_list()` 把通知记到最上层父接口。两轮中，WORLD 这对之间都分别有 P2P 设备和 STA 的 6 GHz 可用消息；每对同一进程、间隔 0.177–0.638 ms。与这种转发机制相符，但 journal 没有可据以合并的 netlink 序号。新增的阶段标签只取指定 STA；保留重复，绝不把 8 行数成 8 次重配。

**可以排除的直接解释。** 按 [v7.4-rc4](https://github.com/torvalds/linux/tree/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f) 源码：

- [ath12k/reg.c](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/net/wireless/ath/ath12k/reg.c#L969-L974) 设置 `REGULATORY_WIPHY_SELF_MANAGED`。cfg80211 [注册时](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/net/wireless/reg.c#L4170-L4174)禁用普通 beacon hint 和 Country IE，且 `sme.c:914` 的 Country IE 提示来自连接结果，不是扫描每个信标。这里 [self-managed 发布](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/net/wireless/reg.c#L3248-L3256)统一标为 DRIVER；这不能排除固件内部的 802.11d。
- `ath12k_mac_op_reconfig_complete()` 只在 `RESTART` **且**状态为 `RESTARTED` 时才会走重发国家码的分支，不是所有 resume 都执行。两窗口均无其前置的 `successfully recovered` 警告。把 16 s 直接归给这个调用没有依据。
- mac80211 的只读 `hwflags` 实机有 `SINGLE_SCAN_ON_ALL_BANDS`（`mac.c:14960`，单 radio 且三频段都存在）。`net/mac80211/scan.c:402,482` 不会按频段拆这一次提交；ath12k 未设 `WIPHY_FLAG_SPLIT_SCAN_6GHZ`。这既不限制多次提交，也不排除固件内部拆分。`Channel list changed: 6 GHz was enabled` 只说明 supplicant 新见到可用信道，发生在 WORLD 附近。两轮均未见 `wpas_trigger_6ghz_scan()` 的 INFO 行 `Triggering 6GHz-only scan`；不能把第二段直接称作 6 GHz 扫描。

**仍需区分。** 创建接口、固件 11d 通知和 STA 授权后都存在更新规则的路径（`mac.c:10904,7410`、`wmi.c:6928`、`core.c:1592`）。监管域通知也不等于信道表已写回固件：`ath12k_reg_update_chan_list(ar, true)` 排入 `regd_channel_update_work` 后即返回；worker 依状态可等 11d 和硬件扫描完成，和 `update_11d_work`、`regd_update_work` 共用单线程队列。等待上限各 20 s，非 7.24 或 8.90 s。无真实入队、完成和固件事件戳，不决定因果方向，不改监管域、扫描、工作队列或日志策略。

`665d67e` 的[阶段提取器](../scripts/denali-wifi-journal.py)新增四种固定标签：DRIVER 的 WORLD / COUNTRY、STA 看到 6 GHz 可用、请求 6 GHz 专扫。旧的 14 标签结果来自旧筛选，不能解释为没有监管域消息。以历史日志的 PM 和 supplicant 子集单独重放 `project()`，每轮新增 9 条（2+6+1+0）；不重查旧站点、不覆盖原回执。Surface 原生 `denali-wifi-recovery` 通过 15+9 项，含重复通知、错误来源、非目标接口和敏感字段排除。

### Gen 55 外屏夜

[12 月 18 日电源键唤醒](denali-platform-qualification.md#gen-55-外屏电池夜)后，按 journal 相对 exit，DRIVER/WORLD +0.262245、前两组 DRIVER/COUNTRY 首条 +7.498761、+16.401980 s，间隔 **7.236516 + 8.903219 s**。再过 5.964 ms 见 SME（+16.407944 s），+16.587218 s 关联、+16.609363 s CONNECTED。第三组 COUNTRY 始于 +16.614493 s。依然没有所选 NM 激活或 DHCP 标记，也无所选断线或错误。三种附件条件都见约 16.4 s 认证前等待；不等价于三次测得固件扫描时长或首次网络可用时刻。

### 手工查询与离线回放

只在机主已授权并完成[电池采样](denali-platform-qualification.md)后，在 Surface 本机终端执行。等 **+60 s 随访完成且采集器已退出**；不是挂起前准备命令，也不做成服务。使用未占用的私有输出文件；电池回执若为 root 专用，第一条 Python 命令须有相应读取权限。

```sh
umask 077
set -C
sudo python3 -IB scripts/denali-wifi-recovery.py /var/log/denali-bare-01.jsonl > wifi-01.json
sudo python3 -IB scripts/denali-wifi-recovery.py /var/log/denali-bare-01.jsonl --replay wifi-01.json
```

[脚本](../scripts/denali-wifi-recovery.py)先回放一轮 `deep`，检查 PM 边沿、计数、系统及双时钟。新格式要求 +60 s；最初 Gen 52 旧格式只有 +30 s，仍要求清醒满一分钟再查。向本地内核查询家族、接口、一次 station dump 和一次 IPv4 dump，用 `busctl --auto-start=no` 查当前设备的 `LastScan`；不扫描、不发网络探测包、不改连接或日志级别。`ath12k_mac_op_sta_statistics()` **可能向固件查询 RSSI**，故不得在待机测量窗口内轮询。只输出回执 SHA-256、时钟、时间戳及判读，不输出连接名称、对端、地址、原始包或日志。`--replay` 不打开套接字，校验原回执字节摘要并重新计算，不信任保存的结论。回执及摘要仍留在私下。

- [NetworkManager 1.58.1](https://github.com/NetworkManager/NetworkManager/blob/7406dfbcc35beed79bf2734e3e7376ead320bd99/src/core/devices/wifi/nm-device-wifi.c#L448-L490) 的 `LastScan` 是 BOOTTIME 毫秒，未设置为 −1。退出扫描状态时更新时间戳；尚无值时，**首次进入**也可赋值。状态合并了请求、D-Bus 请求完成后的 500 ms 保护窗口和 [supplicant 的扫描标记](https://github.com/NetworkManager/NetworkManager/blob/7406dfbcc35beed79bf2734e3e7376ead320bd99/src/core/supplicant/nm-supplicant-interface.c#L514-L542)，后者还可等 BSS 初始化。不能从差值里扣除固定 500 ms。若标记缺失、落在首分钟外或晚于关联，单独标记，不破坏关联与地址间的比较。
- `net/mac80211/sta_info.c` 在 `AUTH → ASSOC` 记录 `ktime_get_boottime_ns()`，`net/wireless/nl80211.c` 输出 `NL80211_STA_INFO_ASSOC_AT_BOOTTIME`。换算：`assoc_ns / 1e9 − (exit_mono + first_resume.boot_s − first_resume.mono_s)`。不能直接用 `connected time`，也不能减开机以来的墙钟时长。
- `net/ipv4/devinet.c` 的 `IFA_CACHEINFO.cstamp` 是 `(jiffies − INITIAL_JIFFIES) × 100 / HZ`，`tstamp` 可后续改变。用 `cstamp / 100 − exit_mono` **近似**，不再减去睡眠时长。受开机 tick 相位、百分之一秒量化及 journal 接收时延影响。接近 32 位计数回绕不做跨圈推断。
- 接口或 carrier 计数变化、跨 boot、额外睡眠、慢读、中断/截断的 dump、多站点或多地址等不作配对。无授权站点、无 IPv4、超过第一分钟、地址早于本次关联分别标记；保留独立有效项，禁止拼出时差。`flags=[]` 也不是可上网或电池夜合格的证明。

### 可选：仅从已有 journal 提取阶段

[阶段脚本](../scripts/denali-wifi-journal.py)与上面的内核标记查询相互独立。经机主允许，在同一 boot、同一轮采样结束后有 journal 读取权限时执行。沿用上面的私有输出和不覆盖设置；无需预先启动任何服务。

```sh
sudo python3 -IB scripts/denali-wifi-journal.py /var/log/denali-bare-01.jsonl > wifi-events-01.json
sudo python3 -IB scripts/denali-wifi-journal.py /var/log/denali-bare-01.jsonl --replay wifi-events-01.json
```

- 一次性在本机筛选内核、wpa_supplicant 和 NetworkManager 消息。核对原回执两个 PM 边沿（含 boot、单调与实时时戳），只留 entry 至 exit 后 60 秒内的事件。输出回执摘要、固定标签和相对微秒；不保存原始消息。查询超时、超过 4096 条匹配、PM 边沿缺失或冲突均失败。回放无须读 journal，不信任已保存的汇总。
- `events_us_from_pm_exit` 是 journald 处理消息时的单调时刻减 PM exit 的同类时刻，负值表示先于这个锚点记账。冻结期间积压的消息可能一起记账，**相邻日志间隔不等于硬件操作耗时**。重复、失败、断线和未见阶段单列；不跨尝试拼接。DHCP 新租约、地址冲突检测待定或冲突、地址创建和激活分别看。
- `printk_us_from_kernel_pm_exit` 仅用内核消息各自的源时间减 **内核** PM exit 源时间。[systemd 262.2](https://github.com/systemd/systemd/blob/v262.2/src/journal/journald-kmsg.c#L259-L269) 把同一 kmsg 数字写入 `_SOURCE_BOOTTIME_TIMESTAMP` 和 `_SOURCE_MONOTONIC_TIMESTAMP`；[rc4 printk](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/kernel/printk/printk.c#L2296) 取 `local_clock()`。二者不是独立交叉验证，也不能当作 nl80211 的 BOOTTIME。缺字段、两名不同值、倒序或 PM 跨度相差超过 1 s 就不报这条时间线。绝不把两列相减测延迟。
- 实机事后查 NM 日志级别为 **WARN**，而 `nm-manager.c` 的 wake、`nm-device-wifi.c` 的 supplicant 状态、`nm-dhcp-client.c` 的租约和 `nm-device.c` 的激活成功都是 INFO。不能从今天的级别倒推当时的配置。[wpa_supplicant 2.12.2](https://w1.fi/releases/wpa_supplicant-2.12.2.tar.gz) 的扫描开始/结果走 `wpa_msg_ctrl()`，不像 `CTRL-EVENT-CONNECTED` 的 `wpa_msg()` 还会走日志；**没见消息不等于没执行**。不调高等级、不开监听、不发探测包。
- 源码核对使用上述两份 nixpkgs 锁定的发布包，NM 1.58.1、wpa_supplicant 2.12.2 的 SHA-256（SRI）分别为 `sha256-Jihkz9GYEj0+Xb6Rk3RBuX7pBZ1tcS4aW/uxxUZo0U0=`、`sha256-aTVculQYsb7vuwqx3uhRathjsZq6uUKyJTW2zREwEsU=`。早先节选只覆盖四条平台消息；上表来自另一次对原 journal 的筛选，不是用节选推算的。

## 选板：不要直接把 3378 当成本机用的板数据

本机 PCI ID 和 subsystem ID 均为 `17cb:1107`。该轮恢复记录显示 `chip_id 0x2`、`board_id 0xff`、`fw_version 0x1103006c`、`WLAN.HMT.1.1.c7-00108-QCAH…`。`qmi.c` 在 `board_info_valid` 为假时也会赋默认 255；这是**驱动使用的值**，不是硬件校准来源证明。

[锁定 Linux rc4 源码](https://github.com/torvalds/linux/tree/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/net/wireless/ath/ath12k)的 `pci.c` 取 PCI 四元组，`wifi7/pci.c` 对 WCN7850 选 `ATH12K_BDF_SEARCH_BUS_AND_BOARD`。`qmi.c` 查询 SMBIOS、DT 和可选 ACPI 变体；本机 DT 未给 `qcom,calibration-variant`。`core.c` 的 BDF 查找顺序：

1. 在 `board-2.bin` 的 **BOARD** 记录按完整键（有 variant 时带上它）精确匹配。一个记录可有多条 NAME 共用同一 DATA。这里命中第三条别名，不是提取工具用作文件名的第一条：

   ```text
   bus=pci,vendor=17cb,device=1107,subsystem-vendor=17cb,subsystem-device=1107,qmi-chip-id=2,qmi-board-id=255
   ```

2. 再按不带 variant 的完整键查。这个分支**不改** subsystem 和 QMI board ID，不会把任意 ID 改成 255。
3. 两次都失败才走 API 1 `board.bin`。这里[打包的后备文件](../pkgs/wifi-board.nix)来自 `17cb:3378`、chip 2、board 255，与 [Fedora 参考](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/payload/sp11-wifi-board)的后备思路相同。Nix 包优先级**不会**把 API 1 提前到 API 2 之前。
4. **REGDB** 是另一项查找：完整键 → `bus=pci` → 独立 `regdb.bin`，不以板数据替代。`ath12k_qmi_event_load_bdf()` 先加载 REGDB 再加载 BDF。

`/run/current-system/firmware/ath12k/WCN7850/hw2.0/` 的公开 `.zst` 逐个用 `zstd -dc` 在内存解压再算 SHA-256。`firmware_class.path` 指向 root 管理的 `/run/surface/firmware`；普通用户无权核对该联合目录或当时的内核请求。下表是**公开文件及实际驱动算法的回放**，不是已读回固件内部或证明睡醒时加载了这些字节。

| 输入或查找结果 | 字节 | SHA-256 |
|---|---:|---|
| 20261124 `amss.bin` | 6090816 | `43aadfd3df887f27de74020273aee484bac6a31dd53068f91baf2a9b094d6a68` |
| `m3.bin` | 299660 | `0e72f44df7defc269fe92dcea25d4d409046c04b77d41c510c52879b3dfc1055` |
| 20261124 `board-2.bin` | 2431968 | `6a98237c743d864773a547e81e23f0c6dc721dcd7331926bee7381e2152e00fd` |
| 上游 main 对照 `board-2.bin` | 3055432 | `1480382c72a15c07bfd49881e50260150418f40459955662921e42198ec0d3ee` |
| API 2 本机键 | 88760 | `d4f92e9f11bc530d7287f346b96ad3f7e56e6ad6c12f2a0977b267a0ee274a6a` |
| API 2 参考 3378 / API 1 后备 | 88872 | `0ef5f6f3cb124f33c6de52371819ccd7c13763ceb86d476a178fd56e4cdc26a3` |
| API 2 `bus=pci` REGDB | 24310 | `ada3f31b2e57af3e7a9afd3eab7b26a8067a0132cbad3212e02bb3f1f218c459` |

[linux-firmware 20261124](https://gitlab.com/kernel-firmware/linux-firmware/-/tree/c46910a4cbd8332ac45205424c5383dfbcb99ac5/ath12k/WCN7850/hw2.0) → [12 月 16 日 main](https://gitlab.com/kernel-firmware/linux-firmware/-/tree/439daf499f3a8ecc7117f9737aa22e245c82902d/ath12k/WCN7850/hw2.0)：`board-2.bin` Git blob `086284c85a9666a9a8e3562c51f0953801ac8eed` → `bee90737d0dc8cb8a4ab48a26b242ae3ce7ef807`，BOARD 名称 69→82，REGDB 名称各 1。`amss.bin`、`m3.bin` 和表内三个查找结果不变。没有据此换板、改地区、推算出厂地址或更换固件的理由。

## 分开看三条警告

### WLAN 根端口 L2

`dw_pcie_suspend_noirq()` 是**挂起**路径，即使 journal 在唤醒时才集中收到内核输出。`LTSSM 0x11` 是取样时的 L0，非已到 L2_IDLE。`drivers/pci/pci.h` 的期限 10 ms，超时打印后清除错误，继续 `dw_pcie_stop_link()`、可选 deinit，置 `pci->suspended = true`。`qcom_pcie_suspend_noirq()` 在该分支尝试关 PCIe-MEM ICC，不是保持链路时的最低带宽分支。醒来有 Gen3 ×2 重训。这里没有测到整夜时钟、辅助电源或 ICC 状态，不能把告警解释成整夜 L0，也不应为消除告警而关 D3cold。

这条超时说明通过了软件 D3cold 准入，不说明一定关了 WLAN：唤醒许可与 D3cold PME 能力还决定是否跳过 pwrctrl。见[两级门控与对照测试](denali-resume-timeline.md#wlan-超时能反推出什么)。目前只增加清醒快照的四个只读权限，不修改任何唤醒源。

### `qmi dma allocation failed (7274496 B type 1)`

这是恢复时 WCN7850 的 `HOST_DDR_REGION_TYPE`。有一条可复现的**地址范围和分配阶数**解释，不需要假设整机 RAM 不够：

- 实机 PCI sysfs `dma_mask_bits=36`，但 `consistent_dma_mask_bits=32`，与 `ath12k/pci.c` 的 `dma_set_coherent_mask(..., DMA_BIT_MASK(32))` 一致。`dma_alloc_coherent()` 看后者。本机 PCI 端点无 `iommu_group`，DT 祖先未见 `iommu-map`、专用 `memory-region`；`soc@0` 的 `dma-ranges` 为自 0 起的恒等映射。以下按普通 direct DMA 推导，未动态跟踪实际分配后端。
- 同 boot `/proc/config.gz`、`/proc/zoneinfo`、`/sys/kernel/mm/cma`：页 4096 B，`DMA` 到 4 GiB，CMA 0 页，`DMA32` 空；`Normal` 从 PFN 1048576（4 GiB）开始，唯一 `linux,cma` 的 **32768 页 / 128 MiB 全部在这里**。即使 CMA 成功返回高页，`kernel/dma/direct.c` 的 `dma_coherent_ok()` 也会拒绝并释放；不能用全机 `CmaFree` 判断 WLAN 可分配量。
- `__dma_direct_alloc_pages()` 随后尝试 `alloc_pages_exact_nid()`。`mm/page_alloc.c` 先按 `get_order()` 申请整阶。`CONFIG_ARCH_FORCE_MAX_ORDER=10`，最多 1024 页（4 MiB）；7274496 B = 1776 页，需要 **order 11**。警告打印最后一次实际尝试的 `size`，若因 64 KiB 对齐曾多申请 `65536−4096` B，反推原始大小仍需要 order 11。以上两个限制在该模型下独立于碎片程度。
- `wifi7/hw.c` 的 `qmi_max_chunk_size=SZ_512K` 是**分配失败后**是否请求拆分的阈值，不是初始请求上限。大块失败时置 `target_mem_delayed`、释放、返回 `-EAGAIN`；外层清理并将这一路转成 0，以便给固件回空段表。延迟响应只特判错误码为 0 的失败回复；传输错误、真实拒绝和 ≤512 KiB 分配失败不能吞掉。之后 `FW_MEM_READY → ath12k_qmi_event_load_bdf → request_target_cap` 才打印本轮见到的 chip/board 和固件版本，说明这轮已越过等待内存阶段。**没有**实际重试次数、分块表或用时。

[回放](../tests/denali-wcn7850-qmi.py)提取锁定源码的 `get_order()`、`alloc_order_allowed()`、direct DMA 校验及选择、QMI 分配/释放/响应函数；[边界替身](../tests/denali-wcn7850-qmi.c)只模拟页供应、总线和 QMI 传输等。高 CMA + 最理想低区 buddy 仍触发拆分；合成的 13 × 512 KiB + 448 KiB 可恢复并复用。可寻址的低 CMA 对照允许一次大块及未对齐再分配。也检查部分成功后清理、重复清理、小块失败、传输/固件错误。**不**为消除告警提高 DMA 掩码、移动全局 CMA、禁用保护或修改基线；这条警告在 PM exit 前，不能解释其后全部 16.6 s。

### `hwmon … parent phy0 should not be sleeping`

`ath12k_core_resume_early()` 上电，`ath12k_core_resume()` 在适用的 OFF 状态等待 `restart_completed`；已完成首次固件启动时，新的 `FW_READY` 可进入 `restart_work`。`ath12k_core_reconfigure_on_crash()` 也供这条重建路径使用，函数名不等于发生了崩溃。它先 `ath12k_thermal_unregister()`，重建经 `ath12k_core_pdev_create()` 再注册 cooling device 和以 wiphy 为父的 hwmon。`drivers/base/power/main.c:device_pm_add()` 若见 `parent->power.is_prepared` 会告警，随后仍加入 PM 列表。该标志不是“温度已失控”或“父设备整晚未睡”。醒后在 `phy0` 下有一个 hwmon，系统有一个 ath12k cooling device；仍需多轮核对注册数量、温度读回及失败恢复，不能删除温控或单纯屏蔽日志。

## 从空白环境复现与下一步

用本仓库和 `flake.lock` 的公开依赖即可做以下**不访问硬件**的检查。`wifi-board.nix` 固定 Qualcomm `ath12k-bdencoder` 提取后备文件；[选板检查](../tests/denali-wcn7850-board.py)直接编译 `core.c` 的查找代码，覆盖原键、未知 variant、3378、缺失 subsystem、缺失 board ID 及独立 REGDB。无需 MSI、旧系统、旧安装盘、私人回执或导出任何地址。硬件测量另按本机部署和电池流程授权。

```sh
python3 -IB tests/denali-wifi-recovery.py
python3 -IB tests/denali-wifi-journal.py
nix build --no-link -L --max-jobs 1 --cores 2 \
  .#checks.aarch64-linux.denali-wcn7850-board \
  .#checks.aarch64-linux.denali-wcn7850-qmi \
  .#checks.aarch64-linux.denali-wifi-recovery
```

Mac 的两版公开容器回放、直接 DMA/QMI 合成回放、Clang ASan/UBSan、[15 项时钟、D-Bus 和 netlink 用例](../tests/denali-wifi-recovery.py)、[8 项合成日志测试](../tests/denali-wifi-journal.py)、旧回执加实机标记离线复算、三个 Nix check 求值已过。Surface 上以硬件仓库 `92f32e5` 原生 AArch64 构建这三个检查成功；六个查找结果、拆分回放和 23 项用例通过，不代表实机固件传输或新电池周期。12 月 16 日重查官方标签仍为 v7.3、v7.4-rc7、next-20261215，稳定系列 v7.3.9。`wireless` `08d0d57c8b4e` 的 `qmi.c`、`thermal.c`、`core.c` 与 rc4/rc7 一致。`ath/ath` for-next `6c17058df513`、`wireless-next` `7aee823b8369` 这三文件与 next-20261215 一致：thermal 不变，非固定区的 `alloc_chunk` 和响应函数不变，`alloc_target_mem_chunk` 只在不支持的类型清零 size，不是对 type 1 的修复。

下一轮沿用同一 Wi-Fi/蓝牙配置，不为此单独挂起。取得机主许可后只按同一 boot、接口与 PM exit 单调时间窗核对认证、关联、supplicant 完成、DHCP、NetworkManager 激活；分开记录重试、旧租约、地址冲突检测和实际应用首次成功。蓝牙配对回连、USB-C、NVMe、FullIO 及离电功耗仍独立验收。
