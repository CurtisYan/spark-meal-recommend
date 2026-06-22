import json
import time
from kafka import KafkaProducer


INPUT_FILE = "data/raw/user_meal_rating.json"
KAFKA_SERVER = "localhost:9092"
TOPIC_NAME = "meal_rating"


def create_producer():
    producer = KafkaProducer(
        bootstrap_servers=KAFKA_SERVER,
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8")
    )
    return producer


def main():
    producer = create_producer()

    send_count = 0
    error_count = 0

    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            try:
                data = json.loads(line)

                producer.send(TOPIC_NAME, value=data)
                send_count += 1

                print("已发送第", send_count, "条数据：", data)

                time.sleep(0.01)

            except Exception as e:
                error_count += 1
                print("发送失败：", line)
                print("错误原因：", e)

    producer.flush()
    producer.close()

    print("成功发送记录：", send_count)
    print("异常数：", error_count)


if __name__ == "__main__":
    main()