# Denali OLED：把最后一次触控恢复机会留给开盖（2026-12-17）

**两项都是离线对照，不是日用修复。** 只在 `checks.aarch64-linux` 构建。Gen 52 / 55 仍用 [OFF 冷初始化和 OLED 门控](denali-oled-resume-candidate.md#what-changes)，不安装开盖观察器，不改唤醒源、桌面或输入设备。没有为此睡眠、操作盖子、采集输入、重绑驱动或启动新系统。

## 哪些是实机证据

[已完成周期的投影](denali-resume-timeline.md#触控窗口)只用各自 PM exit 附近的日志。下表用 journal 收件时刻，相对 exit，单位秒。开盖记录不是物理动作时间，DRM enabled 不是盖子状态。

| 12 月 7 日 Gen 30 | 本轮首个 A1 response 0 等待超时 | 第二次派发 | 第三次派发 | 末次失败 | 开盖记录 | 初始化 |
|---|---:|---:|---:|---:|---:|---:|
| S1，带 DP-2 | 1.309 | 61.238 | — | — | 60.266 | 62.211 |
| W1，带 DP-2 | 1.243 | 31.423 | — | — | 30.451 | 32.383 |
| 仅内屏 1 | 1.264 | 1.770 | 4.227 | 6.185 | 8.181 | 未见 |
| 仅内屏 2 | 1.094 | 1.600 | 4.054 | 6.013 | 33.007 | 未见 |

- 前两轮已在等 OLED；后两轮派发时 OLED 被视为已启用。核过[同 boot 保存的状态](denali-long-sleep-plan.md#仅内屏对照唤醒与闪屏拆开2026-12-07)及校验和：成功/失败 `2/0 → 3/0 → 4/0`，两次返回时 logind 都报合盖、未接坞、已离电。第一轮触控窗口被下一周期裁到 +17.133 s，第二轮到 +90 s。
- **旧配置是 `pm_sleep_mode=sleep`，不是现在的 `off`。** 后续手指检查前后留下的两份计数都为 `feedback-a1`、`mode_enabled=0`，HEAT/输出各 250，11 次硬件恢复、3 成功、8 失败、3 次面板复位、3 次 SLEEP ACK 和 3 次 warm wake，host fault 与两种 PM fallback 均为 0。限定该 boot 截至检查时的精确内核 SPI 消息也有 3 次初始化、8 次 A1 等待超时和 3 次复位。计数文件本身无 boot ID，不能逐次分配 ACK。第一轮仅内屏有复位通知，第二轮未见。按代码，若上次已失败且 `mode_enabled=0`，即使配置 `sleep`，下一次也不会发 SLEEP，恢复可走冷路径。**这不是两次现行 OFF 路径复现。**
- 12 月 13 日曾有 ON 应答而无新 HEAT，现行主机已在 `flakes` `80acc66` 关闭保留模式。Gen 52 的两轮均见初始化，没见这里的连续 A1 失败。不能从控制器初始化推断首个有效 HEAT，更不能从 HEAT 推断可用手指输入。

## 对照一：一个重试只派发一次

日用 [DRM follower](../pkgs/patches/denali-mshw0485-panel-retry.patch) 与 worker 共用[状态](../pkgs/denali-panel-retry.h)。`panel.pending` 表示一次重试还没进入初始化，不等于 workqueue 的 PENDING 位。rc4 `kernel/workqueue.c:process_one_work()` 在调用 `worker->current_func(work)` **之前**就以 `set_work_pool_and_clear_pending()` 清位。这时若发生一次 OLED disable → enable，worker 尚未拿到 `io_lock` 和 `panel_lock`，follower 仍可看到 pending，重新排同一个 work。第一次调用即使成功、遇到致命错误或用完第三次，已排的调用仍可开始初始化。这是顺序执行两次，不要求两个 worker 同时读写 SPI。

[独占派发补丁](../pkgs/patches/denali-mshw0485-retry-claim.patch)把 `claimed` 从做出排队决定一直保留到 worker 在锁内复核。屏幕再次熄灭不会提早交还；派发时若仍熄灭，交还但保留 pending。暂停清两项。普通非 A1 重试不依赖显示。

[重放](../tests/denali-touch-retry.c)枚举直接排队/先等 OLED、四个脉冲时机、第二次的两种终局及第三次的三种终局。日用 **10/40** 组额外派发，独占版 **0/40**。这是人为选定的交错，**不是 25% 故障率**。历史日志不能证明在出队到加锁间真有一次屏幕脉冲。也没有证明所有 IRQ、入队失败、取消和停止竞争均已覆盖。

## 对照二：只有最后一次才考虑盖子

[第二份补丁](../pkgs/patches/denali-mshw0485-lid-retry.patch)以独占版而非日用为对照。仅在非 5G Denali OLED、X1E80100、OFF 模式下注册[被动观察器](../pkgs/denali-lid-retry.h)。

1. 第一、二次仍走原逻辑。必须是真正的 resume 链，首个 HEAT 前连续两次 `feedback-a1` 的 response 0 等待 `-ETIMEDOUT`，没有致命错误，且还有第三次预算。冷启动、挂起失败回退、混合错误、`set-feature05`、初始化成功后即使早于 HEAT 的 IRQ 复位或主机故障，都不能使用额外的合盖等待。不增加硬件尝试。
2. 只认 `BUS_HOST`、`EV_SW`、`SW_LID`、平台父节点恰为 `/gpio-keys` 且兼容 `gpio-keys`，排除 `SW_TABLET_MODE`。旧对照 `18091a1` **不能用**：把 `of_node_full_name()` 当成绝对路径，早期模拟也错用了绝对路径。实际 DTB 版本 17，`fdt_get_name()` 给出 `gpio-keys`，`drivers/of/fdt.c:populate_node()` 将这个分量复制到 `full_name`；`%pOF` 则另行拼接祖先。`d499960` 改为 `of_find_node_by_path()` 后比较节点身份并释放引用，同名子树不能替代。真实设备声明的 type/code 为 5/0，SAM 平板开关另属一台输入设备。不能由此识别键盘折回或拆下。
3. `passive_observer` 句柄不增加 `dev->users`、不启动底层硬件。没有 filter，不独占、不转发或保存按键。注册失败、找不到源、句柄未开、没有 ready 的普通输入用户、已有 grab 或已开盖时沿用 OLED 逻辑。重复匹配不会取代已连接句柄。只有在最后一次派发时才经 RCU 迭代句柄，在 `event_lock` 下读内核的 `dev->sw`，不依赖观察器收到最初状态或重复上报。
4. 若仍合盖，在释放 `event_lock` 前交还 claim，保留 pending。有效开盖、`.start`（包括释放 grab 或解除 inhibit）和断开只请求复核，不能凭空创造重试。若 OLED 仍暗，继续等 OLED；若重新合盖，派发时再次核对。没有建立 GPIO 报告、DRM 与 SPI 之间的硬件原子性。
5. **防止永久遗失**：grab 可独占投递；inhibit 会在更新 bitmap 前丢弃事件；filter 则可在 bitmap 已变后吞掉通知，再次上报相同值不会重新投递。最后一个普通用户关闭也不保证通知此观察器。因此首次在 OLED 亮时保留该次重试只挂一个 60 s 普通内核定时器，不轮询、不重置期限。到期只解除额外的盖子条件，仍需 OLED 和剩余预算，仍用原 500 ms 延迟。60 s 是覆盖上述两次仅内屏间隔的**实验参数**，不是时间保证；合盖更久仍可能在开盖前耗尽，开盖事件丢失也可能造成近一分钟的不可用。等待时没有新增关电动作，不能声称省电。

`io_lock → 输入 event_lock → panel_lock` 只在 worker 复核时嵌套。输入回调不等互斥锁、不做 SPI；DRM 回调和定时器只取 IRQ 安全的 `panel_lock`。在 probe 最后一个可失败步骤之后注册；暂停先关排队入口，放开自旋锁，再同步删定时器（移除用 `timer_shutdown_sync`），禁用 IRQ、排空 worker。移除在释放 `io_lock` 后注销 handler。断开时注销句柄并等 RCU 读者退出，再请求复核。没有设置唤醒闹钟或改 GPIO 唤醒权限。仍须独立复核并发注销、设备强制清零 `handle->open` 与关闭的交错、定时器和 IRQ 生命周期；模型不是 lockdep、RCU 压测或硬件验证。

## 离线复核

在原生 AArch64、接外电且内存充足时，使用含 `d499960` 的 `surface.nix` 及仓库锁，不需私有日志、固件、输入设备或安装介质：

```bash
cd ~/Repos/surface.nix
for check in denali-panel-retry denali-touch-retry-claim denali-touch-lid denali-pen-bridge; do
  out=$(nix build --no-link --print-out-paths -L --max-jobs 1 --cores 2 \
    --no-write-lock-file ".#checks.aarch64-linux.$check") || exit 1
  case "$check" in denali-touch-*) sha256sum "$out";; esac
done
```

- [固定源码](../flake.nix)：[geocausa production-v1](https://github.com/geocausa/SP11X1e-touchscreen/tree/1cb0ce2b3cc95821433410081b6cbba634eddc41/production-v1) `sha256-5kmgoD1n1AVCr2vt1oBsDsFkOf552lnyLU8h9/Alz5A=`，叠加 regulator、transport、A1 诊断、panel-retry 和可选 pen。日用 [rc4 内核](../pkgs/surface-mainline.nix)及相同 [OLED DTB](../pkgs/denali-touch-panel-dtb.nix) `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379`。仅检查派生应用额外补丁，GNU patch 零 fuzz。12 月 17 日复核 v7.4-rc7 和 next-20261216：出队清位仍在调用之前；所查输入投递/开关/生命周期、GPIO 状态重报、DRM follower 启停及延迟入队函数与 rc4 一致，不代表整棵树相同。
- [Nix 对照](../pkgs/denali-touch-retry-check.nix)校验源码和 DTB、原生 Kbuild `W=1`，中间输出各仅一个 AArch64 REL `mshw0485_touch.o`，最终输出为四行 `sha256sum`（手指对照、候选，再笔对照、候选），不输出 `.ko`。手指执行[源码抽取](../tests/denali-touch-retry.py)和[开盖用例](../tests/denali-touch-lid.c)，笔只做编译/差异和独立桥接检查。输入投递、去重、抑制和部分 OF 查找用真实内核函数；[硬件和注册边界](../tests/denali-touch-input.h)、RCU、时钟、中断、定时器、结果和锁调度均模拟。

| 原生检查 | 手指字节 | 笔字节 | 四行清单 SHA-256 |
|---|---:|---:|---|
| 独占 vs 日用 | 55952 → 55680 | 64728 → 64112 | `b2c4d5c48e04bdcff8bbce0805407f7c5e0c784909ad2b886eefb7eb89f01116` |
| 开盖 vs 独占 | 55680 → 60296 | 64112 → 69200 | `43c16bb6439175a1e5335464aef1d0d6fb69125d89dbcc60d32b1653d7f6bcfa` |

512 组来源、12 组主机/模式、14 种不等待、13 种保留后释放、4 种挂起/移除顺序通过。另在 Mac 对独占版的 9 个反例及开盖版的 24 个反例均触发断言，含旧 OF 名称、只比末级名称、漏释放、主动打开、吞掉开盖、错误分类、延长期限和未排空。日用内核、原生手指及笔包的 derivation 均未改变。

**下一步先观察，不进入普通启动。** 只有将来机主本就要做的正常周期才核对实际配置、是否新发连续 A1、开盖、初始化、首个 HEAT 和真实手指输入。没有现行故障证据不为此复刻旧试验；优先完成[两晚裸机电池对照](denali-platform-qualification.md#两晚独立对照)。
