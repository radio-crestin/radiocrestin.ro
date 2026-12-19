"""
Root queries and mutations that can be called without authentication.

Every root field requires authentication unless it is marked with ``@public`` next to its resolver::

    from superapp.apps.graphql.public import public

    @strawberry.type
    class Mutation:
        @public
        @strawberry.mutation
        def login(self, info: Info, input: LoginInput) -> LoginResponse: ...

GraphQlTokenAuthMiddleware reads the marks from the schema the graphql app builds (see get_public_root_fields).
"""

import logging
from types import MappingProxyType

from graphql import GraphQLObjectType, GraphQLSchema, OperationType
from strawberry.types.field import StrawberryField

logger = logging.getLogger(__name__)

PUBLIC_FIELD_KEY = "superapp_graphql_public"

# Strawberry stores the StrawberryField behind each graphql-core field under this extension key.
STRAWBERRY_DEFINITION_KEY = "strawberry-definition"


def public(field):
    """
    Marks a root query or mutation field as callable without authentication.

    Put it above ``@strawberry.field`` / ``@strawberry.mutation`` (or wrap a field built with ``resolver=``):
    ``login = public(strawberry.mutation(resolver=login))``. Anything that isn't a strawberry field raises TypeError,
    so a decorator in the wrong order fails at import instead of silently leaving the field protected.
    """
    if not isinstance(field, StrawberryField):
        raise TypeError(
            f"@public expects a strawberry field, got {field!r}. "
            "Put @public above @strawberry.field / @strawberry.mutation."
        )
    field.metadata = MappingProxyType({**(field.metadata or {}), PUBLIC_FIELD_KEY: True})
    return field


def is_public_field(field) -> bool:
    """True for a StrawberryField marked with @public."""
    return isinstance(field, StrawberryField) and bool((field.metadata or {}).get(PUBLIC_FIELD_KEY))


def get_public_root_fields(schema) -> dict[OperationType, frozenset[str]]:
    """
    The names of the @public root fields per operation type, as the schema serves them (snake_case or camelCase,
    renamed fields included). Takes a strawberry Schema or a graphql-core GraphQLSchema. Operation types without
    public fields are left out, so an empty dict means nothing is public.
    """
    graphql_schema: GraphQLSchema = getattr(schema, "_schema", schema)
    root_types = {
        OperationType.QUERY: graphql_schema.query_type,
        OperationType.MUTATION: graphql_schema.mutation_type,
        OperationType.SUBSCRIPTION: graphql_schema.subscription_type,
    }
    public_fields = {}
    for operation_type, root_type in root_types.items():
        if root_type is None:
            continue
        names = frozenset(
            name
            for name, field in root_type.fields.items()
            if is_public_field(field.extensions.get(STRAWBERRY_DEFINITION_KEY))
        )
        if names:
            public_fields[operation_type] = names

    _warn_about_nested_public_fields(graphql_schema, {root for root in root_types.values() if root is not None})
    return public_fields


def _warn_about_nested_public_fields(graphql_schema: GraphQLSchema, root_types: set) -> None:
    # A nested field is only reachable through a root field, so marking it public has no effect.
    for graphql_type in graphql_schema.type_map.values():
        if not isinstance(graphql_type, GraphQLObjectType) or graphql_type in root_types:
            continue
        if graphql_type.name.startswith("__"):
            continue
        for name, field in graphql_type.fields.items():
            if is_public_field(field.extensions.get(STRAWBERRY_DEFINITION_KEY)):
                logger.warning(
                    "@public on %s.%s has no effect: only root query and mutation fields can be public.",
                    graphql_type.name,
                    name,
                )
