import boto3
from config import AWS_ACCESS_KEY, AWS_SECRET_KEY, AWS_REGION

# Initialize AWS Clients
s3 = boto3.client(
    "s3",
    aws_access_key_id=AWS_ACCESS_KEY,
    aws_secret_access_key=AWS_SECRET_KEY,
    region_name=AWS_REGION
)

athena = boto3.client(
    "athena",
    aws_access_key_id=AWS_ACCESS_KEY,
    aws_secret_access_key=AWS_SECRET_KEY,
    region_name=AWS_REGION
)

# def upload_file_to_s3(file, bucket_name, s3_path):
#     """
#     Uploads a file to the specified S3 bucket and path.

#     :param file: File-like object to upload.
#     :param bucket_name: Name of the S3 bucket.
#     :param s3_path: Path in the S3 bucket where the file will be stored.
#     """
#     try:
#         s3.upload_fileobj(file, bucket_name, s3_path)
#         print(f"File uploaded to S3: s3://{bucket_name}/{s3_path}")
#     except Exception as e:
#         print(f"Error uploading file to S3: {e}")
#         raise

def upload_file_to_s3(file, bucket_name, s3_path):
    """
    Uploads a Streamlit uploaded file to S3 with correct file handling.

    :param uploaded_file: Streamlit UploadedFile object.
    :param bucket_name: Target S3 bucket.
    :param folder: S3 folder where file will be saved.
    """
    try:
        # Extract original filename from streamlit uploader
        filename = uploaded_file.name  

        # Construct S3 path
        s3_path = f"{folder}/{filename}"

        # Reset pointer to beginning (VERY IMPORTANT)
        uploaded_file.seek(0)

        # Upload to S3
        s3.upload_fileobj(uploaded_file, bucket_name, s3_path)

        print(f"Uploaded to: s3://{bucket_name}/{s3_path}")
        return s3_path

    except Exception as e:
        print(f"Error uploading file to S3: {e}")
        raise