from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re
import pymysql
from flask import Flask, render_template, request, jsonify, abort, redirect, url_for, Response

app = Flask(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
CHART_DIR = BASE_DIR / "output" / "charts"

DB_CONFIG = {
    "host": "localhost",
    "user": "meal_user",
    "password": "meal123456",
    "database": "meal_recommend",
    "charset": "utf8mb4",
    "cursorclass": pymysql.cursors.DictCursor,
}


def get_conn():
    return pymysql.connect(**DB_CONFIG)


def query(sql, params=None):
    with get_conn() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall()


def query_one(sql, params=None):
    rows = query(sql, params)
    return rows[0] if rows else None


def optional_query(sql, params=None):
    try:
        return query(sql, params)
    except Exception as exc:
        print(f"[dashboard optional query skipped] {exc}")
        return []


def get_update_time():
    row = query_one("SELECT NOW() AS update_time")
    if not row:
        return ""
    value = row.get("update_time")
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def safe_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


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
    return [
        {"name": "评分记录数", "value": row["rating_count"], "unit": "条"},
        {"name": "用户数量", "value": row["user_count"], "unit": "人"},
        {"name": "菜品数量", "value": row["meal_count"], "unit": "个"},
        {"name": "平均评分", "value": row["avg_rating"], "unit": "分"},
        {"name": "好评率", "value": row["good_rate"], "unit": "%"},
    ]


def get_sample_users():
    return query("""
        SELECT user_id, COUNT(*) AS rating_count, ROUND(AVG(rating), 2) AS avg_rating
        FROM user_meal_full
        GROUP BY user_id
        ORDER BY rating_count DESC, avg_rating DESC
        LIMIT 10
    """)


def get_user_profile(user_id):
    return query_one("""
        SELECT
            user_id,
            COUNT(*) AS rating_count,
            COUNT(DISTINCT meal_id) AS meal_count,
            ROUND(AVG(rating), 2) AS avg_rating,
            ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
        FROM user_meal_full
        WHERE user_id = %s
        GROUP BY user_id
    """, (user_id,))


def get_user_preference(user_id):
    return query("""
        SELECT
            meal_type,
            COUNT(*) AS rating_count,
            ROUND(AVG(rating), 2) AS avg_rating,
            ROUND(AVG(CASE WHEN rating >= 4 THEN 1 ELSE 0 END) * 100, 2) AS good_rate
        FROM user_meal_full
        WHERE user_id = %s
        GROUP BY meal_type
        ORDER BY avg_rating DESC, rating_count DESC
        LIMIT 5
    """, (user_id,))


def normalize_recommend_row(row, recommend_type=None, reason=None, score_key="recommend_score"):
    score = row.get(score_key)
    if score is None:
        score = row.get("avg_rating", row.get("potential_score", 0))

    return {
        "meal_id": row.get("meal_id", ""),
        "meal_name": row.get("meal_name", ""),
        "meal_type": row.get("meal_type", ""),
        "score": round(safe_float(score), 4),
        "rating_count": row.get("rating_count", ""),
        "avg_rating": row.get("avg_rating", ""),
        "good_rate": row.get("good_rate", ""),
        "recommend_type": row.get("recommend_type") or recommend_type or "推荐",
        "reason": row.get("reason") or reason or "根据评分数据综合推荐",
    }


def get_hybrid_recommend(user_id):
    rows = query("""
        SELECT *
        FROM hybrid_recommend
        WHERE user_id = %s
        ORDER BY recommend_score DESC
        LIMIT 30
    """, (user_id,))
    return [
        normalize_recommend_row(
            r,
            recommend_type=r.get("recommend_type", "混合推荐"),
            reason=r.get("reason", "根据用户历史评分行为和平台菜品表现综合推荐")
        )
        for r in rows
    ]


def get_category_fallback(user_id, limit_num=10):
    pref = get_user_preference(user_id)
    if not pref:
        return []

    best_type = pref[0]["meal_type"]
    rows = query("""
        SELECT *
        FROM v_stable_recommend_pool
        WHERE meal_type = %s
          AND meal_id NOT IN (
              SELECT meal_id FROM user_meal_full WHERE user_id = %s
          )
        ORDER BY avg_rating DESC, good_rate DESC, rating_count DESC
        LIMIT %s
    """, (best_type, user_id, limit_num))

    return [
        normalize_recommend_row(
            r,
            recommend_type="类别偏好推荐",
            reason=f"用户历史评分中对“{best_type}”类别表现出较高偏好"
        )
        for r in rows
    ]


def get_hot_recommend(limit_num=10):
    rows = query("""
        SELECT *
        FROM v_hot_recommend
        ORDER BY avg_rating DESC, good_rate DESC, rating_count DESC
        LIMIT %s
    """, (limit_num,))
    return [
        normalize_recommend_row(
            r,
            recommend_type="热门高分推荐",
            reason="平台整体评分和热度较高，适合冷启动或补充推荐"
        )
        for r in rows
    ]


def get_stable_pool(limit_num=10):
    rows = query("""
        SELECT *
        FROM v_stable_recommend_pool
        ORDER BY avg_rating DESC, good_rate DESC, rating_count DESC
        LIMIT %s
    """, (limit_num,))
    return [
        normalize_recommend_row(
            r,
            recommend_type="稳定推荐池",
            reason="同时满足平均评分、评分次数和好评率筛选条件"
        )
        for r in rows
    ]


def get_new_potential(limit_num=10):
    rows = query("""
        SELECT *
        FROM v_new_meal_potential
        ORDER BY potential_score DESC, avg_rating DESC, rating_count DESC
        LIMIT %s
    """, (limit_num,))
    return [
        normalize_recommend_row(
            r,
            recommend_type="新品潜力推荐",
            reason="新品菜品中评分表现和潜力分较高，适合提升新品曝光"
        )
        for r in rows
    ]


def group_recommendations(cards):
    grouped = defaultdict(list)
    for card in cards:
        grouped[card["recommend_type"]].append(card)

    order = ["ALS协同过滤", "ALS 协同过滤", "类别偏好推荐", "热门高分推荐", "新品潜力推荐", "稳定推荐池", "混合推荐"]
    sections = []
    used = set()

    for name in order:
        if name in grouped:
            sections.append({"title": name, "cards": grouped[name]})
            used.add(name)

    for name, items in grouped.items():
        if name not in used:
            sections.append({"title": name, "cards": items})

    return sections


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


def build_satisfaction():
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
    return rows


def build_satisfaction_summary():
    rows = build_satisfaction()
    conic_gradient = "conic-gradient(" + ", ".join(
        f'{r["color"]} {sum(safe_float(x["percent"]) for x in rows[:i]):.2f}% {sum(safe_float(x["percent"]) for x in rows[:i + 1]):.2f}%'
        for i, r in enumerate(rows)
    ) + ")" if rows else "conic-gradient(#e5e7eb 0% 100%)"
    return {"rows": rows, "conic_gradient": conic_gradient}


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
        return {"points": "", "labels": [], "max_y": 0}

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


@app.route("/")
def index():
    return render_template(
        "index.html",
        kpis=build_kpis(),
        sample_users=get_sample_users(),
        hot_cards=get_hot_recommend(6),
        new_cards=get_new_potential(6),
        chart_embeds=get_chart_embeds([
            "05_daily_rating_trend.html",
            "06_monthly_hot_meal_timeline.html",
        ])
    )


@app.route("/dashboard")
def dashboard():
    return render_template(
        "dashboard.html",
        kpis=build_kpis(),
        rating_bars=build_rating_bars(),
        satisfaction=build_satisfaction_summary(),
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


@app.route("/recommend")
def recommend():
    user_id = request.args.get("user_id", "").strip()

    status = {
        "searched": bool(user_id),
        "exists": False,
        "mode": "default",
        "title": "推荐演示",
        "message": "输入用户编号后，系统会先通过 MySQL 检测用户是否存在，再选择个性化推荐或冷启动推荐策略。",
    }

    user_profile = None
    preferences = []
    cards = []

    if not user_id:
        cards = get_hot_recommend(6) + get_new_potential(6)
        status.update({
            "mode": "default",
            "title": "默认推荐",
            "message": "当前未输入用户编号，页面展示平台热门高分菜品和新品潜力菜品。",
        })
    else:
        user_profile = get_user_profile(user_id)

        if not user_profile:
            cards = get_hot_recommend(8) + get_new_potential(6) + get_stable_pool(6)
            status.update({
                "exists": False,
                "mode": "cold_start",
                "title": "新用户冷启动推荐",
                "message": "该用户暂无历史评分记录，系统已自动启用冷启动策略，推荐热门高分、新品潜力和稳定推荐池菜品。",
            })
        else:
            status["exists"] = True
            preferences = get_user_preference(user_id)
            hybrid_cards = get_hybrid_recommend(user_id)

            if hybrid_cards:
                cards = hybrid_cards
                status.update({
                    "mode": "hybrid",
                    "title": "老用户混合推荐",
                    "message": "该用户存在历史评分记录，系统优先展示预计算的混合推荐结果。",
                })
            else:
                cards = get_category_fallback(user_id, 8) + get_hot_recommend(6) + get_new_potential(4)
                status.update({
                    "mode": "fallback",
                    "title": "老用户偏好补充推荐",
                    "message": "该用户存在历史评分记录，但暂无预计算 ALS 推荐结果，系统根据其类别偏好、热门高分和新品潜力进行补充推荐。",
                })

    return render_template(
        "recommend.html",
        user_id=user_id,
        status=status,
        user_profile=user_profile,
        preferences=preferences,
        sections=group_recommendations(cards),
        sample_users=get_sample_users()
    )


@app.route("/similar")
def similar():
    keyword = request.args.get("keyword", "").strip()
    rows = []

    if keyword:
        like = f"%{keyword}%"
        rows = query("""
            SELECT *
            FROM als_meal_similar
            WHERE meal_id LIKE %s
               OR meal_name LIKE %s
               OR meal_type LIKE %s
            LIMIT 30
        """, (like, like, like))
    else:
        rows = query("""
            SELECT *
            FROM als_meal_similar
            LIMIT 30
        """)

    columns = list(rows[0].keys()) if rows else []

    return render_template(
        "similar.html",
        keyword=keyword,
        rows=rows,
        columns=columns
    )


@app.route("/database")
def database():
    tables = query("""
        SELECT TABLE_NAME AS table_name
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = 'meal_recommend'
        ORDER BY TABLE_NAME
    """)

    counts = []
    for t in tables:
        table_name = t.get("table_name") or t.get("TABLE_NAME")
        try:
            row = query_one(f"SELECT COUNT(*) AS cnt FROM `{table_name}`")
            counts.append({"table_name": table_name, "cnt": row["cnt"]})
        except Exception:
            counts.append({"table_name": table_name, "cnt": "无法统计"})

    return render_template("database.html", counts=counts, update_time=get_update_time())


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


@app.route("/api/recommend/<user_id>")
def api_recommend(user_id):
    profile = get_user_profile(user_id)
    if not profile:
        cards = get_hot_recommend(5) + get_new_potential(5)
        return jsonify({
            "user_id": user_id,
            "user_exists": False,
            "strategy": "cold_start",
            "items": cards
        })

    cards = get_hybrid_recommend(user_id)
    if not cards:
        cards = get_category_fallback(user_id, 5) + get_hot_recommend(5)

    return jsonify({
        "user_id": user_id,
        "user_exists": True,
        "strategy": "hybrid_or_fallback",
        "profile": profile,
        "items": cards
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
