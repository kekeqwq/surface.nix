# Denali 清醒意外复位：取证与下一步

2026-12-09：独立于 `deep` 早醒和电池耗电。旧 boot 于本地 17:29:31.658 最后落盘，未留正常重启序列；同版 ACWake 约 17:30 重新启动。完整私有 journal、pstore 清单和哈希在 `~/.local/state/denali-sleep/dec09-unexpected-reboot.Cv5ynpYr/evidence/`。[时间线与时钟限制](denali-battery-standby-next-round.md#12-月-9-日下午意外重启独立事件)。没有已知原因，也没有依据做故障修复或要求压力复现。

## 2026-12-10：关机请求后很快再次启动（独立事件）

本地 02:00:13.784 `sudo` 执行 `/run/current-system/sw/bin/poweroff`，02:00:13.799 logind 记录 `System is powering down`；旧 boot `9fc676d0…` 最后保留的日志在 02:00:14.315，未见最终断电记录。新 boot `bfd9267d…` 的内核启动时间约 02:00:29；本轮单调日志显示约 6 h 9 min 后才切根，与机主 08:09 解锁相符。机主下命令后即离开，未观察中间状态。无法区分关机末段复位与短暂掉电后立即来电，也不能据此认定正常关机后会自行开机。与 12 月 9 日清醒复位分开，不主动复现。已校验的私有证据在 Surface `~/.local/state/denali-sleep/dec10-boot.txTNkXLB/`。

路由器接收器仍仅接收 `192.168.2.219`；观察时 Surface 已获租约 `192.168.2.116`，路由器最后保存的包为旧地址 01:50:39（本地时间），没有覆盖关机尾段。旧包仍在，但当前镜像不具备 DHCP 地址变更容错；不能把缺少新包当作机器掉电的证据。不在本轮更改路由器或转发服务。若继续使用镜像，应把设备认证与 DHCP 地址分离，并用独立标记验证收包及失联检测；不要仅放开整个网段的未认证日志。

## 原机只读审计

- 日志已是 `Storage=persistent`，落在 ZFS 上；没有明确设置 `SyncIntervalSec`。这保留已经写出的历史，不能保证突发中断前的最后消息。缩短同步周期会增加写盘并影响待机耗电对照，不作为首选、不为了本次事故强制 flush。
- `CONFIG_EFI_VARS_PSTORE=y` 且 `CONFIG_EFI_VARS_PSTORE_DEFAULT_DISABLE=y`，运行时 `pstore_disable=Y`。锁定 `drivers/firmware/efi/efi-pstore.c` 的后端只注册 `PSTORE_FLAGS_DMESG`，写的是 `LINUX_EFI_CRASH_GUID` 的**非易失 EFI 变量**（默认每记录 1024 B，不等于总空间限制）。空 pstore 不能排除 panic。不盲开：需要先确认固件写变量安全、其他后端占用情况和可逆配置；不以人为 panic 作为本轮门槛，不更改 EFI 变量或启动项。
- 有 `CONFIG_PSTORE_RAM=m`，但 live DT 无 ramoops 预留。`tme-crash-dump` 不是可供 Linux 擅用的区域；不借用、不发固件命令。ramoops 即使另做受审查的预留，也只能覆盖固件保留该内存的复位，不覆盖掉电。
- 当前 `RuntimeWatchdogUSec=0`；`RebootWatchdogUSec=10min` 不说明正常运行中看门狗触发。`panic`、`panic_on_oops`、`softlockup_panic` 均为 0。不为取证开启或改动这些触发规则。
- `CONFIG_NETCONSOLE=m`，支持动态目标但未加载。当前只有 WLAN（对端走 Tailscale 不等于内核 netpoll 路径）。不假定 Wi-Fi 或 VPN 能在故障上下文传包，不开网络日志端口也不广播私有日志。

## 首选：独立有线接收，验证普通消息即可

若机主方便接一个**已知可用的有线网卡**，选同一可信局域网中不会跟着 Surface 休眠的接收端。先确认网卡驱动/链路支持 netpoll、固定目标地址与目的 MAC，接收端只在该私有链接接收，限制入口和容量，日志留在本地私有目录。仅运行时设独立目标，不改默认路由、不改正常 UKI；送一条无私有信息的普通诊断标记，核对接收与两端时间，确认撤除目标后不再收到。不强制重启或触发 panic。记录仅作**清醒时**取证；做电池对照前撤掉 USB 网卡和抓取，恢复原拓扑。内核没有机会输出、网络先断、UDP 丢包时仍可无最后一条，不得据此排除任何复位类别。

## 已停用接收的 Wi-Fi 路径：OpenWrt 用户态日志副本

机主要求撤销后，已在 OpenWrt 停止临时接收器并核对 UDP 15514 不再监听；旧日志先归档并写入 SHA256。Surface 的 `flakes/hosts/surface/default.nix` 已在本地与对端移除镜像模块导入并通过普通 `nixos-rebuild switch` 部署；原 boot `bfd9267d…` 中用 `systemctl show` 验证镜像 `LoadState=not-found`、`ActiveState=inactive`，内核仍为 `7.4.0-rc4-Surface-ACWake`。保留原机 journal 和事故证据。

已用严格主机密钥校验只读检查 LAN 路由器 `192.168.2.1`：Cudy TR3000、OpenWrt SNAPSHOT `r38509-e91b8b7413`；只有默认的 `logd`/`logread`，`logread -r` 是发往远端，`ubus log` 只有本机读取/写入接口，未发现运行中的 syslog 监听或 `syslog-ng`/`rsyslogd`。可在机主同意后仅启用一个 LAN 地址上的接收器、限制入口与文件容量。先用无敏感内容的唯一标记验证 Surface Wi-Fi → 路由器；日志不暴露到 WAN，不改路由、默认防火墙或 SSH。低频日志先放有上限的 `/tmp`，可以跨 Surface 重启，但不能跨路由器重启。长期留存优先外部存储，不持续写路由器闪存。Surface 仅转发必要日志，不把路由器 root 凭据交给 Surface。机主授权后，已用原生 AArch64 Go、禁 CGO 编译仓库中的 `scripts/denali-reset-lan-receiver.go`，不装路由器包。OpenWrt `/tmp/denali-reset-lan/receiver` 以 `nobody` 运行，只绑定 LAN `192.168.2.1:15514/udp`，仅接受 Surface 现地址 `192.168.2.219`（DHCP 换地址需重配）；数据在 `/tmp/denali-reset-lan/data/kernel.jsonl`、两份各最多 4 MiB，50 包/秒限流，解绑重启即清。通过 Surface Wi-Fi 测试标记 `denali-wifi-probe-c3b3bf6f5ee131d0` 已实收。接收器达到 4 MiB 后轮替到 `.1` 并覆盖上一份，合计上限 8 MiB；同一个 AArch64 二进制已在隔离的回环端口验证满文件轮转。Surface 暂时运行临时 `denali-reset-kernel-mirror.service`；`flakes` `8db102f` 将同一转发器迁入 `hosts/surface/reset-lan-{mirror.nix,forward.py}`，开机自动启动、冲突停掉临时服务、无 72 h 时限。整机已离线构建，内核和设备树与当前启动一致。机主授权后普通 switch 已成功并核验 UKI；同一 boot 中新服务 `active/enabled`，旧临时服务 `inactive`，路由器在 21:44:14 收到新服务的 ready 标记。开机自启已配置，未人为重启验证。本方案使用受限 JSONL 接收而非通用 syslog 守护进程，无路由、防火墙、SSH 或持久服务变动。停止接收时使用 `start-stop-daemon -K -p /tmp/denali-reset-lan/pid -x /tmp/denali-reset-lan/receiver`，先保留所需日志再清理目录。

这条路径是用户态的远程日志副本，不是 panic 通道；Wi-Fi 或转发进程先断就没有最后消息。复发时先保留现场时刻、是否插电和当时正在做什么，再读 boot ID、上次最后消息、下次首次启动及 pstore，勿在第一轮取证时重启或混改驱动。不要用外电/离电 `deep` 去复现一个发生于清醒的事件。
