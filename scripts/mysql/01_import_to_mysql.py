from pathlib import Path
import re
import pandas as pd
from sqlalchemy import create_engine, text


BASE_DIR = Path(__file__).resolve().parents[2]

MYSQL_USER = "meal_user"
MYSQL_PASSWORD = "meal123456"
MYSQL_HOST = "localhost"
MYSQL_PORT = 3306
MYSQL_DB = "meal_recommend"

engine = create_engine(
    f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}?charset=utf8mb4"
)

SPECIAL_COLS = {
    "UserID": "user_id",
    "MealID": "meal_id",
    "MealName": "meal_name",
    "MealType": "meal_type",
    "IsNew": "is_new",
    "Rating": "rating",
    "ReviewTime": "review_time",
    "Review": "review",
    "ReviewDate": "review_date",
    "ReviewLength": "review_length",
    "RatingLevel": "rating_level",
    "RecommendScore": "recommend_score",
    "RecommendType": "recommend_type",
    "Reason": "reason",
    "SimilarScore": "similar_score",
    "RatingCount": "rating_count",
    "AvgRating": "avg_rating",
    "GoodRate": "good_rate",
}


def normalize_col(col):
    col = str(col).replace("\ufeff", "").strip()
    if col in SPECIAL_COLS:
        return SPECIAL_COLS[col]

    # CamelCase 转 snake_case
    col = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", col)
    col = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", col)
    col = col.lower()

    # 非字母数字下划线统一替换
    col = re.sub(r"[^0-9a-zA-Z_\u4e00-\u9fa5]+", "_", col)
    col = col.strip("_")

    if not col:
        col = "col"
    return col


def read_csv_file(path):
    path = Path(path)
    try:
        return pd.read_csv(path, encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="utf-8")


def read_spark_csv_dir(dir_path):
    dir_path = Path(dir_path)
    files = sorted([
        p for p in dir_path.glob("part-*.csv")
        if p.is_file() and not p.name.startswith(".")
    ])

    if not files:
        print(f"[跳过] 未找到 Spark CSV 文件：{dir_path}")
        return pd.DataFrame()

    df_list = []
    for f in files:
        df_list.append(read_csv_file(f))

    return pd.concat(df_list, ignore_index=True)


def clean_dataframe(df):
    if df.empty:
        return df

    df = df.copy()
    df.columns = [normalize_col(c) for c in df.columns]

    # 去掉 Spark 可能产生的空列
    df = df.loc[:, ~df.columns.str.contains("^unnamed", case=False)]

    # 处理 NaN，避免写库异常
    df = df.where(pd.notnull(df), None)

    return df


def import_df(table_name, df):
    df = clean_dataframe(df)
    if df.empty:
        print(f"[跳过] {table_name} 为空")
        return

    df.to_sql(
        name=table_name,
        con=engine,
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi"
    )
    print(f"[完成] {table_name}: {len(df)} 行")


def import_normal_csv(table_name, relative_path):
    path = BASE_DIR / relative_path
    if not path.exists():
        print(f"[跳过] 文件不存在：{path}")
        return
    df = read_csv_file(path)
    import_df(table_name, df)


def import_spark_dir(table_name, relative_dir):
    dir_path = BASE_DIR / relative_dir
    df = read_spark_csv_dir(dir_path)
    import_df(table_name, df)


def execute_sql(sql):
    with engine.begin() as conn:
        conn.execute(text(sql))


def create_indexes_and_views():
    sql_list = [
        "ALTER TABLE user_meal_full ADD INDEX idx_user_id (user_id(50))",
        "ALTER TABLE user_meal_full ADD INDEX idx_meal_id (meal_id(50))",
        "ALTER TABLE user_meal_full ADD INDEX idx_meal_type (meal_type(50))",
        "ALTER TABLE hybrid_recommend ADD INDEX idx_hybrid_user_id (user_id(50))",
        "ALTER TABLE als_user_recommend ADD INDEX idx_als_user_id (user_id(50))",
        "ALTER TABLE als_user_recommend_demo ADD INDEX idx_als_demo_user_id (user_id(50))",
        "ALTER TABLE als_meal_similar ADD INDEX idx_source_meal_id (source_meal_id(50))",
        "ALTER TABLE als_meal_similar ADD INDEX idx_similar_meal_id (similar_meal_id(50))",
    ]

    for sql in sql_list:
        try:
            execute_sql(sql)
            print(f"[索引完成] {sql}")
        except Exception as e:
            print(f"[索引跳过] {sql} -> {e}")

    view_sql = """
    CREATE OR REPLACE VIEW v_hot_recommend AS
    SELECT
        meal_id,
        MAX(meal_name) AS meal_name,
        MAX(meal_type) AS meal_type,
        COUNT(*) AS rating_count,
        ROUND(AVG(rating), 2) AS avg_rating,
        ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
    FROM user_meal_full
    GROUP BY meal_id
    HAVING rating_count >= 20;
    """
    execute_sql(view_sql)
    print("[视图完成] v_hot_recommend")

    view_sql = """
    CREATE OR REPLACE VIEW v_stable_recommend_pool AS
    SELECT
        meal_id,
        MAX(meal_name) AS meal_name,
        MAX(meal_type) AS meal_type,
        COUNT(*) AS rating_count,
        ROUND(AVG(rating), 2) AS avg_rating,
        ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
    FROM user_meal_full
    GROUP BY meal_id
    HAVING rating_count >= 20
       AND avg_rating >= 4
       AND good_rate >= 80;
    """
    execute_sql(view_sql)
    print("[视图完成] v_stable_recommend_pool")

    view_sql = """
    CREATE OR REPLACE VIEW v_new_meal_potential AS
    SELECT
        meal_id,
        MAX(meal_name) AS meal_name,
        MAX(meal_type) AS meal_type,
        COUNT(*) AS rating_count,
        ROUND(AVG(rating), 2) AS avg_rating,
        ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate,
        ROUND(AVG(rating) * 15 + COUNT(*) * 0.15 + AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 25, 2) AS potential_score
    FROM user_meal_full
    WHERE is_new = 1
    GROUP BY meal_id
    HAVING rating_count >= 3;
    """
    execute_sql(view_sql)
    print("[视图完成] v_new_meal_potential")


def show_counts():
    tables = [
        "user_meal_full",
        "rating_distribution",
        "satisfaction_level",
        "hot_meal_top10",
        "meal_type_stats",
        "daily_rating_trend",
        "new_vs_old_meal",
        "recommend_pool_funnel",
        "new_meal_potential_top10",
        "hybrid_recommend",
        "als_meal_similar",
        "als_user_recommend_demo",
        "als_user_recommend",
    ]

    with engine.connect() as conn:
        print("\n========== MySQL 表数据量检查 ==========")
        for t in tables:
            try:
                count = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                print(f"{t}: {count}")
            except Exception as e:
                print(f"{t}: 检查失败 -> {e}")


def main():
    print("开始导入 MySQL...")

    # 清洗后的宽表，Web 用户检测、用户偏好、冷启动都要靠它
    import_normal_csv("user_meal_full", "data/clean/user_meal_full.csv")
    import_normal_csv("data_quality_report", "data/clean/data_quality_report.csv")

    # Spark / Pandas 统计结果
    import_normal_csv("basic_statistics", "data/result/basic_statistics.csv")
    import_normal_csv("meal_type_basic_statistics", "data/result/meal_type_basic_statistics.csv")

    # PyEcharts 图表数据
    import_normal_csv("core_kpi", "output/charts_data/00_core_kpi.csv")
    import_normal_csv("rating_distribution", "output/charts_data/01_rating_distribution.csv")
    import_normal_csv("satisfaction_level", "output/charts_data/02_satisfaction_level.csv")
    import_normal_csv("hot_meal_top10", "output/charts_data/03_hot_meal_top10.csv")
    import_normal_csv("meal_type_stats", "output/charts_data/04_meal_type_stats.csv")
    import_normal_csv("daily_rating_trend", "output/charts_data/05_daily_rating_trend.csv")
    import_normal_csv("monthly_hot_meal_timeline", "output/charts_data/06_monthly_hot_meal_timeline.csv")
    import_normal_csv("new_vs_old_meal", "output/charts_data/07_new_vs_old_meal.csv")
    import_normal_csv("recommend_pool_funnel", "output/charts_data/08_recommend_pool_funnel.csv")
    import_normal_csv("new_meal_potential_top10", "output/charts_data/09_new_meal_potential_top10.csv")
    import_normal_csv("review_wordcloud_words", "output/charts_data/10_review_wordcloud_words.csv")

    # Spark ALS 推荐结果：单用户演示版 + 全用户 Web 查询版
    import_spark_dir("als_user_recommend_demo", "data/result/als_user_recommend_demo")
    import_spark_dir("als_user_recommend", "data/result/als_user_recommend")
    import_spark_dir("als_meal_similar_demo", "data/result/als_meal_similar_demo")
    import_spark_dir("als_meal_similar", "data/result/als_meal_similar")

    # 混合推荐样例结果，先保留
    import_spark_dir("hybrid_recommend", "data/result/hybrid_recommend")

    # 菜品相似推荐结果
    import_spark_dir("als_meal_similar", "data/result/als_meal_similar")

    create_indexes_and_views()
    show_counts()

    print("\n全部导入完成。")


if __name__ == "__main__":
    main()