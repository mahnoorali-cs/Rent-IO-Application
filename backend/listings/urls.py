from django.urls import path

from . import views

urlpatterns = [
    # locations and types
    path("locations/search/", views.LocationSearchView.as_view(), name="location-search"),
    path("cities/", views.CityListView.as_view(), name="city-list"),
    path("cities/<int:pk>/areas/", views.CityAreaListView.as_view(), name="city-areas"),
    path("areas/<int:pk>/societies/", views.AreaSocietyListView.as_view(), name="area-societies"),
    path("property-types/", views.PropertyTypeListView.as_view(), name="property-types"),
    # browsing
    path("properties/", views.PropertyListView.as_view(), name="property-list"),
    path("properties/count/", views.PropertyCountView.as_view(), name="property-count"),
    path("properties/suggested/", views.SuggestedListView.as_view(), name="property-suggested"),
    path("properties/<uuid:public_id>/", views.PropertyDetailView.as_view(), name="property-detail"),
    path("properties/<uuid:public_id>/reveal-phone/", views.RevealPhoneView.as_view(), name="property-reveal-phone"),
    # favourites
    path("me/favourites/", views.FavouriteListView.as_view(), name="favourite-list"),
    path("me/favourites/<uuid:public_id>/", views.FavouriteView.as_view(), name="favourite"),
    # my properties
    path("me/properties/", views.MyPropertyListCreateView.as_view(), name="my-property-list"),
    path("me/properties/<uuid:public_id>/", views.MyPropertyDetailView.as_view(), name="my-property-detail"),
    path("me/properties/<uuid:public_id>/availability/", views.MyPropertyAvailabilityView.as_view(),
         name="my-property-availability"),
    path("me/properties/<uuid:public_id>/media/", views.MyPropertyMediaView.as_view(), name="my-property-media"),
    path("me/properties/<uuid:public_id>/media/<int:media_id>/", views.MyPropertyMediaDetailView.as_view(),
         name="my-property-media-detail"),
    # reports
    path("reports/", views.ReportCreateView.as_view(), name="report-create"),
]
