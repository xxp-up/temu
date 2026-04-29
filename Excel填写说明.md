# Excel 填写说明

这套工具最开始你只需要关心 3 个表：

- [tasks.xlsx](/d:/workspace/temu/tasks.xlsx)：任务表，必须填
- [stores.xlsx](/d:/workspace/temu/stores.xlsx)：店铺表，必须填
- [competitors.xlsx](/d:/workspace/temu/competitors.xlsx)：竞品参考表，可先不填

如果你只是想先测试工具有没有问题，建议先填 `stores.xlsx` 和 `tasks.xlsx`，`competitors.xlsx` 可以留空。

## 1. stores.xlsx 怎么填

这个表的作用：告诉系统“这个任务属于哪个店铺”。

表头对应中文：

- `store_id`：店铺编号
- `store_name`：店铺名称
- `browser_profile`：浏览器配置名
- `template_store_name`：模板店铺名
- `warehouse_target`：目标仓库
- `mockup_pack_id`：样机包编号
- `operator_note`：备注

哪些必须填：

- 必填：`store_id`, `store_name`
- 建议填：`browser_profile`, `warehouse_target`
- 可先随便填占位：`template_store_name`, `mockup_pack_id`, `operator_note`

最简单测试示例：

| store_id | store_name | browser_profile | template_store_name | warehouse_target | mockup_pack_id | operator_note |
|---|---|---|---|---|---|---|
| STORE001 | demo-store | chrome-profile | demo-template | 义乌 | mockup-001 | 测试店铺 |

填写建议：

- `store_id`：自己定义，别重复就行，比如 `STORE001`
- `store_name`：你自己看得懂就行，比如 `美区方巾店`
- `browser_profile`：先填 `chrome-profile`
- `template_store_name`：如果你现在还没正式接模板，先填 `demo-template`
- `warehouse_target`：先填 `义乌`
- `mockup_pack_id`：先填 `mockup-001`

## 2. tasks.xlsx 怎么填

这个表的作用：告诉系统“我要跑什么任务”。

表头对应中文：

- `task_id`：任务编号
- `store_id`：所属店铺编号
- `market`：市场站点
- `category_template`：类目模板
- `seed_image_path|seed_prompt`：种子图片路径或种子提示词
- `keyword_count`：要生成多少个搜索词
- `images_per_keyword`：每个搜索词下载几张图
- `layout`：图片比例
- `holiday_tag`：节日标签
- `publish_deadline`：计划上架截止日期
- `image_mode`：图片模式
- `notes`：备注

哪些必须填：

- 必填：`task_id`, `store_id`, `market`, `category_template`, `seed_image_path|seed_prompt`, `keyword_count`, `images_per_keyword`
- 建议填：`layout`, `holiday_tag`, `publish_deadline`, `image_mode`
- 可空：`notes`

最简单测试示例：

| task_id | store_id | market | category_template | seed_image_path\|seed_prompt | keyword_count | images_per_keyword | layout | holiday_tag | publish_deadline | image_mode | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK001 | STORE001 | us | scarf | vintage floral western scarf | 3 | 2 | Square | Christmas | 2026-11-01 | both | 第一次测试 |

每一列怎么理解：

- `task_id`
  建议写唯一编号，比如 `TASK001`

- `store_id`
  这里必须和 `stores.xlsx` 里的 `store_id` 对上，比如上面店铺填的是 `STORE001`，这里也必须写 `STORE001`

- `market`
  目前常用：
  - `us` = 美国站
  - `eu` = 欧洲站

- `category_template`
  直接填下面这些英文 key 最稳：
  - `scarf` = 方巾/头巾
  - `tapestry` = 挂毯
  - `tablecloth` = 桌布
  - `stair_runner` = 楼梯垫
  - `cosmetic_bag` = 化妆包
  - `bath_wrap_set` = 浴裙/干发帽
  - `diatom_mat` = 异形硅藻泥地垫

- `seed_image_path|seed_prompt`
  这是“找图起点”。
  你现在先直接填英文提示词最简单，例如：
  - `boho floral stair mat`
  - `western sunflower scarf`
  - `minimalist christmas cosmetic bag`

- `keyword_count`
  想让系统先生成几个候选搜索词。
  测试建议填 `3`

- `images_per_keyword`
  每个搜索词先下载几张图。
  测试建议填 `2`

- `layout`
  可填：
  - `Any` = 全部
  - `Square` = 方图
  - `Wide` = 宽图
  - `Tall` = 竖图

- `holiday_tag`
  节日方向，没有可以留空。
  例如：
  - `Christmas`
  - `Halloween`
  - `Back to School`

- `publish_deadline`
  日期格式必须像这样：`2026-11-01`

- `image_mode`
  可填：
  - `collected_edit` = 只走采集图二改
  - `ai_generate` = 只走 AI 生图
  - `both` = 两种都生成

## 3. competitors.xlsx 怎么填

这个表的作用：给系统一些竞品参考，让关键词和标题更贴近实际。

但这张表不是你现在马上必须用的。
你可以先不填，等前两个表跑通再补。

表头对应中文：

- `market`：市场站点
- `category`：类目
- `product_url`：竞品链接
- `holiday_tag`：节日标签
- `manual_score`：你主观打分
- `remark`：备注

最简单示例：

| market | category | product_url | holiday_tag | manual_score | remark |
|---|---|---|---|---|---|
| us | scarf | https://example.com/demo | Christmas | 8 | floral western boho |

填写建议：

- `market`：填 `us` 或 `eu`
- `category`：和任务里的类目保持一致，建议也填英文 key，比如 `scarf`
- `product_url`：竞品链接
- `manual_score`：你觉得这个品值不值得参考，1 到 10 分都可以
- `remark`：写你观察到的风格词、元素词，比如 `boho floral western`

## 4. 你第一次测试时，最少要填什么

只填这 2 张表就够了：

### stores.xlsx

| store_id | store_name | browser_profile | template_store_name | warehouse_target | mockup_pack_id | operator_note |
|---|---|---|---|---|---|---|
| STORE001 | demo-store | chrome-profile | demo-template | 义乌 | mockup-001 | 测试 |

### tasks.xlsx

| task_id | store_id | market | category_template | seed_image_path\|seed_prompt | keyword_count | images_per_keyword | layout | holiday_tag | publish_deadline | image_mode | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| TASK001 | STORE001 | us | scarf | vintage floral western scarf | 3 | 2 | Square | Christmas | 2026-11-01 | both | 第一次测试 |

然后运行：

```powershell
temu-tod sync-inputs
temu-tod run-task TASK001 --auto-approve
```

## 5. 跑完后你看哪里

跑完后看这个目录：

- [output](/d:/workspace/temu/output)

重点看：

- `output/TASK001/manifest.json`
- `output/TASK001/ai_drafts/title_candidates.txt`
- `output/TASK001/publish_pack/temu_publish_job.csv`

## 6. 最容易填错的地方

- `tasks.xlsx` 里的 `store_id` 必须和 `stores.xlsx` 一模一样
- `publish_deadline` 必须写成 `年-月-日`，例如 `2026-11-01`
- `market` 建议只写 `us` 或 `eu`
- `category_template` 建议写英文 key，不要自己随便写别的
- 第一次测试别急着上真实采集，先用默认 `dry_run`

## 7. 如果你想最省事

你第一次就按下面这套填，不要改：

- `store_id`: `STORE001`
- `store_name`: `demo-store`
- `browser_profile`: `chrome-profile`
- `template_store_name`: `demo-template`
- `warehouse_target`: `义乌`
- `mockup_pack_id`: `mockup-001`

- `task_id`: `TASK001`
- `market`: `us`
- `category_template`: `scarf`
- `seed_image_path|seed_prompt`: `vintage floral western scarf`
- `keyword_count`: `3`
- `images_per_keyword`: `2`
- `layout`: `Square`
- `holiday_tag`: `Christmas`
- `publish_deadline`: `2026-11-01`
- `image_mode`: `both`

如果你愿意，下一步我可以直接帮你把这 2 个表填成可测试版本，你只需要运行命令。
