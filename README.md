本仓库是《基于 Spark 的餐饮平台菜品智能分析推荐系统》在线文档的代码文件：[https://www.yuque.com/yuqueyonghugjpu9h/123/qwgsv7effb6ayf0g](https://www.yuque.com/yuqueyonghugjpu9h/123/qwgsv7effb6ayf0g)

# 基于 Spark 的餐饮平台菜品智能分析推荐系统

本项目面向餐饮平台评分数据，完成从数据清洗、Spark 统计分析、ALS 协同过滤推荐、MySQL 入库到 Flask Web 展示的完整流程。系统支持热门菜品分析、用户个性化推荐、新用户冷启动推荐、菜品相似推荐、数据可视化看板和数据库表查看。

## 项目流程

1. 使用 `data/raw/user_meal_rating.json` 作为原始用户评分数据。
2. 执行 `scripts/01_build_meal_info.py`、`scripts/02_check_clean_data.py`、`scripts/03_build_full_table.py` 生成菜品维度表、清洗数据和宽表。
3. 使用 Spark / Pandas 脚本与 Notebook 产出统计结果、推荐结果和图表数据。
4. 通过 `scripts/mysql/00_init_database.sql` 初始化 MySQL，通过 `scripts/mysql/01_import_to_mysql.py` 导入分析结果并创建视图。
5. 运行 `web/app.py` 启动 Flask Web 系统，查看首页、可视化看板、智能推荐、相似菜品和数据库表。

## 目录结构

```text
spark-meal-recommend/
├── .gitignore
├── README.md
├── data/
│   ├── raw/
│   │   └── user_meal_rating.json
│   ├── dim/
│   │   └── meal_info.csv
│   ├── clean/
│   │   ├── data_quality_report.csv
│   │   ├── user_meal_full.csv
│   │   └── user_meal_rating_clean.csv
│   └── result/
│       ├── basic_statistics.csv
│       ├── meal_type_basic_statistics.csv
│       ├── als_meal_similar/
│       ├── als_user_recommend/
│       └── hybrid_recommend/
├── output/
│   ├── charts/
│   └── charts_data/
├── scripts/
│   ├── 01_build_meal_info.py
│   ├── 02_check_clean_data.py
│   ├── 03_build_full_table.py
│   ├── 04_MealRatingSparkAnalysis.ipynb
│   ├── 05_SparkALSTrain.ipynb
│   ├── etl/
│   ├── mysql/
│   └── visual/
└── web/
    ├── app.py
    ├── static/
    └── templates/
```

## 文件说明

### 根目录

- `.gitignore`：定义不提交到 GitHub 的本地运行产物，包括 Jupyter checkpoint、Spark checkpoint、实时流输出、临时 part 文件、crc 文件和本地空产物目录。
- `README.md`：项目说明文档，记录在线文档链接、系统流程、目录结构和主要文件用途。

### `data/`

- `data/raw/user_meal_rating.json`：原始用户菜品评分数据，每行是一条用户评分记录。
- `data/dim/meal_info.csv`：菜品维度表，包含菜品编号、菜品名称、菜品类别和是否新品。
- `data/clean/user_meal_rating_clean.csv`：清洗后的评分明细，去除了异常格式、关键字段缺失、重复和评分越界记录。
- `data/clean/data_quality_report.csv`：数据质量报告，汇总原始记录数、异常行数、重复数、清洗后记录数等指标。
- `data/clean/user_meal_full.csv`：评分明细与菜品维度表关联后的宽表，是统计分析、推荐算法和 Web 查询的核心数据。
- `data/result/basic_statistics.csv`：基础统计结果，记录用户数、菜品数、评分均值、评论长度等总体指标。
- `data/result/meal_type_basic_statistics.csv`：按菜品类别聚合后的评分统计结果。
- `data/result/als_user_recommend/`：Spark ALS 为用户生成的个性化推荐结果，供 MySQL 导入和 Web 推荐页查询。
- `data/result/als_meal_similar/`：Spark ALS 计算的菜品相似结果，供相似菜品页面查询。
- `data/result/hybrid_recommend/`：混合推荐样例结果，用于保留推荐策略扩展数据。

### `output/`

- `output/charts/`：Pyecharts 生成的可视化 HTML 图表文件，供 Flask 页面嵌入展示。
- `output/charts_data/`：可视化图表对应的 CSV 数据，例如评分分布、满意度、热门菜品、每日趋势、新品潜力和词云数据。

### `scripts/`

- `scripts/01_build_meal_info.py`：从原始评分数据中提取菜品编号，生成模拟菜品名称、类别和新品标记。
- `scripts/02_check_clean_data.py`：读取原始 JSON 数据，执行缺失值、重复值、评分范围和时间字段处理，并输出清洗数据和质量报告。
- `scripts/03_build_full_table.py`：将清洗后的评分数据与菜品维度表按 `MealID` 关联，生成分析宽表。
- `scripts/04_MealRatingSparkAnalysis.ipynb`：Spark 离线分析 Notebook，用于完成评分分布、热门菜品、类别统计、趋势分析等任务。
- `scripts/05_SparkALSTrain.ipynb`：Spark ALS 推荐训练 Notebook，用于生成用户推荐、菜品相似和推荐样例结果。
- `scripts/etl/01_kafka_producer.py`：Kafka 数据生产脚本，将原始评分 JSON 按消息发送到 `meal_rating` 主题。
- `scripts/etl/02_spark_streaming_etl.py`：Spark Structured Streaming 清洗脚本，从 Kafka 读取实时评分并在控制台输出清洗结果和窗口统计。
- `scripts/etl/03_spark_streaming_to_csv.py`：Spark Streaming 落盘脚本，将实时窗口统计写入 CSV，并使用 checkpoint 保证流式任务状态。
- `scripts/etl/04_basic_statistics.py`：Pandas 基础统计脚本，基于宽表输出总体统计和菜品类别统计 CSV。
- `scripts/mysql/00_init_database.sql`：MySQL 初始化脚本，创建 `meal_recommend` 数据库、用户和授权。
- `scripts/mysql/01_import_to_mysql.py`：数据入库脚本，将清洗数据、统计结果、图表数据和推荐结果导入 MySQL，并创建索引和推荐视图。
- `scripts/visual/06_pyecharts_dashboard_split.ipynb`：Pyecharts 可视化 Notebook，用于生成图表 HTML 和对应 CSV 数据。

### `web/`

- `web/app.py`：Flask 后端入口，负责 MySQL 查询、推荐逻辑、图表嵌入、数据库表查看和页面路由。
- `web/static/style.css`：Web 页面样式文件，控制首页、看板、推荐卡片、表格和通用布局的视觉效果。
- `web/templates/base.html`：Flask 模板基座，定义公共页面结构、导航和静态资源引用。
- `web/templates/index.html`：首页模板，展示核心指标、趋势图、热门推荐和新品推荐入口。
- `web/templates/dashboard.html`：数据可视化看板模板，展示评分分布、满意度、热门菜品、类别价值、趋势和词云等模块。
- `web/templates/recommend.html`：智能推荐页面模板，根据用户编号展示老用户 ALS 推荐或新用户冷启动推荐。
- `web/templates/similar.html`：相似菜品推荐页面模板，支持关键词检索和分页加载 ALS 菜品相似结果。
- `web/templates/database.html`：数据库总览页面模板，展示 MySQL 表列表、表类型和数据量。
- `web/templates/table_detail.html`：数据库表详情页面模板，展示指定表的字段结构和前 20 行样例数据。
- `web/templates/tables.html`：通用表格展示模板，用于保留或扩展更多数据表展示入口。

## 不提交的运行产物

以下内容属于本地运行产生的临时文件或构建产物，不需要提交到 GitHub，已经通过 `.gitignore` 忽略：

- `data/checkpoint/`：Spark Streaming checkpoint 状态目录。
- `data/stream_output/`：Spark Streaming 实时输出目录。
- `.ipynb_checkpoints/`：Jupyter 自动生成的 Notebook checkpoint。
- `data/result/**/part-*.csv`、`data/result/**/*.crc`、`data/result/**/_SUCCESS`：Spark 任务重复运行后生成的分片输出和标记文件。
- `artifacts/`、`scripts/artifacts/`：本地临时产物目录。

## 启动方式

```bash
python scripts/01_build_meal_info.py
python scripts/02_check_clean_data.py
python scripts/03_build_full_table.py
```

初始化数据库并导入数据：

```bash
mysql -u root -p < scripts/mysql/00_init_database.sql
python scripts/mysql/01_import_to_mysql.py
```

启动 Web 系统：

```bash
python web/app.py
```

浏览器访问：

```text
http://127.0.0.1:5000
```
