# Denali OLED：Iris 视频编解码实验

**默认关闭。2026-12-16 做到离线 DTB、Nix 选项和软解对照，尚无本机硬解结果。** 不需要替换日用内核。没有把其他机型的固件、5G 设备树或桌面设置带进来。3D 渲染、V4L2 节点注册、固件启动、播放器实际使用、功耗改善是不同的验收项。

## 上游已把同一改动合入 Denali（2026-12-17 核对）

这补上了此前最大的不确定性：我们的本地 DTB 派生是否只是“自造配置”。
`next-20261216` 的 `x1-microsoft-denali.dtsi` 新增了

```
&iris {
	firmware-name = "qcom/x1e80100/microsoft/Denali/qcvss8380.mbn";
	status = "okay";
};
```

与本地 [派生脚本](../pkgs/denali-iris-dtb.sh) 写入的**正是同样两个属性、同样的固件路径**。
`v7.4-rc4` 和 `v7.4-rc7` 的该文件逐字节相同且都**不含** `iris`（上游只到 rc4 之后才加）。

底座一直在：`hamoa.dtsi:5436` 定义 `iris: video-codec@aa00000`，
`compatible = "qcom,x1e80100-iris", "qcom,sm8550-iris"`，
`rc4` 里已有 **8 块 X1E80100 机型**启用它（asus-vivobook-s15、crd、dell-inspiron-14-plus-7441、
dell-latitude-7455、dell-xps13-9345、honor-magicbook-art-14、lenovo-yoga-slim7x、
medion-sprchrgd-14-s1），唯独 Denali 没开。所以这不是驱动或资源缺失，
而是板级 DTS 少了两行。

这意味着：一旦内核基线进到含该节点的版本，本地脚本会因已有 `firmware-name`
而**拒绝重复修改**（脚本里写明“Refusing to replace an existing Iris firmware
selection”），不会与上游冲突。在那之前，本地派生仍与上游写法一致。

仍未变：**没有本机硬解实测**。上游加上节点不等于固件能跑、V4L2 能注册或播放器会用。

## 为什么只改一个节点

- 本机非 5G X1E80100 OLED，Gen 52 的 VideoCC 已绑定；`CONFIG_VIDEO_QCOM_IRIS=m`，模块 `qcom_iris`。启动 DT 的 `/soc@0/video-codec@aa00000` 为 `disabled`，没有 `firmware-name`。它已有 `qcom,x1e80100-iris`、`qcom,sm8550-iris`，后一个匹配 [rc4 驱动](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/media/platform/qcom/iris/iris_probe.c)。
- [next-20261215 的 Denali DTSI](https://git.kernel.org/pub/scm/linux/kernel/git/next/linux-next.git/tree/arch/arm64/boot/dts/qcom/x1-microsoft-denali.dtsi?id=25e3826fd0e2526f64bf8b664a2da5ea970c2ef0) 启用该节点并指定 `qcom/x1e80100/microsoft/Denali/qcvss8380.mbn`。[另一套 SP11 的记录](https://github.com/FadyAckad/fedora-linux-surface-pro-11/blob/aee45aad93ec31a79716f9f37ed2b69466a78c9b/docs/hardware.md#video-codec) 是移植参考，不代表本机验收。
- [设备树派生](../pkgs/denali-iris-dtb.sh) 必须接在现有手指触控、QCE、ICE、温控、OLED 恢复链的最后。检查机型、触控到面板、视频保留内存 `0x87700000 + 0x700000`、OPP 引用和资源，再只改 `firmware-name` 和 `status`。还原两项后整棵排序 DTS 必须相同。不会改动 ADSP 路径、Wi-Fi、热保护或 FullIO。上游以后自带该配置时拒绝重复修改。
- [Iris 的 open 路径](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/media/platform/qcom/iris/iris_vidc.c) 进入 `iris_core_init()` 后才调用[固件加载与 PAS 验证](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/media/platform/qcom/iris/iris_firmware.c)。即使是枚举格式的工具也可能打开设备。只看 sysfs 和模块列表不能说固件已经运行。

## 从空白盘复现

1. 按[本地安装介质](local-live-build.md)用机主手动下载的 [SP11 Snapdragon 官方驱动包](https://www.microsoft.com/en-us/download/details.aspx?id=106119)完成原有三件固件流程，先验收正常启动、独立救援和存储。Live、UKI 与默认提取清单均不增加视频固件。本实验是同一份 MSI 的**装后选项**，不从旧系统或其他设备收集文件。
2. 在已有 `surface.nix` 目录，非 root、私有输出目录尚不存在时运行：

   ```sh
   nix develop .#surface-live -c python3 -I -B scripts/surface-install-usb.py \
     --msi /private/path/to/owner.msi --out /private/path/to/iris-stage --with-iris
   ```

   `26.094.41119.0` 整包 SHA-256 `8b299016027a4a87f50cf168f69ca1fb8dedc9a0612fcd6cff89b9bc64135ec2`。只增加 `SurfaceUpdate/qcdx/qcvss8380.mbn`，不是 `qcvss8380_pa.mbn`。已存 MSI File 表记录为 2,323,048 字节；**尚无第四件的已实测 SHA-256**。已知包继续核对三项基线哈希及视频文件大小；新版本只因版本未知而警告，不跳过文件和格式检查。第四件始终提示未经硬件验收。[离线检查](../scripts/denali-iris-firmware.py)按 [MDT loader](https://github.com/torvalds/linux/blob/b6a9fa34ce4187cb69d3c588a4bbffc31ce5db8f/drivers/soc/qcom/mdt_loader.c)筛查 ELF32、小端、头表、哈希段、完整载荷和保留区边界，不替代固件签名验证。缺文件、分片、格式错误或校验失败即停止，不尝试别的路径。记录实际 `manifest.txt` 的 MSI / 输出哈希；二进制及原始清单仅在私有目录传递。
3. 核对三件基线与已安装版本相同，不能借本实验顺带升级 ADSP 或 GPU。将已验证的第四件安全传到 Surface 的私有目录；在 `iris-stage` 下用 `sha256sum -c` 验证所有文件后再部署。下列命令只适用于**首次**，已有同名文件或符号链接时先停下核对，不覆盖。

   ```bash
   set -euo pipefail
   p=qcom/x1e80100/microsoft/Denali/qcvss8380.mbn
   awk '$1 == "file" {print $2 "  firmware/" $4}' manifest.txt | sha256sum -c -
   dst=/var/lib/surface-firmware/$p
   sudo test ! -e "$dst" && sudo test ! -L "$dst" || exit 1
   sudo install -D -m 0600 "firmware/$p" "$dst"
   sudo sha256sum "$dst"
   ```

4. 只在 Mac 的 `flakes/hosts/surface/` 为已导入 `denali-qce-experiment` 的现有日用主机设置以下选项。必须填入刚才核对的 **MBN** 摘要，不是 MSI 摘要；严禁 `builtins.readFile`/`builtins.path` 引入固件。未取得输入时维持关闭。

   ```nix
   surface.devices.denali.iris = {
     enable = true;
     firmwareSha256 = "<64 lowercase hex digits from the qcvss8380.mbn manifest row>";
   };
   ```

5. 更新消费端锁，Surface 只快进拉取。核对 ESP 空间、启动项引用和救援，取得机主确认后仅在 `~/Repos/flakes` 原生运行 `sudo nixos-rebuild switch --flake .#surface`。预切换检查验证目标模块和私有文件，失败不继续装启动项。确认安装成功再由机主正常重启。旧 DT 没有 `firmware-name`，服务不能在旧树上热启该节点。[模块](../modules/denali/iris.nix)限制自动加载，根系统的 `denali-iris.service` 等待既有私有固件服务、检查实际启动树、运行时查找路径和摘要，再显式加载 `qcom_iris`；Iris 失败不阻断 ADSP。不要手工绑定、卸载或热换固件。回退用原有可启动代，或取消显式选项、正常部署并重启，不改变其他硬件开关。

## 验证层级

**离线**（在 `surface.nix` 内，不启动设备）：

```sh
nix eval --impure --offline --json --file tests/denali-iris-eval.nix
python3 -I -B tests/denali-iris-firmware.py
python3 -I -B tests/denali-iris-vp9.py
nix develop .#denali-iris -c bash tests/denali-iris-dtb.sh /path/to/normal/x1e80100-microsoft-denali-oled.dtb
nix develop .#denali-iris -c python3 -I -B scripts/denali-iris-vp9.py software
```

- 17 项 Nix 求值检查、8 项合成固件/提取用例、5 项视频判据用例。日用关闭时 `kernel`、DTB 派生与修改前一致；开启时内核仍相同，仅使用派生 DTB，未构建或部署新内核。
- 使用 Gen 52 真实部署文件（不取运行时修改过的 `/sys/firmware/fdt`）离线验证：`dtc 1.8.1`，输入 SHA-256 `587d1a856358e562c262141da016bcf0cf2d0bb1c01c1eee363b83065e08c379`，实验输出 `978c6a8722218d23abe78b7c85acb1a637b218e799abede0e25d133985adc434`；两项变动、10 种不合格输入及覆盖拒绝通过。这不是启动结果。
- Mac 上使用 `082643466abda56ec087bdb1279e1e1777d9c5ca` 锁定的 FFmpeg 9.0.2 和 GStreamer 1.28.9，生成 720p 30 fps VP9 profile 0。软件 `vp9` 对 `vp9dec`，120 个不同帧的可见 I420 数据逐帧一致，顺序摘要 `6375e29f9266958e08a30997dd8be673dfaac4681ef2a9af3570270a11278470`。这是这次编码器输出的记录，不跨机器锁定码流。协议只比较同一次生成的内容；控制组插件目录没有 V4L2。

**待实机验证**：重启后先查启动代、`systemctl status denali-iris`、内核日志、`/sys/class/video4linux/video*/name` 与对应 `device/driver`。暂不以 `gst-inspect` 或 `v4l2-ctl` 作无副作用预检。确认只有 Iris 的解码/编码设备后，机主在场时以普通用户**每次单独选一条**，不要与休眠实验同时进行：

```sh
nix develop .#denali-iris -c python3 -I -B scripts/denali-iris-vp9.py iris-gst
nix develop .#denali-iris -c python3 -I -B scripts/denali-iris-vp9.py iris-ffmpeg
```

[验证器](../scripts/denali-iris-vp9.py)固定 `v4l2vp9dec` 或 `vp9_v4l2m2m`，没有自动解码或失败回落。先比较 120 帧次序和内容，再看关闭 5 秒后的 `runtime_status`，二者分开报告。时间包含插件扫描和文件 I/O，不是解码吞吐基准。检查 PAS、IOMMU、固件崩溃、视频时钟与 ICC、GMU 同步、受保护音频、触摸和完整电池待机。后续 H.264/H.265、AV1、编码、实际应用及视频播放耗电各需独立证据；不能用测试片结论代替浏览器硬解。
