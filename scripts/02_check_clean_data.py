import json
import pandas as pd

raw_path = "data/raw/user_meal_rating.json"
clean_path = "data/clean/user_meal_rating_clean.csv"
report_path = "data/clean/data_quality_report.csv"

rows = []
bad_count = 0

with open(raw_path, "r", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line == "":
            continue

        try:
            data = json.loads(line)
            rows.append(data)
        except:
            bad_count = bad_count + 1

df = pd.DataFrame(rows)

print("原始读取记录数：", len(df))
print("异常格式行数：", bad_count)

print("\n各字段缺失值：")
print(df.isnull().sum())

duplicate_count = df.duplicated().sum()
print("\n完全重复记录数：", duplicate_count)

df["Rating"] = pd.to_numeric(df["Rating"], errors="coerce")
df["ReviewTime"] = pd.to_numeric(df["ReviewTime"], errors="coerce")
df["Review"] = df["Review"].fillna("")

rating_error_count = df[(df["Rating"] < 1) | (df["Rating"] > 5)]["Rating"].count()
print("评分异常记录数：", rating_error_count)

df["ReviewDate"] = pd.to_datetime(df["ReviewTime"], unit="s", errors="coerce")
df["ReviewLength"] = df["Review"].apply(len)

def get_rating_level(rating):
    if rating >= 4:
        return "好评"
    elif rating == 3:
        return "中评"
    else:
        return "差评"

df["RatingLevel"] = df["Rating"].apply(get_rating_level)

# 去除完全重复值、缺失关键字段、评分异常记录
clean_df = df.drop_duplicates()
clean_df = clean_df.dropna(subset=["UserID", "MealID", "Rating", "ReviewTime"])
clean_df = clean_df[(clean_df["Rating"] >= 1) & (clean_df["Rating"] <= 5)]

print("\n清洗后记录数：", len(clean_df))
print("用户数量：", clean_df["UserID"].nunique())
print("菜品数量：", clean_df["MealID"].nunique())

print("\n评分分布：")
print(clean_df["Rating"].value_counts().sort_index())

print("\n评分统计：")
print(clean_df["Rating"].describe())

import os
os.makedirs("data/clean", exist_ok=True)

clean_df.to_csv(clean_path, index=False, encoding="utf-8-sig")

report = pd.DataFrame({
    "项目": [
        "原始读取记录数",
        "异常格式行数",
        "完全重复记录数",
        "评分异常记录数",
        "清洗后记录数",
        "用户数量",
        "菜品数量"
    ],
    "数值": [
        len(df),
        bad_count,
        duplicate_count,
        rating_error_count,
        len(clean_df),
        clean_df["UserID"].nunique(),
        clean_df["MealID"].nunique()
    ]
})

report.to_csv(report_path, index=False, encoding="utf-8-sig")

print("\n清洗数据保存路径：", clean_path)
print("质量报告保存路径：", report_path)