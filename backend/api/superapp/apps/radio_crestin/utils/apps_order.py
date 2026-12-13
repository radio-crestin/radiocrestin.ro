"""The `order` column the apps sort by (streams, playlist items, a group's stations; graphql/queries.py), deprecated
in favour of the order people edit (`station_stream_order`, `playlist_item_order`, `station_to_station_group_order`):
it holds that order rounded, saved with it even when a save names only the edited field (the admin's ordered list's
"Save order", `save(update_fields=[...])`), so the apps follow every reorder."""


def keep_apps_order(row, source: str, save_kwargs: dict) -> None:
    value = getattr(row, source)
    row.order = round(value) if value is not None else 0
    fields = save_kwargs.get('update_fields')
    if fields is not None and source in fields and 'order' not in fields:
        save_kwargs['update_fields'] = [*fields, 'order']
