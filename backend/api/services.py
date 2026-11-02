import os,requests,boto3
from botocore.config import Config
from supabase import create_client

def db_client():
 return create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])

def verify_token(token):
 client=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_ANON_KEY"])
 result=client.auth.get_user(token)
 if not result or not result.user: raise ValueError("Invalid token")
 return result.user

def brevo_send(to_email,subject,html):
 r=requests.post("https://api.brevo.com/v3/smtp/email",
  headers={"api-key":os.environ["BREVO_API_KEY"],"accept":"application/json","content-type":"application/json"},
  json={"sender":{"name":os.getenv("BREVO_SENDER_NAME","NaijaPocket"),"email":os.environ["BREVO_SENDER_EMAIL"]},
        "to":[{"email":to_email}],"subject":subject,"htmlContent":html},timeout=20)
 r.raise_for_status()
 return r.json()

def r2():
 account=os.environ["R2_ACCOUNT_ID"]
 return boto3.client("s3",endpoint_url=os.getenv("R2_ENDPOINT_URL") or f"https://{account}.r2.cloudflarestorage.com",
  aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
  region_name="auto",config=Config(signature_version="s3v4"))
