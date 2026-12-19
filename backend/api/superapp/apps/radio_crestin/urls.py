from django.urls import path, include
from . import views
from .views import (
    PodHealthReportView, SessionRecordingView, DeviceRegistrationView, StationPlaylistUpdateView,
    AnnouncementListView, AnnouncementDetailView, AnnouncementEventsView,
    FormPageView, FormResultsView, FormSubmitView, ContactMessageView, BackgroundImageListView,
    BackgroundVideoListView,
    DailyVerseView, SongLyricsView, LyricsReportView, PodAudioSignatureView,
    LyricsWorkerClaimView, LyricsWorkerFileView, LyricsWorkerRecordedView, LyricsWorkerResultView,
    LyricsWorkerUploadView,
    AgreementView, AgreementArtworkView,
    StoryListView, StoryDetailView, StoryLikedView, StoryEventsView, StoryCommentsView, StoryCommentDetailView,
)
from .views.review_email_stop import ReviewEmailStopView

# App-specific URL patterns
app_name = 'radio_crestin'

urlpatterns = [
    # Fast autocomplete API endpoints
    path('api/autocomplete/', views.api_autocomplete, name='api_autocomplete'),
]


def extend_superapp_urlpatterns(main_urlpatterns):
    """Extend main SuperApp URL patterns with radio_crestin app URLs."""
    from .views import api_landing_view, api_schema_view, api_docs_view

    main_urlpatterns.extend([
        path('radio-crestin/', include('superapp.apps.radio_crestin.urls')),
        path('api/', api_landing_view, name='api_landing'),
        path('api/v1/schema/', api_schema_view, name='api_schema'),
        path('api/v1/docs/', api_docs_view, name='api_docs'),
        # Pod health reporting API (for streaming pods)
        path('api/v1/pod-health/', PodHealthReportView.as_view(), name='api_v1_pod_health'),
        # Streaming pods: audio fingerprints of what they publish, to time lyrics (services/audio_sync.py)
        path('api/v1/pod-audio-signature/', PodAudioSignatureView.as_view(), name='api_v1_pod_audio_signature'),
        # The lyrics worker (backend/lyrics_worker/)
        path('api/v1/lyrics-worker/claim/', LyricsWorkerClaimView.as_view(), name='api_v1_lyrics_worker_claim'),
        path('api/v1/lyrics-worker/songs/<int:song_id>/upload/', LyricsWorkerUploadView.as_view(),
             name='api_v1_lyrics_worker_upload'),
        path('api/v1/lyrics-worker/songs/<int:song_id>/recorded/', LyricsWorkerRecordedView.as_view(),
             name='api_v1_lyrics_worker_recorded'),
        path('api/v1/lyrics-worker/songs/<int:song_id>/result/', LyricsWorkerResultView.as_view(),
             name='api_v1_lyrics_worker_result'),
        path('api/v1/lyrics-worker/files/<str:token>/', LyricsWorkerFileView.as_view(),
             name='api_v1_lyrics_worker_file'),
        # Per-device session replay (screen recording) decision for the app
        path('api/v1/session-recording/<str:device_id>/', SessionRecordingView.as_view(), name='api_v1_session_recording'),
        # Device/client registration upsert (called by the app on every launch)
        path('api/v1/devices/register/', DeviceRegistrationView.as_view(), name='api_v1_device_register'),
        # External playlist update (per-station X-Api-Key, full replace)
        path('api/v1/station-playlist/update', StationPlaylistUpdateView.as_view(), name='api_v1_station_playlist_update'),
        # Announcements card (website + apps): list targeted per device, one by slug, client events
        path('api/v1/announcements/', AnnouncementListView.as_view(), name='api_v1_announcements'),
        path('api/v1/announcements/events/', AnnouncementEventsView.as_view(), name='api_v1_announcement_events'),
        path('api/v1/announcements/<slug:slug>/', AnnouncementDetailView.as_view(), name='api_v1_announcement_detail'),
        # Stories (backend/docs/stories-api.md): the list, a device's likes, the events, one story and its comments
        path('api/v1/stories/', StoryListView.as_view(), name='api_v1_stories'),
        path('api/v1/stories/liked/', StoryLikedView.as_view(), name='api_v1_stories_liked'),
        path('api/v1/stories/events/', StoryEventsView.as_view(), name='api_v1_story_events'),
        path('api/v1/stories/<slug:slug>/', StoryDetailView.as_view(), name='api_v1_story_detail'),
        path('api/v1/stories/<slug:slug>/comments/', StoryCommentsView.as_view(), name='api_v1_story_comments'),
        path('api/v1/stories/<slug:slug>/comments/<int:comment_id>/', StoryCommentDetailView.as_view(),
             name='api_v1_story_comment'),
        # Forms opened from announcements (under /api/: the public ingress routes only /api, /graphql, /health)
        path('api/v1/forms/<slug:slug>/page/', FormPageView.as_view(), name='api_v1_form_page'),
        path('api/v1/forms/<slug:slug>/submit/', FormSubmitView.as_view(), name='api_v1_form_submit'),
        path('api/v1/forms/<slug:slug>/results/', FormResultsView.as_view(), name='api_v1_form_results'),
        # The TV apps' background pictures (player and screensaver), cached for a day
        path('api/v1/background-images/', BackgroundImageListView.as_view(), name='api_v1_background_images'),
        # The TV apps' looping background videos (the fireplace) and their sounds, cached for an hour
        path('api/v1/background-videos/', BackgroundVideoListView.as_view(), name='api_v1_background_videos'),
        # The TV apps' verse of the day, cached until midnight in Romania
        path('api/v1/daily-verse/', DailyVerseView.as_view(), name='api_v1_daily_verse'),
        # A song's lyrics, plain and timed line by line, for the apps' lyrics screen
        path('api/v1/songs/<int:song_id>/lyrics/', SongLyricsView.as_view(), name='api_v1_song_lyrics'),
        # A listener's report that a song's lyrics are wrong, from the apps
        path('api/v1/songs/<int:song_id>/lyrics/report/', LyricsReportView.as_view(),
             name='api_v1_song_lyrics_report'),
        # Contact forms on the website: general message, new station, announcement request
        path('api/v1/contact/', ContactMessageView.as_view(), name='api_v1_contact'),
        # An agreement's page on the website (/actualizare-radio/…, /actualizare-producator/…): read and answer
        path('api/v1/agreements/<str:code>/', AgreementView.as_view(), name='api_v1_agreement'),
        path('api/v1/agreements/<str:code>/artwork/', AgreementArtworkView.as_view(),
             name='api_v1_agreement_artwork'),
        # The reply email's "not me / stop" link: takes the reviewer's address off the review
        path('api/v1/reviews/email/<str:token>/', ReviewEmailStopView.as_view(), name='api_v1_review_email_stop'),
    ])


def extend_superapp_admin_urlpatterns(main_admin_urlpatterns):
    """Admin pages. While DEBUG is on, a page to try the partner widgets by hand (views/partner_widgets_demo.py)."""
    from django.conf import settings

    if settings.DEBUG:
        from superapp.apps.admin_portal.ui.views import ui_page
        from .views.partner_widgets_demo import PartnerWidgetsDemoPage

        main_admin_urlpatterns += [ui_page(PartnerWidgetsDemoPage, 'dev/partner-widgets/', 'dev_partner_widgets')]
