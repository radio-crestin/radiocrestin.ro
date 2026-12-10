"""Limits shared by the GraphQL view and the app's settings (which must not import the schema)."""

# Largest GraphQL request body. Django accepts 10 MB (DATA_UPLOAD_MAX_MEMORY_SIZE); a query is far smaller.
MAX_BODY_BYTES = 1024 * 1024
