# Denali：绕过 ADSP 命令的 USB-C 硬断开

不以 Windows 对照或微软提供接口为前置条件。先做可逆的**电气断开**：让外置 USB-C 测试开关断开两根 CC、VBUS 和数据通路，不再请求 Surface 固件接受私有命令。关键判别点是 **Surface 侧**：在坞仍插在夹具上的情况下，CC 消失后，Surface 自己的插座是否撤掉 VBUS？如果只有下游掉电，说明夹具能隔离负载，但没有证明 Surface 停止供电。两侧要分开量。

这是夹具方案，不是已经实现的裸口控制。手机如果绕过夹具直接插进原生母座，不受这个方案保护。不要把仅断 VBUS 的 USB 开关、`uhubctl`、USB 数据阻断器或 retimer GPIO 代替这个实验。

## 第一关：清醒、单口、带负载、硬断和恢复

- 可用夹具：**MCCI Model 3142**。公共插头接 Surface，对应 J3 或 J4 接已确认无额外电源、不会回供的 5 V USB 负载；首次用低功率 USB 设备或无源坞，留在链路中，不能拿有根文件系统或未卸载的盘起步。磁吸电源保持原样，不接 USB-C 充电器。夹具 Micro-B 控制口由独立控制机供电，**不能**插进被测 Surface 的两个口。两只夹具也不能共用同一条被切的控制链。留出足够机械空间，不强行并排插接或拉扯接口。
- 夹具的 `port 0` 真正断开链路，`port` 只能回读选择。其 `volts` 为**公共插头侧**电压；确认测试接法正确，外部不供电的记录仪放在**负载侧**，需要完整电气时序时在两侧都放记录仪。夹具日志是间隔采样，不能排除两次采样之间的瞬态。先确认原本能供电和枚举，USB 2.0 注意插头方向；测量前固定接线，整个断开及恢复过程不拔插。
- 控制机运行以下命令，实物设备路径明确指定（Linux 用 `/dev/serial/by-id/…`，macOS 用对应 `/dev/cu.…`）。Python ≥3.10。在独立 venv 安装锁定的 pyserial 3.5。先用夹具的标准控制工具选择原有 J3/J4，退出该工具释放串口，再运行本工具；没有自动枚举并操作未知串口。

  ```sh
  python3 -m venv "$HOME/.venvs/denali-vbus"
  py="$HOME/.venvs/denali-vbus/bin/python"
  printf '%s\n' 'pyserial==3.5 --hash=sha256:c4451db6ba391ca6ca299fb3ec7bae67a5c55dde170964c7a14ceefec02f2cf0' |
    "$py" -m pip install --only-binary=:all: --require-hashes -r /dev/stdin
  "$py" scripts/denali-vbus-fixture.py read "$FIXTURE_TTY"
  "$py" scripts/denali-vbus-fixture.py cycle "$FIXTURE_TTY" > fixture-awake.jsonl
  # 另一口另做一轮；两口独立过关后，可指定两只夹具联合测试：
  "$py" scripts/denali-vbus-fixture.py cycle "$FIXTURE0_TTY" "$FIXTURE1_TTY" > fixtures-awake.jsonl
  ```

脚本拒绝非 3142、没有选中负载、未测得 5 V 基线的布置。断开后要求夹具报告连续三次 ≤0.5 V（清醒台架的保守判别门槛，不声称仪表精度或 USB-IF 合规）。随后恢复原通道并重新验证插头侧电压。若写操作已经发出但 ACK 丢失，仍尝试恢复；若恢复不明，报错并从独立控制机按原通道手动恢复。它不发 suspend、不改 UEFI、也不写 PMIC。成功标记仅表示清醒、插头侧的采样通过；负载侧失电、USB 枚举和唤醒要另外验。

## 再往下怎么做

- **已断 CC、负载侧零电、Surface 侧仍为 5 V：** 只做成了外置隔离。不要把它挂进日用睡眠，也不要声称原生 VBUS 已断。
- **清醒 A/B 两口的 Surface 侧都能撤压并复电：** 不用换系统。在 Linux 做一轮有记录的 `deep`，先断开并保持夹具状态，睡稳后在夹具负载侧分别插关闭了反向供电的手机，测电压、电流和是否提前唤醒。实体键唤醒后恢复两只夹具并检查枚举。在台架验证后才做独立控制链的 opt-in 协调：睡前等待断开回读和电气门槛；挂起失败时恢复；真正 resume 后再恢复，控制链不通时保留本地恢复方式。未实现此协调和 `deep` 实测。
- **若必须裸口可用：** 外置方案不是终点。清醒 A/B 能撤压，才值得评估把 CC 隔离放在插座的系统侧（实板确认走线、VCONN/ESD、权责和失效恢复），或找出本机可写且可还原的等效 CC 隔离点。没有板级证据不得按猜测改线、断整个充电管理芯片或写 PMIC 寄存器。

## 可复核来源

- [MCCI 3142 手册](https://mcci.com/wp-content/uploads/2026/11/950001661a_Model-3142-USB4-Switch-User-Manual.pdf)，950001661 Rev A，表 2，SHA-256 `a0dcf85cc02c736d515207da5fd24bce9873ebc642a0c9fe15b1e6fab92e460a`。
- [MCCI 3142 数据表](https://mcci.com/wp-content/uploads/2026/08/971001079d__Model-3142-USB4-Switch-with-EPR-Datasheet.pdf)，SHA-256 `537fdf1c93949964bf37f26aca44c7027333169645d06698c8a6ac6bfb9c2b0f`。注明独立 FET/CC 开关、USB 2.0 方向和测量边界；不保证关断放电时间。
- [cricketlib `b34226d`](https://github.com/mcci-usb/cricketlib/tree/b34226d0d2d33ae3447528a1103037cc8a4ab06b/cricketlib) 的 `switch3142.py`、`switch.py`、`searchswitch.py`：用实际 3142 实现的 CDC ACM 115200 8N1、CRLF 和 `Model 3142` 探测。 [Cricket `d140d8b` 的 3142 UI](https://github.com/mcci-usb/Cricket/blob/d140d8b369a8f06a79f290c555ff1a6e742a09f2/src/switches/dev3142Window.py) 验证选择是数字、电压以 V 返回。工具不依赖这些库，也不用升级夹具固件。
- `python3 tests/denali-vbus-fixture.py` 测试串口异常和恢复逻辑，使用模拟设备，不是实机凭证。当前未取得 3142 夹具实测，也不据此宣布双口目标通过。
