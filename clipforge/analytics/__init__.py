"""Multi-platform analytics collection, aggregation, and local API server for ClipForge."""

from clipforge.analytics.aggregator import (
    collect_analytics_snapshot,
    generate_demo_analytics_snapshot,
)
from clipforge.analytics.custom_api import fetch_custom_platform_analytics, resolve_dot_path
from clipforge.analytics.facebook import fetch_facebook_analytics
from clipforge.analytics.instagram import fetch_instagram_analytics
from clipforge.analytics.models import (
    AnalyticsDateRange,
    ConnectedSourceStatus,
)
from clipforge.analytics.server import serve_analytics_api
from clipforge.analytics.youtube import fetch_youtube_analytics

__all__ = [
    "AnalyticsDateRange",
    "ConnectedSourceStatus",
    "collect_analytics_snapshot",
    "fetch_custom_platform_analytics",
    "fetch_facebook_analytics",
    "fetch_instagram_analytics",
    "fetch_youtube_analytics",
    "generate_demo_analytics_snapshot",
    "resolve_dot_path",
    "serve_analytics_api",
]
