# Django SuperApp - GraphQL
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

### What you get

One `/graphql` endpoint for every app's `graphql/queries.py` and `graphql/mutations.py`, with GraphiQL in the browser.

![GraphiQL query](docs/screenshots/graphiql-query.png)
**GraphiQL**: open `/graphql` signed in to the admin and run queries against the merged schema.

![GraphiQL schema](docs/screenshots/graphiql-schema.png)
**Schema explorer**: the fields every app contributes, with their arguments and types.

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `graphql` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-graphql ./graphql;
cd ../../;
```
3. The created `graphql` app will search for `graphql` folder in each installed apps and it will expose them as GraphQL APIs.
  - for example, you can copy `./sample_graphql` folder in your app and then start by updating it based on your requirements
4. The documentation on how to configure the graphql app is available at https://strawberry.rocks/docs/django
5. No migrations: the app has no models (`superapp.yml`: `migrations: shipped`).

Requires Python 3.11+ and Django 5.2+ (strawberry-graphql 0.343, strawberry-graphql-django 0.99, graphql-core 3.3).

### Resolvers
Annotate `info` with its type and import the type at runtime: strawberry no longer recognises a bare `info`
parameter, and an `Info` imported only under `if TYPE_CHECKING:` can't be resolved when the schema is built.
```python
import strawberry


@strawberry.type
class Query:
    @strawberry.field
    def me(self, info: strawberry.Info) -> str:
        return info.context.request.user.get_username()
```

### Schema options
The schema serves snake_case field names. `GRAPHQL_SCHEMA_CONFIG` in the project's `superapp/settings.py` is a dict of
[`StrawberryConfig`](https://strawberry.rocks/docs/types/schema-configurations) options merged over that default:
```python
GRAPHQL_SCHEMA_CONFIG = {
    "auto_camel_case": True,  # clients send camelCase names (loginWithQrCode)
    "relay_use_legacy_global_id": True,  # clients declare relay ids as GlobalID instead of ID
}
```

### Extensions
`get_schema_extensions()` in `schema.py` lists the schema's extensions as classes or factories, so strawberry builds
them per request: the validation cache (Django cache, keyed by the document text), the parser cache, the query
optimizer, `@cached` results (`CacheExtension`), the `@cache_control` header (`CacheControlExtension`) and the SQL
printout (`SQLPrintingExtension`, with `DEBUG` on). An extension added there must be the class or a factory
(`lambda: MyExtension(arg=...)`), never an instance, since an instance would be shared by concurrent requests.

### GraphiQL without a CDN
Strawberry's GraphiQL page loads React, GraphiQL and the explorer plugin from `https://unpkg.com` and starts them
with an inline script. This app renders its own copy instead (`templates/graphql/graphiql.html`, which Strawberry's
Django view picks up): the same versions from the app's static files (`static/graphql/vendor/graphiql/`, listed in
`vendor.json` with their npm package, version, licence and SHA-256; `python3 vendor.py refresh` downloads them again,
`check` verifies them), and the start script as `static/graphql/graphiql.js`. GraphiQL needs no internet access, no
`'unsafe-eval'` and no exception in the project's Content Security Policy. When strawberry-graphql is upgraded, compare
its `strawberry/static/graphiql.html` with the template and update `vendor.json`'s versions to the ones it names.

### Request body size
`DATA_UPLOAD_MAX_MEMORY_SIZE` is raised to 10 MB. With admin_portal's request body limits (on by default), requests
without a session get 64 KB; this app adds `/graphql` to their `"api"` list with the 10 MB, so clients that send the
API key (no session) can send as much as signed-in people. A project's own `SUPERAPP_BODY_LIMITS` keeps its keys.

### Authentication
`GraphQlTokenAuthMiddleware` answers unauthenticated requests to `/graphql` with 401. A request is authenticated by the
Django session or by an `Authorization` header that ends with the `GRAPHQL_API_KEY` environment variable (it then runs
as the first superuser).

Every root query and mutation requires authentication unless it is marked with `@public` next to its resolver, in the
app's `graphql/queries.py` or `graphql/mutations.py` (a login mutation, for example):
```python
import strawberry

from superapp.apps.graphql.public import public


@strawberry.type
class Mutation:
    @public
    @strawberry.mutation
    def login(self, info: strawberry.Info, input: LoginInput) -> LoginResponse:
        ...

    # Fields built with resolver= are wrapped instead:
    login_with_qr_code: LoginResponse = public(strawberry.mutation(resolver=login_with_qr_code))
```
- Put `@public` above `@strawberry.field` / `@strawberry.mutation` (strawberry_django fields work too); in the wrong
  order it raises `TypeError` at import.
- The middleware reads the marks from the schema once, on the first unauthenticated request. Field names follow the
  schema (snake_case or camelCase), and a public query doesn't make a mutation of the same name public.
- A request passes only when every root field of every operation in its document is public. Operation names and
  aliases don't count, and fragments, `__typename` or introspection at the root need authentication.
- Only GET and JSON POST requests are checked; batches and multipart uploads always need authentication.
- `@public` on a field of a nested type has no effect (it logs a warning): only root fields can be public.
- Without any `@public` field nothing changes: every unauthenticated request gets 401.
