from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re
import pymysql
from flask import Flask, render_template, request, abort, redirect, url_for, Response

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "meal_user",
    "password": "meal123456",
    "database": "meal_recommend",
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor
}

SIMILAR_TABLE = "als_meal_similar"
BASE_DIR = Path(__file__).resolve().parent.parent
CHART_DIR = BASE_DIR / "output" / "charts"


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def query_db(sql, params=None):
    conn = get_conn()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall()
    finally:
        conn.close()


def query_one(sql, params=None):
    rows = query_db(sql, params)
    return rows[0] if rows else None

def query(sql, params=None):
    return query_db(sql, params)


def optional_query(sql, params=None):
    try:
        return query_db(sql, params)
    except Exception as exc:
        print(f"[optional query skipped] {exc}")
        return []


def safe_float(value, default=0.0):
    return to_float(value, default)


def safe_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def get_update_time():
    row = query_one("SELECT NOW() AS update_time")
    if not row:
        return ""
    value = row.get("update_time")
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def build_kpis():
    row = query_one("""
        SELECT
            COUNT(*) AS rating_count,
            COUNT(DISTINCT user_id) AS user_count,
            COUNT(DISTINCT meal_id) AS meal_count,
            ROUND(AVG(rating), 4) AS avg_rating,
            ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
        FROM user_meal_full
    """)

    if not row:
        return []

    return [
        {"name": "评分记录数", "value": row["rating_count"], "unit": "条"},
        {"name": "用户数量", "value": row["user_count"], "unit": "人"},
        {"name": "菜品数量", "value": row["meal_count"], "unit": "个"},
        {"name": "平均评分", "value": row["avg_rating"], "unit": "分"},
        {"name": "好评率", "value": row["good_rate"], "unit": "%"},
    ]


def build_rating_bars():
    rows = query("""
        SELECT rating, COUNT(*) AS cnt
        FROM user_meal_full
        GROUP BY rating
        ORDER BY rating
    """)

    max_cnt = max([safe_int(r["cnt"]) for r in rows], default=1)

    for r in rows:
        r["percent"] = round(safe_int(r["cnt"]) / max_cnt * 100, 2)

    return rows


def build_satisfaction_summary_db():
    rows = query("""
        SELECT
            rating_level,
            COUNT(*) AS cnt,
            ROUND(COUNT(*) * 100 / (SELECT COUNT(*) FROM user_meal_full), 2) AS percent
        FROM user_meal_full
        GROUP BY rating_level
        ORDER BY cnt DESC
    """)

    total = sum(safe_int(r["cnt"]) for r in rows) or 1

    colors = {
        "好评": "#16a34a",
        "中评": "#f59e0b",
        "差评": "#ef4444",
    }

    for r in rows:
        percent = round(safe_int(r["cnt"]) / total * 100, 2)
        r["percent"] = percent
        r["color"] = colors.get(r["rating_level"], "#ff7a1a")

    conic_gradient = "conic-gradient(" + ", ".join(
        f'{r["color"]} {sum(safe_float(x["percent"]) for x in rows[:i]):.2f}% {sum(safe_float(x["percent"]) for x in rows[:i + 1]):.2f}%'
        for i, r in enumerate(rows)
    ) + ")" if rows else "conic-gradient(#e5e7eb 0% 100%)"

    return {
        "rows": rows,
        "conic_gradient": conic_gradient
    }


def build_hot_meals():
    rows = query("""
        SELECT *
        FROM v_hot_recommend
        ORDER BY rating_count DESC, avg_rating DESC
        LIMIT 10
    """)

    max_cnt = max([safe_int(r["rating_count"]) for r in rows], default=1)

    for r in rows:
        r["percent"] = round(safe_int(r["rating_count"]) / max_cnt * 100, 2)

    return rows


def build_type_stats():
    rows = query("""
        SELECT
            meal_type,
            COUNT(*) AS rating_count,
            ROUND(AVG(rating), 2) AS avg_rating,
            ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
        FROM user_meal_full
        GROUP BY meal_type
        ORDER BY rating_count DESC
        LIMIT 10
    """)

    max_cnt = max([safe_int(r["rating_count"]) for r in rows], default=1)

    for r in rows:
        r["percent"] = round(safe_int(r["rating_count"]) / max_cnt * 100, 2)

    return rows


def build_daily_trend_svg():
    rows = query("""
        SELECT
            DATE(review_date) AS day,
            COUNT(*) AS rating_count,
            ROUND(AVG(rating), 2) AS avg_rating
        FROM user_meal_full
        GROUP BY DATE(review_date)
        ORDER BY day
        LIMIT 60
    """)

    if not rows:
        return {
            "points": "",
            "labels": [],
            "max_y": 0,
            "width": 760,
            "height": 240,
        }

    values = [safe_int(r["rating_count"]) for r in rows]
    max_y = max(values) or 1

    width = 760
    height = 240
    pad_x = 36
    pad_y = 28
    n = len(rows)
    points = []

    for i, r in enumerate(rows):
        x = pad_x + i * ((width - pad_x * 2) / max(n - 1, 1))
        y = height - pad_y - (safe_int(r["rating_count"]) / max_y) * (height - pad_y * 2)
        points.append(f"{x:.1f},{y:.1f}")

    labels = []
    if rows:
        labels.append(str(rows[0]["day"]))
        if len(rows) > 2:
            labels.append(str(rows[len(rows) // 2]["day"]))
        labels.append(str(rows[-1]["day"]))

    return {
        "points": " ".join(points),
        "labels": labels,
        "max_y": max_y,
        "width": width,
        "height": height,
    }


def with_percent(rows, value_key, target_key="percent"):
    max_value = max([safe_float(r.get(value_key)) for r in rows], default=1) or 1

    for r in rows:
        r[target_key] = round(safe_float(r.get(value_key)) / max_value * 100, 2)

    return rows


def build_monthly_hot_groups():
    rows = optional_query("""
        SELECT `month`, meal_name, rating_count, rn
        FROM monthly_hot_meal_timeline
        WHERE rn <= 5
        ORDER BY `month` DESC, rn ASC
        LIMIT 30
    """)

    grouped = []
    by_month = defaultdict(list)

    for row in rows:
        by_month[row["month"]].append(row)

    for month in sorted(by_month.keys(), reverse=True):
        items = with_percent(by_month[month], "rating_count")
        grouped.append({"month": month, "items": items})

    return grouped[:6]


def build_new_old_compare():
    rows = optional_query("""
        SELECT
            is_new_text,
            rating_count,
            meal_count,
            ROUND(avg_rating, 2) AS avg_rating,
            ROUND(good_rate, 2) AS good_rate
        FROM new_vs_old_meal
        ORDER BY is_new_text DESC
    """)

    return with_percent(rows, "rating_count")


def build_recommend_funnel():
    rows = optional_query("""
        SELECT
            `筛选阶段` AS stage,
            `菜品数量` AS meal_count
        FROM recommend_pool_funnel
    """)

    return with_percent(rows, "meal_count")


def build_new_potential_top():
    rows = optional_query("""
        SELECT
            meal_id,
            meal_name,
            rating_count,
            ROUND(avg_rating, 2) AS avg_rating,
            ROUND(good_rate, 2) AS good_rate,
            ROUND(potential_score, 2) AS potential_score
        FROM new_meal_potential_top10
        ORDER BY potential_score DESC
        LIMIT 10
    """)

    return with_percent(rows, "potential_score")


def build_wordcloud_words():
    rows = optional_query("""
        SELECT word, `count`
        FROM review_wordcloud_words
        ORDER BY `count` DESC
        LIMIT 30
    """)

    max_count = max([safe_float(r.get("count")) for r in rows], default=1) or 1
    min_count = min([safe_float(r.get("count")) for r in rows], default=0)
    span = max_count - min_count or 1

    colors = ["#ea580c", "#2563eb", "#16a34a", "#7c3aed", "#be123c", "#0f766e"]

    for i, r in enumerate(rows):
        scale = (safe_float(r.get("count")) - min_count) / span
        r["size"] = round(14 + scale * 18, 1)
        r["color"] = colors[i % len(colors)]

    return rows


def get_chart_embeds(files):
    chart_titles = {
        "01_rating_distribution_bar.html": "评分分布",
        "02_satisfaction_pie.html": "满意度占比",
        "03_hot_meal_top10.html": "热门菜品 Top10",
        "04_meal_type_value.html": "菜品类别价值",
        "05_daily_rating_trend.html": "每日评分趋势",
        "06_monthly_hot_meal_timeline.html": "月度热门菜品",
        "07_new_vs_old_meal.html": "新品与非新品对比",
        "08_recommend_pool_funnel.html": "推荐池筛选漏斗",
        "09_new_meal_potential_top10.html": "新品潜力 Top10",
        "10_review_wordcloud.html": "评论关键词词云",
    }

    return [
        {"title": chart_titles.get(file_name, file_name), "file": file_name}
        for file_name in files
        if (CHART_DIR / file_name).exists()
    ]

    
def to_float(value, default=0.0):
    if value is None:
        return default
    try:
        return float(value)
    except Exception:
        return default


def first_value(row, keys, default=None):
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return default


def add_percent(rows, value_keys, percent_key="percent"):
    if not rows:
        return rows

    values = []
    for row in rows:
        values.append(to_float(first_value(row, value_keys, 0)))

    max_value = max(values) if values else 0

    for row, value in zip(rows, values):
        if max_value > 0:
            row[percent_key] = round(value / max_value * 100, 2)
        else:
            row[percent_key] = 0

    return rows


def build_satisfaction(rows):
    color_map = {
        "好评": "#0f766e",
        "中评": "#fbbf24",
        "差评": "#ef4444"
    }

    if not rows:
        return {
            "conic_gradient": "conic-gradient(#0f766e 0 78.59%, #fbbf24 78.59% 90.25%, #ef4444 90.25% 100%)",
            "rows": []
        }

    ordered = []
    for level in ["好评", "中评", "差评"]:
        for row in rows:
            if str(row.get("rating_level")) == level:
                ordered.append(row)

    for row in rows:
        if row not in ordered:
            ordered.append(row)

    start = 0.0
    parts = []

    for row in ordered:
        level = str(row.get("rating_level"))
        percent = to_float(row.get("percent"))
        color = color_map.get(level, "#94a3b8")

        row["color"] = color
        row["percent"] = round(percent, 2)

        end = start + percent
        parts.append(f"{color} {start}% {end}%")
        start = end

    if start < 100:
        parts.append(f"#e5e7eb {start}% 100%")

    return {
        "conic_gradient": "conic-gradient(" + ", ".join(parts) + ")",
        "rows": ordered
    }


def build_trend(rows):
    width = 760
    height = 260
    left = 36
    right = 724
    top = 28
    bottom = 212

    if not rows:
        return {
            "width": width,
            "height": height,
            "points": "",
            "max_y": 0,
            "labels": []
        }

    values = []
    labels_all = []

    for row in rows:
        y = first_value(row, ["rating_count", "cnt", "count"], 0)
        values.append(to_float(y))

        label = first_value(row, ["review_date", "date", "day", "stat_date"], "")
        labels_all.append(str(label)[:10])

    max_y = max(values) if values else 0

    if max_y <= 0:
        return {
            "width": width,
            "height": height,
            "points": "",
            "max_y": 0,
            "labels": labels_all[:3]
        }

    points = []
    n = len(values)

    for i, value in enumerate(values):
        if n == 1:
            x = left
        else:
            x = left + (right - left) * i / (n - 1)

        y = bottom - (bottom - top) * value / max_y
        points.append(f"{round(x, 2)},{round(y, 2)}")

    if len(labels_all) >= 3:
        labels = [labels_all[0], labels_all[len(labels_all) // 2], labels_all[-1]]
    else:
        labels = labels_all

    return {
        "width": width,
        "height": height,
        "points": " ".join(points),
        "max_y": int(max_y),
        "labels": labels
    }


def build_monthly_hot(rows):
    if not rows:
        return []

    groups = {}

    for row in rows:
        month = first_value(row, ["month", "review_month", "stat_month"], "未知月份")
        groups.setdefault(str(month), []).append(row)

    result = []

    for month, items in groups.items():
        max_count = max([to_float(first_value(item, ["rating_count", "cnt", "count"], 0)) for item in items]) or 1

        new_items = []
        for idx, item in enumerate(items, start=1):
            rating_count = to_float(first_value(item, ["rating_count", "cnt", "count"], 0))
            item["rn"] = item.get("rn") or idx
            item["percent"] = round(rating_count / max_count * 100, 2)
            new_items.append(item)

        result.append({
            "month": month,
            "items": new_items
        })

    return result

def get_db_status():
    try:
        row = query_one("SELECT NOW() AS db_time")
        return {
            "ok": True,
            "message": "MySQL 连接正常",
            "db_time": row["db_time"].strftime("%Y-%m-%d %H:%M:%S")
        }
    except Exception as e:
        return {
            "ok": False,
            "message": "MySQL 连接失败，当前页面数据不是实时数据库数据",
            "db_time": None,
            "error": str(e)
        }


def get_table_names():
    rows = query_db("""
        SELECT
            TABLE_NAME AS table_name,
            TABLE_TYPE AS table_type
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
        ORDER BY TABLE_NAME
    """)
    return rows


def quote_table_name(table_name):
    table_names = {item["table_name"] for item in get_table_names()}
    if table_name not in table_names:
        abort(404)
    return "`" + table_name.replace("`", "``") + "`"


app = Flask(__name__)


@app.route("/")
def index():
    db_status = get_db_status()

    hot_cards = []
    new_cards = []

    if db_status["ok"]:
        try:
            hot_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    rating_count,
                    avg_rating,
                    good_rate,
                    '平台整体评分和热度较高' AS reason
                FROM v_hot_recommend
                ORDER BY avg_rating DESC, rating_count DESC
                LIMIT 6
            """)
        except Exception:
            hot_cards = []

        try:
            new_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    rating_count,
                    avg_rating,
                    good_rate,
                    potential_score AS score,
                    '新品综合表现较好' AS reason
                FROM v_new_meal_potential
                ORDER BY potential_score DESC
                LIMIT 6
            """)
        except Exception:
            new_cards = []

    return render_template(
        "index.html",
        title="首页",
        kpis=build_kpis() if db_status["ok"] else [],
        chart_embeds=get_chart_embeds([
            "05_daily_rating_trend.html",
            "06_monthly_hot_meal_timeline.html",
        ]),
        hot_cards=hot_cards,
        new_cards=new_cards
    )

@app.route("/dashboard")
def dashboard():
    return render_template(
        "dashboard.html",
        title="数据可视化",
        kpis=build_kpis(),
        rating_bars=build_rating_bars(),
        satisfaction=build_satisfaction_summary_db(),
        hot_meals=build_hot_meals(),
        type_stats=build_type_stats(),
        trend=build_daily_trend_svg(),
        monthly_hot=build_monthly_hot_groups(),
        new_old=build_new_old_compare(),
        funnel=build_recommend_funnel(),
        new_potential=build_new_potential_top(),
        wordcloud=build_wordcloud_words(),
        chart_embeds=get_chart_embeds([
            "05_daily_rating_trend.html",
            "06_monthly_hot_meal_timeline.html",
            "09_new_meal_potential_top10.html",
            "10_review_wordcloud.html",
        ]),
        update_time=get_update_time()
    )


@app.route("/database")
def database():
    db_status = get_db_status()

    if not db_status["ok"]:
        return render_template(
            "database.html",
            title="数据库",
            update_time="数据库连接失败",
            counts=[],
            db_status=db_status
        )

    tables = get_table_names()
    counts = []

    for item in tables:
        table_name = item["table_name"]
        table = quote_table_name(table_name)

        try:
            row = query_one(f"SELECT COUNT(*) AS cnt FROM {table}")
            cnt = row["cnt"] if row else 0
        except Exception:
            cnt = "无法统计"

        counts.append({
            "table_name": table_name,
            "table_type": item["table_type"],
            "cnt": cnt
        })

    return render_template(
        "database.html",
        title="数据库",
        update_time=db_status["db_time"],
        counts=counts,
        db_status=db_status
    )


@app.route("/database/table/<table_name>")
def database_table(table_name):
    db_status = get_db_status()

    if not db_status["ok"]:
        return render_template(
            "table_detail.html",
            title="数据库表详情",
            table_name=table_name,
            columns_info=[],
            rows=[],
            columns=[],
            db_status=db_status
        )

    table = quote_table_name(table_name)

    columns_info = query_db(f"SHOW FULL COLUMNS FROM {table}")
    columns = [c["Field"] for c in columns_info]
    rows = query_db(f"SELECT * FROM {table} LIMIT 20")

    return render_template(
        "table_detail.html",
        title=f"{table_name} 表结构",
        table_name=table_name,
        columns_info=columns_info,
        rows=rows,
        columns=columns,
        db_status=db_status
    )


@app.route("/similar")
def similar():
    keyword = request.args.get("keyword", "").strip()
    limit = request.args.get("limit", default=10, type=int)

    if limit < 10:
        limit = 10
    if limit > 500:
        limit = 500

    db_status = get_db_status()

    if not db_status["ok"]:
        return render_template(
            "similar.html",
            title="相似菜品推荐",
            keyword=keyword,
            rows=[],
            columns=[],
            limit=limit,
            next_limit=limit + 50,
            total=0,
            has_more=False,
            db_status=db_status
        )

    table = quote_table_name(SIMILAR_TABLE)

    columns_info = query_db(f"SHOW COLUMNS FROM {table}")
    columns = [c["Field"] for c in columns_info]

    where_sql = ""
    params = []

    if keyword:
        search_expr = "CONCAT_WS('|', " + ", ".join(
            [f"COALESCE(CAST(`{c}` AS CHAR), '')" for c in columns]
        ) + ") LIKE %s"
        where_sql = f"WHERE {search_expr}"
        params.append(f"%{keyword}%")

    total_row = query_one(f"SELECT COUNT(*) AS total FROM {table} {where_sql}", params)
    total = total_row["total"] if total_row else 0

    rows = query_db(
        f"SELECT * FROM {table} {where_sql} LIMIT %s",
        params + [limit]
    )

    return render_template(
        "similar.html",
        title="相似菜品推荐",
        keyword=keyword,
        rows=rows,
        columns=columns,
        limit=limit,
        next_limit=limit + 50,
        total=total,
        has_more=limit < total,
        db_status=db_status
    )


@app.route("/recommend")
def recommend():
    user_id = request.args.get("user_id", "").strip()

    sample_users = []
    user_profile = None
    preferences = []
    sections = []
    status = {
        "searched": False,
        "exists": False,
        "title": "默认推荐",
        "message": "当前未输入用户编号，展示平台热门高分和新品潜力菜品。"
    }

    db_status = get_db_status()

    if db_status["ok"]:
        try:
            sample_users = query_db("""
                SELECT user_id, COUNT(*) AS rating_count
                FROM user_meal_full
                GROUP BY user_id
                ORDER BY rating_count DESC
                LIMIT 10
            """)
        except Exception:
            sample_users = []

    if (not user_id) and db_status["ok"]:
        hot_cards = query_db("""
            SELECT
                meal_id,
                meal_name,
                meal_type,
                rating_count,
                avg_rating,
                good_rate,
                avg_rating AS score,
                '平台整体评分和热度较高' AS reason
            FROM v_hot_recommend
            ORDER BY avg_rating DESC, rating_count DESC
            LIMIT 6
        """)

        new_cards = query_db("""
            SELECT
                meal_id,
                meal_name,
                meal_type,
                rating_count,
                avg_rating,
                good_rate,
                potential_score AS score,
                '新品综合表现较好' AS reason
            FROM v_new_meal_potential
            ORDER BY potential_score DESC
            LIMIT 6
        """)

        sections.append({
            "title": "默认热门推荐",
            "cards": hot_cards
        })

        sections.append({
            "title": "默认新品推荐",
            "cards": new_cards
        })

    if user_id and db_status["ok"]:
        status["searched"] = True

        user_profile = query_one("""
            SELECT
                user_id,
                COUNT(*) AS rating_count,
                COUNT(DISTINCT meal_id) AS meal_count,
                ROUND(AVG(rating), 2) AS avg_rating
            FROM user_meal_full
            WHERE user_id = %s
            GROUP BY user_id
        """, [user_id])

        if user_profile:
            status["exists"] = True
            status["title"] = "老用户推荐"
            status["message"] = "系统已识别该用户，优先展示 ALS 协同过滤和类别偏好推荐。"

            preferences = query_db("""
                SELECT
                    meal_type,
                    COUNT(*) AS rating_count,
                    ROUND(AVG(rating), 2) AS avg_rating,
                    ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
                FROM user_meal_full
                WHERE user_id = %s
                GROUP BY meal_type
                ORDER BY rating_count DESC, avg_rating DESC
                LIMIT 5
            """, [user_id])

            als_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    ROUND(recommend_score, 2) AS score,
                    '根据用户历史评分行为推荐' AS reason
                FROM als_user_recommend
                WHERE user_id = %s
                ORDER BY recommend_score DESC
                LIMIT 10
            """, [user_id])

            sections.append({
                "title": "ALS 协同过滤推荐",
                "cards": als_cards
            })

            if preferences:
                favorite_type = preferences[0]["meal_type"]

                category_cards = query_db("""
                    SELECT
                        meal_id,
                        meal_name,
                        meal_type,
                        rating_count,
                        avg_rating,
                        good_rate,
                        avg_rating AS score,
                        '用户过去对该类别菜品评分较高' AS reason
                    FROM v_hot_recommend
                    WHERE meal_type = %s
                    ORDER BY avg_rating DESC, rating_count DESC
                    LIMIT 10
                """, [favorite_type])

                sections.append({
                    "title": "类别偏好推荐",
                    "cards": category_cards
                })

        else:
            status["exists"] = False
            status["title"] = "新用户冷启动推荐"
            status["message"] = "系统未查询到该用户评分记录，展示热门高分、新品潜力和稳定推荐池。"

            hot_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    rating_count,
                    avg_rating,
                    good_rate,
                    avg_rating AS score,
                    '平台整体评分和热度较高' AS reason
                FROM v_hot_recommend
                ORDER BY avg_rating DESC, rating_count DESC
                LIMIT 10
            """)

            new_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    rating_count,
                    avg_rating,
                    good_rate,
                    potential_score AS score,
                    '新品综合表现较好' AS reason
                FROM v_new_meal_potential
                ORDER BY potential_score DESC
                LIMIT 10
            """)

            stable_cards = query_db("""
                SELECT
                    meal_id,
                    meal_name,
                    meal_type,
                    rating_count,
                    avg_rating,
                    good_rate,
                    avg_rating AS score,
                    '稳定推荐池菜品，评分和好评率表现较稳定' AS reason
                FROM v_stable_recommend_pool
                ORDER BY avg_rating DESC, good_rate DESC, rating_count DESC
                LIMIT 10
            """)

            sections.append({
                "title": "热门高分推荐",
                "cards": hot_cards
            })

            sections.append({
                "title": "新品潜力推荐",
                "cards": new_cards
            })

            sections.append({
                "title": "稳定推荐池",
                "cards": stable_cards
            })

    return render_template(
        "recommend.html",
        title="智能推荐",
        user_id=user_id,
        sample_users=sample_users,
        status=status,
        user_profile=user_profile,
        preferences=preferences,
        sections=sections
    )


@app.route("/pyecharts")
def pyecharts_dashboard():
    return redirect(url_for("dashboard"))


@app.route("/pyecharts/chart/<path:file_name>")
def pyecharts_chart(file_name):
    chart_path = CHART_DIR / file_name

    if chart_path.parent != CHART_DIR or chart_path.suffix.lower() != ".html" or not chart_path.exists():
        abort(404)

    html = chart_path.read_text(encoding="utf-8")

    html = re.sub(
        r'class="chart-container" style="width:\s*\d+px;\s*height:\s*\d+px;\s*"',
        'class="chart-container" style="width:100%; height:100%;"',
        html
    )

    html = html.replace(
        "<body >",
        '<body style="margin:0; width:100vw; height:100vh; overflow:hidden; background:#fff;">'
    )

    html = html.replace(
        "</head>",
        "<style>html{margin:0;width:100%;height:100%;overflow:hidden;}body>.chart-container{width:100vw!important;height:100vh!important;}</style></head>"
    )

    html = html.replace(
        "</body>",
        """
<script>
window.addEventListener('resize', function () {
    Object.keys(window).forEach(function (key) {
        if (key.indexOf('chart_') === 0 && window[key] && window[key].resize) {
            window[key].resize();
        }
    });
});
setTimeout(function () { window.dispatchEvent(new Event('resize')); }, 80);
</script>
</body>
"""
    )

    return Response(html, content_type="text/html; charset=utf-8")

if __name__ == "__main__":

    app.run(host="0.0.0.0", port=5000, debug=True)