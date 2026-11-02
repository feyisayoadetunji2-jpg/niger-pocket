from django.urls import path
from api import views
urlpatterns=[
 path("api/health/",views.health),
 path("api/me/",views.me),
 path("api/transactions/",views.transactions),
 path("api/budgets/",views.budgets),
 path("api/savings-goals/",views.savings_goals),
 path("api/email/test/",views.test_email),
 path("api/files/presign/",views.presign_upload),
]
