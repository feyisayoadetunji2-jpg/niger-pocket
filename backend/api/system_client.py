"""
Admin / System Supabase Client Module.
Strictly confined for system-level operations only:
1. System provider caching (news, rates)
2. Background outbox email worker
3. Admin role resolution
4. User deletion purge
User-facing views MUST NEVER import this module.
"""
import os
from supabase import create_client, ClientOptions

def get_system_admin_client():
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("System admin client unavailable: SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY missing.")
    opts = ClientOptions(postgrest_client_retry=False, postgrest_client_timeout=5.0)
    return create_client(url, key, options=opts)
