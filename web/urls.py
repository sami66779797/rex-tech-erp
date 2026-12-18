from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("chart/", views.accounts, name="accounts"),
    path("chart/new/", views.account_form, name="account_new"),
    path("chart/<str:code>/edit/", views.account_form, name="account_edit"),
    path("chart/<str:code>/", views.statement, name="statement"),
    path("documents/", views.documents, name="documents"),
    path("documents/new/<str:type>/", views.doc_edit, name="doc_new"),
    path("documents/<int:pk>/", views.doc_edit, name="doc_edit"),
    path("documents/<int:pk>/unpost/", views.doc_unpost, name="doc_unpost"),
    path("documents/<int:pk>/delete/", views.doc_delete, name="doc_delete"),
    path("documents/<int:pk>/print/", views.doc_print, name="doc_print"),
    path("documents/preview/", views.doc_preview, name="doc_preview"),
    path("stock/", views.stock, name="stock"),
    path("stock/import/", views.import_items, name="import_items"),
    path("stock/import/template.xlsx", views.import_template, name="import_template"),
    path("reports/trial-balance/", views.trial_balance, name="tb"),
    path("reports/profit/", views.profit, name="profit"),
    path("reports/open-invoices/", views.open_invoices, name="dues"),
    path("reports/journal/", views.journal, name="journal"),
]
