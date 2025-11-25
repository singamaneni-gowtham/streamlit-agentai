import streamlit as st
from athena_auto_setup import auto_setup_athena
from config import AWS_S3_PREFIX, AWS_BUCKET_NAME, ATHENA_DATABASE, ATHENA_TABLE, AWS_REGION
from aws_clients import s3
from openai import OpenAI, RateLimitError
from utils import generate_sql, run_athena_query, render_dynamic_chart, generate_chart_summary, clean_schema,show_temp_message
import pandas as pd
import io
import re

# Define the schema for the Athena table (default)
SCHEMA = {
    "column1": "string",
    "column2": "int",
    "column3": "double"
}
if "file_processed" not in st.session_state:
    st.session_state["file_processed"] = False
# =========================================================
# FILE UPLOAD → S3 → DYNAMIC TABLE NAME
# =========================================================
st.header("🤖 Query AI")
uploaded_file = st.file_uploader("📤 Please click & Upload CSV")

# checking for re-run the upload process with file-processed flag
if "file_processed" not in st.session_state:
    st.session_state["file_processed"] = False
if "last_uploaded_name" not in st.session_state:
    st.session_state["last_uploaded_name"] = ""

if uploaded_file:
    # If a new file is uploaded, reset the processed flag
    if uploaded_file.name != st.session_state["last_uploaded_name"]:
        st.session_state["file_processed"] = False
        st.session_state["last_uploaded_name"] = uploaded_file.name

    # Only process if not processed
    if not st.session_state["file_processed"]:
        file_name = uploaded_file.name

        # Generate dynamic Athena table name (first 4 alphanumeric chars)
        base_name = re.sub(r'\W+', '', file_name.split('.')[0])
        user_table_name = base_name[:4].lower()
        st.session_state['current_table_name'] = user_table_name

        s3_key = f"{AWS_S3_PREFIX}{file_name}"

        # Read CSV and extract headers
        csv_data = pd.read_csv(uploaded_file)
        headers = csv_data.columns.tolist()

        # Build schema dynamically
        headers_raw = {header: "string" for header in headers}
        SCHEMA = clean_schema(headers)

        uploaded_file.seek(0)
        s3.upload_fileobj(uploaded_file, AWS_BUCKET_NAME, s3_key)

        show_temp_message(f"✅ File uploaded to S3: {s3_key}", msg_type="success", seconds=2)
        show_temp_message(f"Athena table will be created with name: `{user_table_name}`", msg_type="info", seconds=2)

        # Setup Athena table
        with st.spinner("Setting up Athena database and table..."):
            auto_setup_athena(
                database=ATHENA_DATABASE,
                table_name=user_table_name,
                s3_bucket=AWS_BUCKET_NAME,
                s3_prefix=AWS_S3_PREFIX,
                schema=SCHEMA,
                region=AWS_REGION
            )

        show_temp_message(f"Athena database and table `{user_table_name}` setup completed!", msg_type="success", seconds=2)
        st.session_state["file_processed"] = True

# =========================================================
# USER QUESTION
# =========================================================
st.subheader("🤖 Ask a question about your dataset")
table_name = st.session_state.get("current_table_name", "")
if table_name != "":
    user_question = st.text_input(
        f"Example: Show all Records from table {st.session_state['current_table_name']}"
    )
else:
    user_question = st.text_input(
        "Example: Upload a file first to generate a table"
    )
# =========================================================
# RUN QUERY PIPELINE
# =========================================================
run_query_clicked = st.button("Run Query", key="run_query_button")

if run_query_clicked or 'df' in st.session_state:
    if not user_question:
        st.error("Please enter a question.")
    else:

        # Only run SQL + Athena when button is clicked
        if run_query_clicked:
            # ------------------------------
            # Generate SQL safely
            # ------------------------------
            with st.spinner("Generating SQL using AI..."):
                try:
                    sql_query = generate_sql(user_question)
                except Exception:
                    st.error("Failed to generate SQL from your question. Please try rephrasing.")
                    sql_query = None

            if sql_query:
                st.code(sql_query, language="sql")

                # ------------------------------
                # Run SQL on Athena safely
                # ------------------------------
                with st.spinner("Running SQL on Athena..."):
                    try:
                        df = run_athena_query(sql_query)

                        if df.empty:
                            show_temp_message("Query returned no results.", msg_type="info", seconds=2)
                            st.session_state.df = pd.DataFrame()
                        else:
                            show_temp_message("Query completed!", msg_type="success", seconds=2)
                            st.session_state.df = df

                    except Exception as e:
                        error_msg = str(e)

                        if "Table" in error_msg:
                            st.error("Athena table not found. Please upload a CSV first.")
                        elif "Column" in error_msg:
                            st.error("Some columns in your query do not exist in the table. Please check your query or uploaded CSV.")
                        else:
                            st.error("Failed to execute the query. Please check your question or try again later.")

                        # Keep df safe for rest of the app
                        st.session_state.df = pd.DataFrame()

            # ------------------------------
            # Generate Summary Based on Chart/Data
            # ------------------------------
        if 'df' in st.session_state and not st.session_state.df.empty:
            st.subheader("📝 AI Summary")
            try:
                summary_text = generate_chart_summary(
                    st.session_state.df,
                    user_question
                )
            except Exception as e:
                summary_text = f"Summary unavailable: {e}"

            st.write(summary_text)
        # ------------------------------
        # Render Charts
        # ------------------------------
            try:
                chart_info = render_dynamic_chart(
                    st.session_state.df,
                    section_title="📊 Interactive Charts"
                )
            except Exception as e:
                st.warning(f"Chart could not be rendered: {e}")
                chart_info = None

            
            
