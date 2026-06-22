import pandas as pd

rating_path = "data/clean/user_meal_rating_clean.csv"
meal_path = "data/dim/meal_info.csv"

out_path = "data/clean/user_meal_full.csv"

rating_df = pd.read_csv(rating_path)

meal_df = pd.read_csv(meal_path)

full_df = pd.merge(
    rating_df,
    meal_df,
    on="MealID",
    how="left"
)

print("评分记录数：", len(full_df))
print("关联后缺失菜品数：", full_df["MealName"].isnull().sum())

full_df.to_csv(
    out_path,
    index=False,
    encoding="utf-8-sig"
)

print("保存路径：", out_path)