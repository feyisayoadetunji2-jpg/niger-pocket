import os,uuid
from datetime import date
from django.http import JsonResponse
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from .services import db_client,verify_token,brevo_send,r2

def health(request): return JsonResponse({"status":"ok","app":"NaijaPocket API"})

def user_for(request):
 h=request.headers.get("Authorization","")
 if not h.startswith("Bearer "): raise AuthenticationFailed("Supabase Bearer token required")
 try: return verify_token(h.split(" ",1)[1])
 except Exception as exc: raise AuthenticationFailed("Invalid or expired session") from exc

@api_view(["GET"])
def me(request):
 u=user_for(request)
 return Response({"id":u.id,"email":u.email,"full_name":(u.user_metadata or {}).get("full_name","")})

@api_view(["GET","POST"])
def transactions(request):
 u=user_for(request); db=db_client()
 if request.method=="GET":
  return Response(db.table("transactions").select("*").eq("user_id",u.id).order("transaction_date",desc=True).execute().data)
 d=request.data
 try: amount=float(d.get("amount",0))
 except: amount=0
 if d.get("kind") not in ["income","expense"] or amount<=0 or not d.get("category"):
  return Response({"error":"Provide kind, positive amount and category."},status=400)
 row={"user_id":u.id,"kind":d["kind"],"amount":amount,"category":str(d["category"])[:80],
      "description":str(d.get("description",""))[:240],"transaction_date":d.get("transaction_date") or date.today().isoformat()}
 result=db.table("transactions").insert(row).execute()
 return Response(result.data[0],status=201)

@api_view(["GET","POST"])
def budgets(request):
 u=user_for(request); db=db_client()
 if request.method=="GET":
  return Response(db.table("budgets").select("*").eq("user_id",u.id).order("month",desc=True).execute().data)
 d=request.data
 try: amount=float(d.get("amount",0))
 except: amount=0
 if amount<=0 or not d.get("category"): return Response({"error":"Category and positive amount required."},status=400)
 row={"user_id":u.id,"category":str(d["category"])[:80],"amount":amount,"month":d.get("month") or date.today().replace(day=1).isoformat()}
 result=db.table("budgets").upsert(row,on_conflict="user_id,category,month").execute()
 return Response(result.data[0] if result.data else {},status=201)

@api_view(["GET","POST"])
def savings_goals(request):
 u=user_for(request); db=db_client()
 if request.method=="GET":
  return Response(db.table("savings_goals").select("*").eq("user_id",u.id).execute().data)
 d=request.data
 try: target=float(d.get("target_amount",0)); current=float(d.get("current_amount",0))
 except: target,current=0,0
 if not d.get("name") or target<=0 or current<0: return Response({"error":"Goal name and valid amounts required."},status=400)
 row={"user_id":u.id,"name":str(d["name"])[:100],"target_amount":target,"current_amount":current,"target_date":d.get("target_date") or None}
 result=db.table("savings_goals").insert(row).execute()
 return Response(result.data[0],status=201)

@api_view(["POST"])
def test_email(request):
 u=user_for(request)
 try:
  result=brevo_send(u.email,"Welcome to NaijaPocket","<h2>Welcome to NaijaPocket</h2><p>Your Money. Your Control. Your Future.</p>")
  return Response({"message":"Email sent","result":result})
 except Exception as exc: return Response({"error":str(exc)},status=503)

@api_view(["POST"])
def presign_upload(request):
 u=user_for(request)
 filename=os.path.basename(str(request.data.get("filename","upload.bin")))[:100]
 content_type=str(request.data.get("content_type","application/octet-stream"))
 if content_type not in ["image/jpeg","image/png","application/pdf"]:
  return Response({"error":"Only JPG, PNG and PDF files are allowed."},status=400)
 key=f"users/{u.id}/{uuid.uuid4().hex}-{filename}"
 try:
  url=r2().generate_presigned_url("put_object",Params={"Bucket":os.environ["R2_BUCKET_NAME"],"Key":key,"ContentType":content_type},ExpiresIn=300)
  return Response({"upload_url":url,"object_key":key,"expires_in":300})
 except Exception as exc: return Response({"error":str(exc)},status=503)
