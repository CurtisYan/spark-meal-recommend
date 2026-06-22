from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, from_json, from_unixtime, to_timestamp,
    length, when, window, count, avg
)
from pyspark.sql.types import StructType, StructField, StringType, DoubleType, LongType


KAFKA_SERVER = "localhost:9092"
TOPIC_NAME = "meal_rating"


def main():
    spark = SparkSession.builder \
        .appName("MealRatingStreamingETL") \
        .master("local[*]") \
        .getOrCreate()

    spark.sparkContext.setLogLevel("WARN")

    schema = StructType([
        StructField("UserID", StringType(), True),
        StructField("Rating", DoubleType(), True),
        StructField("ReviewTime", LongType(), True),
        StructField("Review", StringType(), True),
        StructField("MealID", StringType(), True)
    ])

    kafka_df = spark.readStream \
        .format("kafka") \
        .option("kafka.bootstrap.servers", KAFKA_SERVER) \
        .option("subscribe", TOPIC_NAME) \
        .option("startingOffsets", "latest") \
        .load()

    json_df = kafka_df.selectExpr("CAST(value AS STRING) AS json_str")

    rating_df = json_df.select(
        from_json(col("json_str"), schema).alias("data")
    ).select("data.*")

    clean_df = rating_df \
        .dropna(subset=["UserID", "MealID", "Rating", "ReviewTime"]) \
        .filter((col("Rating") >= 1) & (col("Rating") <= 5)) \
        .withColumn("ReviewDate", to_timestamp(from_unixtime(col("ReviewTime")))) \
        .withColumn("ReviewLength", length(col("Review"))) \
        .withColumn(
            "RatingLevel",
            when(col("Rating") >= 4, "好评")
            .when(col("Rating") == 3, "中评")
            .otherwise("差评")
        )

    # 输出清洗后的实时数据
    clean_query = clean_df.writeStream \
        .outputMode("append") \
        .format("console") \
        .option("truncate", False) \
        .start()

    # 60秒窗口统计：统计每分钟评分数量和平均评分
    window_stat_df = clean_df \
        .withWatermark("ReviewDate", "1 minute") \
        .groupBy(window(col("ReviewDate"), "60 seconds")) \
        .agg(
            count("*").alias("RatingCount"),
            avg("Rating").alias("AvgRating")
        )

    stat_query = window_stat_df.writeStream \
        .outputMode("update") \
        .format("console") \
        .option("truncate", False) \
        .start()

    clean_query.awaitTermination()
    stat_query.awaitTermination()


if __name__ == "__main__":
    main()