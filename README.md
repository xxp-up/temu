# TEMU TOD Assistant

这是一个给 TEMU TOD 单人运营者使用的本地运营工具，包含网页控制台和 CLI 两套入口，适合做任务编排、类目资料维护、搜索词生成与结果回看。

## 当前能力

- 任务向导：按店铺、类目、市场、节日快速创建任务
- 商品类目管理：维护类目主档与规格明细
- 搜索词管理：按类目或图片生成 Midjourney Explore 搜索词，并保存历史
- 设置中心：集中维护硅基流动模型、API Key、运行参数和店铺卡
- CLI + Excel：保留批量导入和异常回退入口

## 推荐入口

先安装依赖：

```powershell
python -m pip install -e .[dev]
```

启动本地页面：

```powershell
temu-tod ui
```

默认会在本机启动 `http://127.0.0.1:8765` 并自动打开浏览器。

## 首次使用

1. 先执行工作区初始化：

```powershell
temu-tod init-workspace --workdir .
```

2. 打开页面后先去“设置”
3. 在 AI 配置区填写硅基流动参数：
   - `AI Base URL`: `https://api.siliconflow.cn/v1`
   - `AI 文本模型`: `Qwen/Qwen2.5-7B-Instruct`
   - `AI 视觉模型`: `Qwen/Qwen3-VL-32B-Instruct`
4. 新增至少一张店铺卡
5. 如果只是测试，保持 `dry_run` 开启
6. 回到“新建任务”或“基础数据 -> 搜索词管理”开始使用

## CLI 兜底命令

导入 Excel：

```powershell
temu-tod sync-inputs
```

查看任务：

```powershell
temu-tod list-tasks
```

运行任务：

```powershell
temu-tod run-task TASK001 --auto-approve
```

查看结果：

```powershell
temu-tod show-manifest TASK001
```

## 目录说明

- `src/temu_tod_assistant/`：核心源码
- `tests/`：自动化测试
- `category_rules.yaml` / `market_calendar.yaml`：规则与节日窗口
- `tasks.xlsx` / `stores.xlsx` / `competitors.xlsx`：Excel 模板

## 重要说明

- 本地运行产生的 `config.yaml`、`.temu_tod.db`、`output/`、`uploads/`、`downloads/` 不建议提交到仓库
- 页面创建的任务直接写入 SQLite，不需要先写 Excel
- `dry_run: true` 时会生成占位图走完整流程，不会真实采集
- 真实运行前，建议先在设置页补齐：
  - `temu_tool_path`
  - `fangguo_path`
  - `image_manager_path`
  - `tume_path`
