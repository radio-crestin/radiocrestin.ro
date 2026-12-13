"""The project's URLs plus a throwaway admin site of shelves and their ordered books (test_related_lists)."""

from django.urls import path
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from .related_list_models import Book, BookAdmin, Shelf, ShelfAdmin, ShelfBook, ShelfBookAdmin

site = UnfoldAdminSite(name="related_lists_test")
site.register(Shelf, ShelfAdmin)
site.register(ShelfBook, ShelfBookAdmin)
site.register(Book, BookAdmin)

urlpatterns = [path("related-lists-test/", site.urls), *project_urlpatterns]
