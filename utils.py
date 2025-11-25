from openai_client import client
from aws_clients import athena
from config import ATHENA_DATABASE, ATHENA_TABLE, ATHENA_OUTPUT
import pandas as pd
import streamlit as st
import re
from openai import OpenAI,APIError, RateLimitError, APITimeoutError
# from openai.error import RateLimitError
import time
from rapidfuzz import process



def get_table_schema(df):
    schema = []
    for col, dtype in df.dtypes.items():
        athena_type = "string"
        if "int" in str(dtype):
            athena_type = "int"
        elif "float" in str(dtype):
            athena_type = "double"
        elif "bool" in str(dtype):
            athena_type = "boolean"
        schema.append(f"{col} {athena_type}")
    return ", ".join(schema)
# =======================================================
# SQL GENERATION
# =======================================================
def generate_sql(question):
    """
    Generates a SQL query for Athena based on the user question,
    dynamically using the table name from session state.
    """

    # Get the dynamic table name from session state
    table_name = st.session_state.get('current_table_name')
    if not table_name:
        raise ValueError("No table name found in session. Upload a CSV first.")

    prompt = f"""
    You are an expert SQL generator. Convert the user question
    into a valid SQL query for AWS Athena.

    Table: {table_name}
    Database: {ATHENA_DATABASE}

    IMPORTANT:
      - Only output SQL (no explanation).
      - Athena uses Presto syntax.

    User Question: "{question}"
    """

    response = client.responses.create(
        model="gpt-4o-mini",
        input=prompt
    )

    sql = response.output_text

    # Clean the SQL in case the model added Markdown code fences
    sql = sql.strip()
    if sql.startswith("```") and sql.endswith("```"):
        sql = "\n".join(sql.split("\n")[1:-1])

    return sql
# =======================================================
# ATHENA QUERY EXECUTION
# =======================================================
def run_athena_query(sql):
    # Ensure SQL is clean (strip whitespace, remove backticks)
    sql = sql.strip()
    if sql.startswith("```") and sql.endswith("```"):
        sql = "\n".join(sql.split("\n")[1:-1])

    try:
        query_id = athena.start_query_execution(
            QueryString=sql,
            QueryExecutionContext={"Database": ATHENA_DATABASE},
            ResultConfiguration={"OutputLocation": ATHENA_OUTPUT}
        )["QueryExecutionId"]

        # Wait until query completes
        status = "RUNNING"
        while status in ["RUNNING", "QUEUED"]:
            result = athena.get_query_execution(QueryExecutionId=query_id)
            status = result["QueryExecution"]["Status"]["State"]

        if status != "SUCCEEDED":
            error_message = result["QueryExecution"]["Status"].get("StateChangeReason", "Unknown error")
            raise Exception(f"Athena query failed: {error_message}")

        # Fetch results
        result = athena.get_query_results(QueryExecutionId=query_id)

        # Convert to dataframe
        columns = [col["VarCharValue"] for col in result["ResultSet"]["Rows"][0]["Data"]]
        rows = []
        for row in result["ResultSet"]["Rows"][1:]:
            rows.append([col.get("VarCharValue", None) for col in row["Data"]])

        return pd.DataFrame(rows, columns=columns)

    except Exception as e:
        print(f"Query Execution ID: {query_id}")
        raise Exception(f"Athena query failed: {str(e)}")
# ========================================================
# DYNAMIC CHART RENDERING
# ========================================================
def render_dynamic_chart(df: pd.DataFrame, section_title: str = "Visualize Your Data"):
    """
    Display a dynamic, fully reactive chart based on user's selection from a dataframe.

    :param df: Pandas DataFrame containing the query results
    :param section_title: Section title for Streamlit
    """
    st.subheader(section_title)

    numeric_cols = df.select_dtypes(include=['int', 'float']).columns.tolist()
    categorical_cols = df.select_dtypes(include=['object']).columns.tolist()

    if not numeric_cols and not categorical_cols:
        st.info("No data available to chart.")
        return

    # -----------------------------
    # Chart type selection
    # -----------------------------
    if 'chart_type' not in st.session_state:
        st.session_state.chart_type = "Bar Chart"

    chart_type = st.selectbox(
        "Select chart type",
        ["Bar Chart", "Line Chart", "Area Chart"],
        index=["Bar Chart", "Line Chart", "Area Chart"].index(st.session_state.chart_type),
        key='chart_type'
    )

    # -----------------------------
    # Numeric columns aggregation
    # -----------------------------
    if numeric_cols:
        if 'selected_numeric' not in st.session_state:
            st.session_state.selected_numeric = [numeric_cols[0]]

        selected_numeric = st.multiselect(
            "Select numeric columns to visualize",
            numeric_cols,
            default=st.session_state.selected_numeric,
            key='selected_numeric'
        )

        if 'group_by_cat' not in st.session_state:
            st.session_state.group_by_cat = "None"

        group_by_cat = st.selectbox(
            "Group by categorical column (optional)",
            ["None"] + categorical_cols,
            index=0,
            key='group_by_cat'
        )

        if 'agg_func' not in st.session_state:
            st.session_state.agg_func = "sum"

        agg_func = st.selectbox(
            "Select aggregation function",
            ["sum", "mean", "count", "max", "min"],
            index=["sum", "mean", "count", "max", "min"].index(st.session_state.agg_func),
            key='agg_func'
        )

        # Prepare chart data
        if group_by_cat != "None":
            chart_data = df.groupby(group_by_cat)[selected_numeric].agg(agg_func).reset_index()
            chart_data = chart_data.set_index(group_by_cat)
        else:
            chart_data = pd.DataFrame({col: [getattr(df[col], agg_func)()] for col in selected_numeric})

    # -----------------------------
    # Categorical counts
    # -----------------------------
    else:
        if 'selected_cat' not in st.session_state:
            st.session_state.selected_cat = categorical_cols[0]

        selected_cat = st.selectbox(
            "Select categorical column to count",
            categorical_cols,
            index=0,
            key='selected_cat'
        )

        chart_data = df[selected_cat].value_counts().to_frame()
        chart_data.columns = ["Count"]

    # -----------------------------
    # Render chart
    # -----------------------------
    if chart_type == "Bar Chart":
        st.bar_chart(chart_data)
    elif chart_type == "Line Chart":
        st.line_chart(chart_data)
    elif chart_type == "Area Chart":
        st.area_chart(chart_data)

# ========================================================

# generate summary function
# def generate_chart_summary(df, user_question, chart_info=None):

#     client = OpenAI()
#     preview = df.head(20).to_dict(orient="records")

#     summary_prompt = f"""
#     You are a data analyst. Write a short 1–2 sentence summary of the chart/data.
#     Include:
#     - key counts (like how many blue cars, etc.)
#     - any simple trend or pattern
#     Do NOT output code, tables, or Markdown.

#     USER QUESTION: {user_question}

#     DATA PREVIEW (JSON):
#     {preview}

#     CHART INFO:
#     {chart_info}
#     """

#     try:
#         response = client.responses.create(
#             model="gpt-4o-mini",
#             input=summary_prompt
#         )
#         summary = response.output_text.strip()
#     except RateLimitError:
#         summary = "No summary due to rate limit."
#     except Exception as e:  # <- capture the exception
#         summary = f"Summary unavailable: {e}"  # <- use 'e', not 'error'

#     return summary


def generate_chart_summary(df, user_question):
    """
    Generate a short 1–2 sentence summary of the DataFrame
    based on the user question, using all rows.
    """
    client = OpenAI()

    # Convert the full DataFrame to a list of dictionaries
    # preview = df.head(20).to_dict(orient="records")
    agg = {
        "total_rows": len(df)  # overall count
    }
    for col in df.columns:
        if df[col].dtype == 'object':  # categorical
            top_counts = df[col].value_counts().nlargest(10).to_dict()  # only top 10
            agg[col] = top_counts
        else:  # numeric
            agg[col] = {
                "min": round(df[col].min(), 2),
                "max": round(df[col].max(), 2),
                "mean": round(df[col].mean(), 2),
                "sum": round(df[col].sum(), 2)
            }

    summary_prompt = f"""
    You are a data analyst. Write a short 1–2 sentence summary of the dataset.
    Include:
    - overall row count
    - key counts for top categorical values
    - simple numeric trends (like min, max, mean)
    Do NOT output code, tables, or Markdown.

    USER QUESTION: {user_question}

    AGGREGATED DATA:
    {agg}
    """

    try:
        response = client.responses.create(
            model="gpt-4o-mini",
            input=summary_prompt
        )
        summary = response.output_text.strip()
    except RateLimitError:
        summary = "No summary due to rate limit."
    except Exception as e:
        summary = f"Summary unavailable: {e}"

    return summary

# ========================================================
#clean schema and make it to lower case and insert into athena table coloums names
# ========================================================

def clean_column_name(col_name: str) -> str:
    """
    Cleans a column name to contain only letters and convert to lowercase.
    Non-letter characters are removed entirely.
    """
    # Keep only letters
    clean_name = re.sub(r'[^a-zA-Z]+', '', col_name)
    
    # Convert to lowercase
    return clean_name.lower()


def clean_schema(headers: list[str], default_type: str = "string") -> dict:
    """
    Returns a dictionary with sanitized column names and default type.
    Only letters in column names, lowercase.
    Example:
        headers = ["id1", "user/email", "date-of-birth"]
        returns {'id': 'string', 'useremail': 'string', 'dateofbirth': 'string'}
    """
    return {clean_column_name(header): default_type for header in headers}
# =======================================================
# auto disapper messages 
# =======================================================


def show_temp_message(message: str, msg_type: str = "info", seconds: int = 2):
    """
    Displays a Streamlit message (success, info, warning, error) that disappears after a few seconds.

    Args:
        message (str): The message text.
        msg_type (str): One of 'success', 'info', 'warning', 'error'.
        seconds (int): How many seconds the message should be visible.
    """
    placeholder = st.empty()
    
    with placeholder:
        if msg_type == "success":
            st.success(message)
        elif msg_type == "info":
            st.info(message)
        elif msg_type == "warning":
            st.warning(message)
        elif msg_type == "error":
            st.error(message)
        else:
            st.info(message)  # fallback
    
    time.sleep(seconds)
    placeholder.empty()
# =======================================================
# rapidfuzz words
#======================================================


def map_user_input_to_columns(user_text, columns, threshold=70):
    """
    Maps user query words to closest matching column names in Athena table.
    Returns a list of matched columns.
    """
    user_text = user_text.lower()
    matched_cols = []

    # split user text into words
    words = user_text.split()

    for word in words:
        match = process.extractOne(word, columns)
        if match and match[1] >= threshold:  # match[1] is similarity score
            matched_cols.append(match[0])

    # remove duplicates
    return list(set(matched_cols))