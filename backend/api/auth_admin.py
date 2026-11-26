"""
Dedicated Auth Admin Module for User Registration.
Encapsulates Supabase Auth Admin user creation.
"""
import os

def create_supabase_auth_user(email, password, full_name):
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        return None
    from supabase import create_client
    sb_admin = create_client(url, key)
    return sb_admin.auth.admin.create_user({
        "email": email,
        "password": password,
        "email_confirm": True,
        "user_metadata": {"full_name": full_name}
    })
