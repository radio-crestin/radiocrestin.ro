from django.http import HttpResponseRedirect
from strawberry.django.views import GraphQLView


class SuperAppGraphQLView(GraphQLView):
    """
    Strawberry's GraphQLView, plus GraphiQL for browser links that carry a query.

    Strawberry runs every GET request that has a `query` parameter and answers JSON, whoever asks; it renders the IDE
    only for GET requests without one, and its GraphiQL page reads a shared query from the `q` parameter. So a signed-in
    browser opening /graphql?query=… (Accept: text/html) is redirected to /graphql?q=…, where GraphiQL opens with the
    query (and `variables`) filled in. API clients (Accept: application/json, */* or none) still get the JSON result,
    and graphql_ide=None still turns the IDE off.
    """

    def dispatch(self, request, *args, **kwargs):
        if self.wants_graphql_ide_for_query(request):
            params = request.GET.copy()
            params["q"] = params.pop("query")[-1]
            return HttpResponseRedirect(f"{request.path}?{params.urlencode()}")
        return super().dispatch(request, *args, **kwargs)

    def wants_graphql_ide_for_query(self, request):
        """
        A browser navigating to a GET query link: text/html named explicitly (fetch() and curl send */*). Anonymous
        visitors keep the JSON result of a public query, because GraphiQL itself needs a signed-in session
        (GraphQlTokenAuthMiddleware answers 401 to /graphql without a public query).
        """
        user = getattr(request, "user", None)
        return (
            request.method == "GET"
            and bool(self.graphql_ide)
            and "query" in request.GET
            and "text/html" in request.headers.get("Accept", "")
            and user is not None
            and user.is_authenticated
        )
