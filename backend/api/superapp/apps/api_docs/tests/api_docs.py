"""An app's own API documents, found by the tests (test_documents.HookTests) like any installed app's api_docs.py."""


def openapi_from_hook():
    return {"openapi": "3.1.0", "info": {"title": "From an app", "version": "1"}, "paths": {}}


def api_docs_documents():
    return [{"slug": "from-app", "title": "From an app", "callable": openapi_from_hook}]
