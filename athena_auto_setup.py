import boto3
import time


def wait_for_completion(client, execution_id):
    """Waits until Athena finishes executing SQL."""
    while True:
        result = client.get_query_execution(QueryExecutionId=execution_id)
        state = result["QueryExecution"]["Status"]["State"]

        if state in ["SUCCEEDED", "FAILED", "CANCELLED"]:
            return state

        time.sleep(1)


def run_athena_query(query, database, output_bucket, region):
    """Runs SQL on Athena and waits for completion."""
    athena = boto3.client("athena", region_name=region)

    response = athena.start_query_execution(
        QueryString=query,
        QueryExecutionContext={"Database": database},
        ResultConfiguration={
            "OutputLocation": f"s3://{output_bucket}/athena-results/"
        },
    )

    execution_id = response["QueryExecutionId"]
    status = wait_for_completion(athena, execution_id)

    if status != "SUCCEEDED":
        raise Exception(f"Query failed with state: {status}")

    return status


def create_athena_database(database, output_bucket, region):
    """Creates Athena database if it does not exist."""
    query = f"CREATE DATABASE IF NOT EXISTS {database}"
    print(f"Creating database: {database}")
    run_athena_query(query, database, output_bucket, region)
    print(f"Database `{database}` is ready.")


def create_athena_table(database, table_name, s3_location, schema_dict, output_bucket, region):
    """
    Creates Athena external table from supplied schema.

    schema_dict example:
    {
        "model": "string",
        "year": "int",
        "region": "string",
        "color": "string",
        "price_usd": "double"
    }
    """

    columns = ",\n".join([f"{col} {dtype}" for col, dtype in schema_dict.items()])

    query = f"""
    CREATE EXTERNAL TABLE IF NOT EXISTS {table_name} (
        {columns}
    )
    ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe'
    WITH SERDEPROPERTIES (
        'serialization.format' = ',',
        'field.delim' = ','
    )
    LOCATION 's3://{s3_location}'
    TBLPROPERTIES ('skip.header.line.count'='1');
    """

    print(f"Creating table: {database}.{table_name}")
    run_athena_query(query, database, output_bucket, region)
    print(f"Table `{table_name}` created successfully.")


def auto_setup_athena(database, table_name, s3_bucket, s3_prefix, schema, region):
    """
    Automatically creates:
        - Database
        - Table

    Example usage:
    auto_setup_athena(
        database="car_db",
        table_name="car_sales",
        s3_bucket="mybucket",
        s3_prefix="raw/",
        schema={"model": "string", "price": "double"},
        region="us-east-1"
    )
    """

    output_bucket = s3_bucket
    s3_path = f"{s3_bucket}/{s3_prefix}"

    create_athena_database(database, output_bucket, region)

    create_athena_table(
        database=database,
        table_name=table_name,
        s3_location=s3_path,
        schema_dict=schema,
        output_bucket=output_bucket,
        region=region,
    )
