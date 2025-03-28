import json
import requests
from elasticsearch import Elasticsearch
import psycopg2
from datetime import datetime
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed

with open("config.json", "r") as config_file:
    config = json.load(config_file)

MAX_THREADS = 10
ES_INDEX = config["elastic_master_index"] 
ES_HOST = "http://localhost:9200"
USER = config["postgres_user"]
PASSWORD = config["postgres_password"]
DB_NAME = config["postgres_database"]
TABLE_NAME = config["postgres_master_table"]
FOLLOW_FLAG = config["process_master_follow_id"]

es = Elasticsearch(ES_HOST)

def ensure_index_exists(index_name):
    mapping = {
        "mappings": {
            "properties": {
                "properties": {
                    "type": "object",
                    "dynamic": True,
                    "properties": {
                        "unknownLinkTo": {
                            "type": "object",
                            "dynamic": True,
                            "properties": {
                                "object": {
                                    "type": "object",
                                    "dynamic": True,
                                    "properties": {
                                        "addressEntity": {
                                            "type": "object",
                                            "dynamic": True
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        },
        "settings": {
            "index.mapping.total_fields.limit": 300000
        }
    }

    if not es.indices.exists(index=index_name):
        es.indices.create(index=index_name, body=mapping)
        print(f"Index '{index_name}' created with custom mapping.")
    else:
        try:
            es.indices.put_mapping(
                index=index_name,
                body=mapping["mappings"]
            )
            print(f"Mapping updated for index '{index_name}'.")
        except Exception as e:
            print(f"Warning: Could not update mapping: {e}")

def get_pending_data():
    connection = psycopg2.connect(
        dbname=DB_NAME,
        user=USER,
        password=PASSWORD,
        host="localhost",
        port=5432
    )
    cursor = connection.cursor()
    try:
        query = f"SELECT * FROM {TABLE_NAME} WHERE status = 'queue';"
        cursor.execute(query)
        rows = cursor.fetchall()
        pending_data = [
            dict(zip([desc[0] for desc in cursor.description], row))
            for row in rows
        ]
        return pending_data
    finally:
        cursor.close()
        connection.close()

def update_queue_status(oscode, status):
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=USER,
            password=PASSWORD,
            host="localhost",
            port=5432
        )
        cursor = conn.cursor()
        update_query = f"""
        UPDATE {TABLE_NAME}
        SET status = %s
        WHERE oscode = %s;
        """
        cursor.execute(update_query, (status, oscode))
        conn.commit()
    except psycopg2.Error as e:
        print(f"Error updating record: {e}")
    finally:
        if conn:
            cursor.close()
            conn.close()

def extract_ids_recursive(data, key="id"):
    ids = []
    if isinstance(data, dict):
        if key in data:
            ids.append(data[key])
        for value in data.values():
            ids.extend(extract_ids_recursive(value, key))
    elif isinstance(data, list):
        for item in data:
            ids.extend(extract_ids_recursive(item, key))
    return ids

def process_follow(data):
    ids = extract_ids_recursive(data)
    if not ids:
        return
   

    try:
        conn = psycopg2.connect(
            dbname=DB_NAME,
            user=USER,
            password=PASSWORD,
            host="localhost",
            port=5432
        )
        conn.autocommit = True
        cursor = conn.cursor()
        cursor.execute(f"SELECT record_id FROM {TABLE_NAME} ORDER BY record_id DESC LIMIT 1")
        last_record = cursor.fetchone()
        id = int(last_record[0][2:]) if last_record else 0

        for record in ids:
            id += 1
            record_id = "TF" + str(id).zfill(12)
            insert_query = f"""
            INSERT INTO {TABLE_NAME} (
                record_id, dataset_information, source, osurl, oscode, status
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """
            try:
                cursor.execute(insert_query, (record_id, "", "link", "", record, "queue"))
            except Exception as e:
                id -= 1
                pass
        cursor.close()
    except Exception as e:
        print(f"Error processing follow: {e}")
    finally:
        if conn:
            conn.close()

def process_item(item):
    url = f"http://127.0.0.1:8000/entities/{item['oscode']}"
    response = requests.get(url)
    if response.status_code == 200:
        enriched_data = response.json()
        enriched_data.update({
            "dataset_information": item['dataset_information'],
            "source": item['source'],
            "record_id": item['record_id'],
            "osurl": item['osurl'],
            "oscode": item['oscode']
        })

        if FOLLOW_FLAG:
            process_follow(enriched_data)
        def clean_data(data):
            if isinstance(data, dict):
                for key, value in data.items():
                    if isinstance(value, (dict, list)):
                        clean_data(value)
                    elif not isinstance(value, (str, int, float, bool, type(None))):
                        data[key] = str(value)  # Convert unsupported types to string
                    elif isinstance(data, list):
                        for i in range(len(data)):
                            if isinstance(data[i], (dict, list)):
                                clean_data(data[i])
                            elif not isinstance(data[i], (str, int, float, bool, type(None))):
                                data[i] = str(data[i])  # Convert unsupported types to string
                return data

        enriched_data = clean_data(enriched_data)
        if "agencyClient" in enriched_data:
            client = enriched_data["agencyClient"].get("client", {})
            if "incorporationDate" in client:
                raw_date = client["incorporationDate"]
                try:
                    client["incorporationDate"] = datetime.strptime(raw_date, "%Y-%m-%d").isoformat()
                except ValueError:
                    return f"Invalid date format for oscode {item['oscode']}: {raw_date}"

        ensure_index_exists(ES_INDEX)

        try:
            with open("good.json", "w") as f:
                f.write(json.dumps(enriched_data))
            es.index(index=ES_INDEX, document=enriched_data)

        except Exception as e:
            with open("bad.json", "w") as f:
                f.write(json.dumps(enriched_data))
            print(f"Error indexing document: {e}")

        update_queue_status(item["oscode"], "complete")
        return "success"
    else:
        return f"Failed to process oscode {item['oscode']} with status code {response.status_code}"

def process_queue():
    pending_data = get_pending_data()

    # Initialize the progress bar with the total number of tasks
    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor, tqdm(total=len(pending_data), desc="Processing Queue", leave=False) as progress_bar:
        futures = {executor.submit(process_item, item): item for item in pending_data}

        # Update the progress bar as each future completes
        for future in as_completed(futures):
           
            progress_bar.update(1)  


if __name__ == "__main__":
    process_queue()
