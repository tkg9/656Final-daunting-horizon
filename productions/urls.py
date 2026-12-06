from django.urls import path

from . import views

urlpatterns = [
    path("productions/<int:pk>/items/", views.item_list, name="item-list"),
    path("productions/<int:pk>/items/new/", views.item_edit, name="item-create"),
    path("productions/<int:pk>/items/<int:item_pk>/", views.item_edit, name="item-edit"),
    path("productions/<int:pk>/company/", views.company, name="company"),
    path("productions/<int:pk>/invite/", views.company_invite, name="company-invite"),
    path("productions/<int:pk>/company/<int:membership_pk>/role/", views.company_role, name="company-role"),
    path("productions/<int:pk>/company/<int:membership_pk>/remove/", views.company_remove, name="company-remove"),
    path("productions/<int:pk>/info/", views.production_info, name="production-info"),
    path("productions/<int:pk>/info/edit/", views.production_info_edit, name="production-info-edit"),
    path("productions/<int:pk>/info/poster/", views.production_poster_upload, name="production-poster-upload"),
    path("productions/<int:pk>/info/poster/remove/", views.production_poster_remove, name="production-poster-remove"),
    path("productions/<int:pk>/poster/", views.production_poster, name="production-poster"),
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
    path("productions/<int:pk>/breakdown/suggestions/<int:suggestion_pk>/remove/", views.breakdown_suggestion_remove, name="breakdown-suggestion-remove"),
    path("productions/<int:pk>/breakdown/suggestions/<int:suggestion_pk>/track/", views.breakdown_suggestion_track, name="breakdown-suggestion-track"),
]
