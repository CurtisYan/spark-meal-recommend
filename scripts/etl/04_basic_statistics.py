import pandas as pd


INPUT_FILE = "data/clean/user_meal_full.csv"
OUTPUT_FILE = "data/result/basic_statistics.csv"


def main():
    df = pd.read_csv(INPUT_FILE)

    total_count = len(df)
    user_count = df["UserID"].nunique()
    meal_count = df["MealID"].nunique()

    rating_mean = df["Rating"].mean()
    rating_median = df["Rating"].median()
    rating_mode = df["Rating"].mode()[0]
    rating_std = df["Rating"].std()
    rating_min = df["Rating"].min()
    rating_max = df["Rating"].max()

    review_length_mean = df["ReviewLength"].mean()
    review_length_median = df["ReviewLength"].median()
    review_length_mode = df["ReviewLength"].mode()[0]
    review_length_std = df["ReviewLength"].std()

    result = pd.DataFrame([
        ["总评分记录数", total_count],
        ["用户数量", user_count],
        ["菜品数量", meal_count],
        ["评分平均值", round(rating_mean, 4)],
        ["评分中位数", round(rating_median, 4)],
        ["评分众数", rating_mode],
        ["评分标准差", round(rating_std, 4)],
        ["评分最小值", rating_min],
        ["评分最大值", rating_max],
        ["评论长度平均值", round(review_length_mean, 4)],
        ["评论长度中位数", round(review_length_median, 4)],
        ["评论长度众数", review_length_mode],
        ["评论长度标准差", round(review_length_std, 4)]
    ], columns=["统计指标", "统计结果"])

    print("基础统计指标：")
    print(result)

    result.to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")
    print("统计结果已保存：", OUTPUT_FILE)

    print("\n按菜品类别统计评分：")
    type_stat = df.groupby("MealType").agg(
        RatingCount=("Rating", "count"),
        AvgRating=("Rating", "mean"),
        MedianRating=("Rating", "median"),
        StdRating=("Rating", "std")
    ).reset_index()

    type_stat["AvgRating"] = type_stat["AvgRating"].round(4)
    type_stat["StdRating"] = type_stat["StdRating"].round(4)

    print(type_stat)

    type_stat.to_csv("data/result/meal_type_basic_statistics.csv", index=False, encoding="utf-8-sig")
    print("类别统计结果保存在：data/result/meal_type_basic_statistics.csv")


if __name__ == "__main__":
    main()