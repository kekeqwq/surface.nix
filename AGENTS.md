# Surface 项目约束

## 仓库归属与测试工作流

- 本机和 Surface 的 `~/Repos` 下，Surface 项目只保留 `surface.nix` 和 `flakes` 两个仓库目录。不为测试、合并或发布额外创建项目副本、Git worktree 或 Git 分支。只在既有主分支（`surface.nix` 的 `main`、`flakes` 的 `master`）上工作，不覆盖未提交的工作。

- 本地开发在 `~/Repos/surface.nix` 进行。Surface 硬件适配（内核、补丁、设备树、驱动、硬件固件集成和诊断）维护在这里。新硬件实验默认显式启用，不替换普通启动基线。
- Surface 实例的系统配置（分区和文件系统、用户、权限、主机身份、系统配置组合）放在 `~/Repos/flakes/hosts/surface/`，不放进硬件 flake。共用配置仍遵守 `flakes` 的分层规则，不把 Surface 私有规则推广到其他实例。
- 先在本地修改代码和 Nix 表达式，再同步两个仓库的对应源码及 `flakes` 的 `surface` 输入锁到对端 Surface。对端不作为源码的唯一副本；不得用同步覆盖无关变更。
- Surface 已有稳定的日用基线。此后日常部署和回归统一在 Surface 的 `~/Repos/flakes` 运行 `sudo nixos-rebuild switch --flake .#surface`，使用原生 AArch64。启用或关闭实验也用 Nix 表达式和锁定输入；不要另造临时消费 flake、测试目录、命令行 input override、手工 UKI 或一次性启动项。正常的私有固件 UKI 仍由普通部署流程生成。内核、设备树等启动期变更在普通重启后验收。
- Surface 重启后 DHCP 可能更换 IP。先检查上次地址，必要时自行扫描 `192.168.2.0/24`；这只是发现范围，不限制 SSH 来源网段。使用已固定的 SSH 主机密钥验证 Surface 身份，以非交互方式连接 `keke@<IP>`，无需密码或客户端密钥。不要求用户查 IP，不关闭严格主机密钥校验，不改变路由器配置。

- 通过 SSH 部署需要用户确认 sudo 时，在用户**当前 Rex 会话**用 `rex window new` 开认证标签页，以 `ssh -t` 严格校验已固定的主机密钥。若 `rex` 不在 PATH，优先用 `$REX_BIN_DIR/rex`。不要启动 macOS Terminal 或 tmux 弹窗；已有部署正在运行时先确认状态，不重复启动。用户直接在标签页输入密码或在目标机器上触摸 Key；密码不经聊天、命令参数或 `rex send`。

## 可复现性与本地安装介质

- 每项硬件适配都要说明如何从空白存储复现：代码和公开依赖来自仓库与锁定版本，不能依赖旧系统、旧 U 盘、个人目录、手工试验残留或未记录的二进制文件。记录来源、版本、生成或提取命令、输入输出哈希和已验证的机型/范围；缺少必要输入时明确报错，不静默回退到旧文件。
- Surface Live ISO 只在本地构建和检查，不走 CI、公开制品或远程缓存。当前手工提供的固件来源只需一份用户自行下载的官方 MSI；以命令行指定路径，离线提取允许的文件，记入清单。已实测哈希用于识别，不锁死 MSI 版本；其它 MSI 应警告未经测试，但缺文件、格式错误、已知包内容不匹配仍必须失败。
- 正式新装时，先查 `flakes` 实际锁定的 `nixos-unstable-small` 提交和 `config.system.nixos.release`，明确记录新实例的 `system.stateVersion` 选择；不把分支名、分支最新头或它们的版本号当作现有实例的兼容基线。重建、升级和回归不得顺手修改已部署实例的 `stateVersion`。
- 私有固件、自用 ISO 和含私有固件的 UKI 保存在 Nix store 之外，不进 Git 或公开缓存。Live 环境应能从自用介质提供固件，安装时在生成目标 UKI 前将其部署到目标根分区。镜像结构校验、已有系统固件 A/B 和空白盘首启是不同验收层级，分别记录；未做空白盘安装不得宣称已验收。

## 上游内核更新与补丁维护

- 每次准备重新构建 Surface 内核（含 FullIO 实验）前，用 `git ls-remote --tags --refs` 同时检查 kernel.org 的 `https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git`（mainline 正式版与 RC）和 `https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git`（linux-next 集成标签）。需要稳定分支修复时，也查官方 `stable/linux.git`；必要时检查相关子系统树和邮件列表，区分已发布、已合入待集成和仅提议。拉取失败要明示，不把“未查到”当作“没有更新”。
- 比较候选实际包含的提交与当前 pin，不按日期或 RC 编号选胜者：mainline RC 是主线发布候选，linux-next 集成了尚未进入主线的子系统变更，新 mainline RC 不一定包含当前 next 所需补丁。优先选择保有 Surface 必需功能和恢复能力、包含实际所需修复且回归风险较低的基线；必要时在当前基线上择取已经核实的上游修复，或把候选留作单独对照。重点比较 Surface/Qualcomm、SoundWire/ASoC、显示、触控、休眠及启动；记录日期、各候选标签、关键提交和选择理由。没有实际收益或有未解决回归时不盲升。有合适更新就主动推进，不等用户逐次批准。
- 逐个核对本地补丁与上游实现，确认语义、适用机型及边界条件等价后删除冗余补丁，并重整仍有必要的补丁。仅凭标题相似、能够反向应用或邮件列表已发补丁，不认定已合入。
- 升级时同步更新源标签、哈希、内核/模块版本及受影响配置，验证补丁栈、DTB/模块和原生 AArch64 构建；做好恢复预检后按普通 `nixos-rebuild switch --flake .#surface` 部署，保留最近已知可用代和独立救援入口。更新项目 pin 不等于向上游仓库推送或发布任何镜像、私有固件或日志。
