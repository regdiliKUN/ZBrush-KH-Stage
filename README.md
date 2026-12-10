**简体中文** | [English](README.en.md) | [日本語](README.ja.md)

# KH Stage 0.3 · ZBrush 两阶段切换插件

为同一个 Tool 的源 SubTool 和配件建立 **Home / Target 两个空间位置**，整组切换后继续雕刻。两阶段共享同一份当前雕刻内容。

先捕获源的两次实际网格，拟合平移、旋转和等比缩放关系；之后把这份关系应用到当前网格。适合固定拓扑、需要在两种摆放状态之间工作的场景。

**[下载 Windows x64 完整安装包](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/download/v0.3/KHStage_0.3_Windows_x64.zip)** · [发布页与校验文件](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/tag/v0.3) · [完整中文使用说明](docs/使用说明.md)

当前验收环境为 **Windows x64 + ZBrush 2025.0.1**，使用 `stage_fixture` 测试 Tool。其他 ZBrush 版本与真实角色复杂资产未列入本次验收。L1/L2 遮罩存在原生细分传播限制，详见下文。

## 安装

1. 下载 Release 中的 **`KHStage_0.3_Windows_x64.zip`**，解压。GitHub 自动生成的 `Source code (zip)` / `Source code (tar.gz)` 是开发源码，不能直接当作完整安装包。
2. 保存 Tool 并退出 ZBrush。
3. 从解压后的 `KHStage_0.3/ZStartup/ZPlugs64/` 中，将下列三项一起复制到 ZBrush 安装目录的 `ZStartup/ZPlugs64/`：

   ```text
   KHStage.zsc
   KHStage.txt
   KHStageData/       ← 整个文件夹，保留空 io/ 目录
   ```

4. 启动 ZBrush，打开 **`ZPlugin > KH Stage 0.3`**。

包内自带 Python 3.12.16 x64 和 NumPy 2.3.5，无需另装 Python；需要 .NET Framework 4.x。当前用户须能写入 `KHStageData`，程序会在其中保存组状态、事务和整个 Tool 的恢复备份。升级前先备份整套已有 `KHStageData` 用户数据。

## 第一次实际使用

例如主体叫 `Body`、配件叫 `Accessory`：

1. 打开 Tool，显示所有点，为参与的每个 SubTool 设置唯一 ASCII 名称（1–80 字符）。先保存原始 ZTL。
2. 选中 `Body`，按 **`New Group` → `Capture Home`**，把当前位置记为 Home。
3. 只对 `Body` 做平移、旋转或等比缩放，摆到另一个位置，按 **`Capture Target`**。两次捕获之间不要雕刻、镜像、非等比缩放、剪切或改拓扑。
4. 选中 `Accessory`。它当前在 Home 就按 **`Register in Home`**，在 Target 就按 **`Register in Target`**。逐个登记其他配件；每组最多 32 个成员，包含自动登记的源。
5. 想整组去 Target：按 **`Prepare Target` → `Import + Verify` → `Status`**。去 Home：按 **`Prepare Home` → `Import + Verify` → `Status`**。
6. 确认成功且 `pending 0` 后继续雕刻。之后仍用同样两步切换；在任一阶段新增的雕刻都会随当前网格保留。

Prepare 与 Import 之间不要换 Tool、切换成员或编辑网格。整个使用期保持点数、点序、拓扑、成员名称和身份。源参考网格需要有足够的三维形状，不能共面或退化。

## 按钮速查

| 按钮 | 用途 |
|---|---|
| `New Group` | 新建空组，随后 Capture Home 将所选 SubTool 登记为源 |
| `Open Group` | 打开本安装数据目录中的 `group_N.zvr` |
| `Capture Home` / `Capture Target` | 捕获源的两次网格，冻结两阶段关系 |
| `Register in Home` / `Register in Target` | 按配件真实当前位置登记 |
| `Prepare Home` / `Prepare Target` | 保存整个 Tool 备份，生成全组转换结果 |
| `Import + Verify` | 导入并重新导出核验，成功后提交阶段 |
| `Status` | 查看源阶段、登记数量与 pending |
| `Recover Backup` | 加载 Prepare 前的整个 Tool ZTL，并核验恢复 |

## 保存、失败与恢复

保存当前 Tool 的 ZTL，同时备份**整套 `KHStageData`**。再次加载同一 Tool 后，用 `Open Group` 选择当前安装目录里的 `group_N.zvr`，然后先看 `Status`。不要只复制单个 ZVR；已有组包含绝对路径，跨目录、跨机器迁移未验收。

失败、中断或出现 pending 时，先按 `Status`，再按 `Recover Backup`。恢复会回到 Prepare 前的**整个 Tool**，包括未登记成员，并回退 Prepare 后的修改；核验通过才清除 pending。不要手动删除 pending 或备份文件。

## 适用范围与验收

- 使用独立网格捕获和矩阵变换；不调用原生 Stager，也不读取任意 Gizmo 的实时数值。与 [ZBrush-StageKeep](https://github.com/regdiliKUN/ZBrush-StageKeep) 是两个独立项目。
- 全程固定拓扑；不支持镜像、DynaMesh、ZRemesher、非等比缩放或剪切后继续使用原组关系。
- 夹具的 50 次实机内核往返、双阶段新增雕刻和失败后整 Tool 恢复已有记录。内核脚本测试与正式按钮测试分别列明。
- **L3 夹具遮罩测试通过；L1/L2 不保证逐点保持。** 原生细分切换也会引起低层遮罩传播，不能把本版本理解为三级遮罩全部保持。
- `Register in Target` 提供实现，但未另做本轮物理按钮验收。

查看 [验收记录](docs/验收记录.md) 了解具体数值、证据类型及未覆盖范围。原始夹具、组数据、事务 OBJ/ZTL 和用户资产不放入源码仓库。

## 源码与构建

`src/ZStartup/ZPlugs64/` 保持插件目录结构，包含前端 ZScript、Python 后端和 x64 C# Worker 源码。运行时和编译产物通过 Release 提供。

公开 Worker 源码移除了开发机 Python 绝对路径 fallback，只寻找随包相对路径 `../python/python.exe`；其余三份源码与验收包逐字节一致。**v0.3 完整安装 ZIP 保持已验收原字节，不是用清理后的 Worker 重新打包。** 详见 [构建与发布说明](docs/构建与发布.md) 及 [来源校验](docs/source-provenance.json)。

## 开源许可

自有代码使用 [GNU AGPL-3.0 License](LICENSE)，该授权也覆盖 v0.3 安装 ZIP 中的自有代码。Python、NumPy 及其依赖保留原许可证，见 [第三方许可证索引](docs/第三方许可证.md)。ZBrush 宿主程序不在包内。
