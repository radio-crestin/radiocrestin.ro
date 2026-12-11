"""Helpers the component uses in several places, none of them an app feature of its own:

    offline_assets.py   every page loads its files from the project's own static files (checks/offline_assets.py)
    post_actions.py     admin actions that change something run only on POST (@shows_own_page for those that don't)
    vendor.py           the third-party browser files in vendor.json: `python3 utils/vendor.py check|refresh`
"""
