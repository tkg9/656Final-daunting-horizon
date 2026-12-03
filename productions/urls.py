from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/invite/", views.company_invite, name="company-invite"),
    path("productions/<int:pk>/cues/", views.cue_sheet, name="cue-sheet"),
    path("productions/<int:pk>/cues/new/", views.cue_edit, name="cue-create"),
    path("productions/<int:pk>/cues/<int:cue_pk>/", views.cue_edit, name="cue-edit"),
    path("productions/<int:pk>/rehearsals/", views.rehearsal_list, name="rehearsal-list"),
    path("productions/<int:pk>/rehearsals/<int:rehearsal_pk>/attendance/", views.rehearsal_attendance, name="rehearsal-attendance"),
    path("productions/<int:pk>/program-entry/bio/", views.program_entry_bio, name="program-entry-bio"),
    path("productions/<int:pk>/program-entry/photo/", views.program_entry_photo_upload, name="program-entry-photo-upload"),
    path("productions/<int:pk>/program-entry/<int:membership_pk>/photo/", views.program_entry_photo, name="program-entry-photo"),
    path("productions/", views.production_list, name="production-list"),
    path("productions/new/", views.production_create, name="production-create"),
    path("productions/<int:pk>/", views.production_detail, name="production-detail"),
    path("productions/<int:pk>/script/", views.script_upload, name="script-upload"),
    path("productions/<int:pk>/breakdown/", views.breakdown, name="breakdown"),
]
