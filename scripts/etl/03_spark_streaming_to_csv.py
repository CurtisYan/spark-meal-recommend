from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, from_json, from_unixtime, to_timestamp,
    window, count, avg
)
from pyspark.sql.types import StructType, StructField, StringType, DoubleType, LongType


KAFKA_SERVER = "localhost:9092"
TOPIC_NAME = "meal_rating"


def main():
    spark = SparkSession.builder \
        .appName("MealRatingStreamingToCSV") \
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

    rating_df = kafka_df.selectExpr("CAST(value AS STRING) AS json_str") \
        .select(from_json(col("json_str"), schema).alias("data")) \
        .select("data.*")

    clean_df = rating_df \
        .dropna(subset=["UserID", "MealID", "Rating", "ReviewTime"]) \
        .filter((col("Rating") >= 1) & (col("Rating") <= 5)) \
        .withColumn("ReviewDate", to_timestamp(from_unixtime(col("ReviewTime"))))

    window_stat_df = clean_df \
        .withWatermark("ReviewDate", "1 minute") \
        .groupBy(window(col("ReviewDate"), "60 seconds")) \
        .agg(
            count("*").alias("RatingCount"),
            avg("Rating").alias("AvgRating")
        )

    result_df = window_stat_df.select(
        col("window.start").alias("WindowStart"),
        col("window.end").alias("WindowEnd"),
        col("RatingCount"),
        col("AvgRating")
    )

    query = result_df.writeStream \
        .outputMode("append") \
        .format("csv") \
        .option("path", "file:///opt/sparkcluster/mycode/spark-meal-recommend/data/stream_output/window_rating_stat") \
        .option("checkpointLocation", "file:///opt/sparkcluster/mycode/spark-meal-recommend/data/checkpoint/window_rating_stat") \
        .option("header", True) \
        .start()

    query.awaitTermination()


if __name__ == "__main__":
    main()