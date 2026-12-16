from rest_framework.pagination import CursorPagination, PageNumberPagination


class DefaultCursorPagination(CursorPagination):
    """20 per page, newest first. Cursor paging never skips or repeats rows when new ones arrive.

    A view can change the order with `ordering = "-approved_at"` (it must be a unique-enough field).
    """

    page_size = 20
    max_page_size = 50
    page_size_query_param = "page_size"
    # id breaks ties: Windows clocks can give two rows the same created_at.
    ordering = ("-created_at", "-id")


class PagePagination(PageNumberPagination):
    """Numbered pages with a total count. Used for search-style lists (Home feed, filters, sort),
    where the order can be any field, which cursor paging cannot handle well."""

    page_size = 20
    max_page_size = 50
    page_size_query_param = "page_size"
