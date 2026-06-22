import json
import pandas as pd

raw_path = "data/raw/user_meal_rating.json"
out_path = "data/dim/meal_info.csv"

rows = []
bad_count = 0

# 一行一行读取，避免某一行格式异常导致整个文件读取失败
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

meal_df = df[["MealID"]].drop_duplicates()
meal_df = meal_df.sort_values("MealID").reset_index(drop=True)

meal_types = [
    "川湘风味", "粤式家常", "江浙小炒", "北方面食", "烧烤炸物",
    "轻食简餐", "汤粥炖品", "米饭套餐", "地方特色", "甜品饮品"
]

meal_names = [
    "川香回锅肉", "蜜汁叉烧饭", "糖醋里脊", "牛肉拉面", "香烤鸡翅",
    "鸡胸肉沙拉", "皮蛋瘦肉粥", "黑椒牛柳饭", "黄焖鸡米饭", "双皮奶"
]

meal_df["MealName"] = ""
meal_df["MealType"] = ""

for i in range(len(meal_df)):
    index = i % len(meal_types)
    meal_df.loc[i, "MealType"] = meal_types[index]
    meal_df.loc[i, "MealName"] = meal_names[index] + str(i + 1)

meal_df["IsNew"] = 0

# 将后 15% 的菜品作为模拟新品，用于后面的冷启动推荐
new_start = int(len(meal_df) * 0.85)
meal_df.loc[new_start:, "IsNew"] = 1

meal_df = meal_df[["MealID", "MealName", "MealType", "IsNew"]]
meal_df.to_csv(out_path, index=False, encoding="utf-8-sig")

print("菜品维度表生成完成")
print("原始评分记录数：", len(df))
print("跳过异常行数：", bad_count)
print("用户数量：", df["UserID"].nunique())
print("菜品数量：", len(meal_df))
print("新品数量：", meal_df["IsNew"].sum())
print("输出文件：", out_path)