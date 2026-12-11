# Denali / OpenZFS 7.4 上游核查（2026-12-10）

只读调查：未更改内核、OpenZFS pin、initrd、UKI、root pool 或救援链。Surface 实机 `uname -r` 为 `7.4.0-rc4-Surface-ACWake`，`zfs version` 为用户态与内核模块 `2.4.99-1`，来源见 [`pkgs/openzfs-mainline.nix`](../pkgs/openzfs-mainline.nix)。

## 已进开发主线，尚不是正式 7.4 支持

[PR #19507](https://github.com/openzfs/zfs/pull/19507) 于 12 月 4 日关闭，API `merged=false`。但该 PR 中的六项改动都在上游 `master` 出现：将 PR 和上游提交的 `.patch` 按对下载并运行 `git patch-id --stable`，六对逐项一致。实际 pin 是 PR 末项的提交，不是 master 的同内容 SHA。

| PR 提交 | master 提交 | 改动 |
|---|---|---|
| `a6a5a4d49` | `b9646d874` | ARC 使用 SPL reclaim thread 检查 |
| `9cd78541e` | `8731b73dc` | `PG_private` 移除适配 |
| `d24051935` | `e0be253aa` | 显式包含 `linux/umh.h` |
| `5670081d8` | `18563f293` | `PageWriteback()` 适配 |
| `41096c296` | `af02225b3` | `zidmap_t` const |
| `0d51cb602` | `d73c359cd` | VFS `mnt_idmap` const |

`git ls-remote` 核对上游 `master` 为 `03a489c79c1e6c04028f59bf5397946f6db5e8a5`、`zfs-2.4-release` 为 `443d76f01410fe4e9365039b6950292a6a1d6119`；两者 `META` 都仍是 `Linux-Maximum: 7.3`。[最新正式版 2.4.5](https://github.com/openzfs/zfs/releases/tag/zfs-2.4.5) 声明 Linux 4.18–7.3；PR 描述有 7.4-rc4 的 ZTS 报告，但不等同于正式版支持或通过本机 AArch64 ZFS root 验收。评论讨论过发行版回移，没有据此认定官方 2.4.x 支持 7.4。

## 对本机稳定性的意义

这六项适配已经运行在本机。仅因上游收录而换 pin，不会新增这六项功能；新 pin 其余差异须单独审查。例：[master `206773441490`](https://github.com/openzfs/zfs/commit/206773441490e1833115eda42766ae0a35a3f3f4) 修的是 **ZFS 池因 I/O 故障暂停**后，`zpool clear` 重试 I/O 再失败导致的卡死，不是 Linux 挂起/恢复。当前没有证据将清醒复位、`poweroff` 后重新启动、历史 ZFS 根挂载顺序异常或待机高耗电归到这个缺陷。先保持现有可恢复组合；只有发现匹配本机故障的具体修复，或有正式支持且值得采用的版本，才另做兼容性与恢复审查。
