"""Paging for the tables (Users, Sessions): one page of a queryset, which the
database cuts with LIMIT and OFFSET, and what the page links need."""

from django.core.paginator import Paginator

# How many rows a table page shows.
PAGE_SIZE = 25


def paginate(request, rows, per_page=PAGE_SIZE):
    """The page of `rows` (an ordered queryset) that ?page= asks for; a bad or
    out of range number gives the first or the last page. Returns (page,
    querystring): the Django Page, and the rest of the request's query
    (search and filters) to put in front of page= in the links."""
    page = Paginator(rows, per_page).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return page, params.urlencode()
