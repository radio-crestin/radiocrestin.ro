# Building pages in the dashboard theme

The working rules for anyone, person or agent, who writes a page, component or text for a project on the dashboard
theme (`SUPERAPP_THEME = "dashboard"`, the default). Open it before you build a screen; the values and the reasons behind
each rule are in [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).

## Before you write anything

1. Pick the page template: **Overview**, **List**, **Detail**, **Settings** or **Form** (DESIGN_SYSTEM.md §8). A
   model admin already gets List, Detail and adding and editing in a drawer from `SuperAppModelAdmin`; configure it
   rather than writing templates (`list_display`, `ui_views`, `ui_summary`, `ui_card_templates`, ... in
   `ui/admin.py`; `ui_add_container`, `ui_edit_in_page`, `ui_archive_field`, ... in `ui/containers.py`).
2. Find the components in the gallery (`/<admin>/ui/gallery/`): `themes/base/templates/ui/components/` (names:
   DESIGN_SYSTEM.md §9), the form inputs and charts in `components/` (one row each with an example:
   `components/README.md`; DESIGN_SYSTEM.md §11, §12). Use them; don't restyle them per page.
3. Decide the one primary action of the page. Everything else is secondary, a link or in a "…" menu.

## Look

- Only tokens: `bg-bg`, `bg-bg-sub`, `bg-offset`, `text-text`, `text-text-2`, `text-text-3`, `border-border`,
  `border-border-strong`, `text-primary-text`, `bg-primary`, `shadow-ring`, `shadow-pop`, `rounded-control`,
  `rounded-card`, the feedback pairs (`bg-ok-bg text-ok-fg`, ...). Never a hex value, never Tailwind's palette
  (`gray-500`, `indigo-600`) in a template.
- Tailwind classes or the theme's `el-*` classes only; no `style=""`, no per-page CSS file. A new reusable look is a
  component (a template + its CSS in `themes/base/css/components/` + an entry in the gallery).
- Icons: `{% icon "name" size=16 %}` with a name from `ui/icons.py` (Lucide's drawings), never a pasted SVG or
  another set, and no `stroke=` (the weight follows the size). A missing one is added there from Lucide
  (DESIGN_SYSTEM.md §4).
- Type: one 28/36 bold title per page; 16/24 bold for module titles; 14/20 for everything else; 12/16 captions.
  Sentence case everywhere, no uppercase labels.
- Colour means something: accent = the primary action, links, selection; green/red/amber/blue = status. Status
  always as a badge with words, never colour alone.
- Group cards of an overview in an offset frame (`bg-offset rounded-card p-2 gap-2`) of white cards (`p-4`).
- Numbers: `tabular-nums`, currency with its code where currencies mix, right-aligned in tables.

## Behaviour

- Every list row opens its record (a real link in the first cell); every row has a "…" menu.
- A list's saved views are tabs (no counts; count cards only for a review queue), its filters live behind one
  "Filter" button and show as pills above the table, all of it in the URL as plain Django lookups; "+ Save as" and
  "Clear filters" appear only while something differs. Filters that hide everything say "No results" with "Clear
  all"; they never offer "Add …".
- Create and edit open in a container over the page (DESIGN_SYSTEM.md §8 Form): the whole form in the right drawer
  (`<a href="<change url>?_edit=1" data-ui-drawer>`), one section in a dialog (`?_fieldset=<slug of its title>`
  with `data-ui-dialog`), confirmations in a small dialog (`data-ui-size="sm"`) naming the thing. A view of your own
  answers the `X-UI-Container` request with `ui/containers/frame.html` and its form post with `saved()`,
  `created(obj)`, `go(url)` or the form again (422) (`ui/containers.py`); give frame.html `media=` (the form's
  `widget_media`). A widget's own script sets up what is inside `event.target` on Django's `formset:added`, so it
  works in a container and in an added inline row. Never a second layer but a dialog over a drawer; record pages
  never edit in place.
- After adding, the new record's page opens. A change saved on a record's page shows on the page itself (it
  re-renders: a new badge, a timeline entry), no toast; a result the person can't see where they are (a refund
  from a list row, an export) is a toast ("Payment refunded"); lasting conditions are banners; field errors sit
  under the field.
- Settings save per section (Cancel + Save, disabled until that section changes) or at once (tiles, boxes); a form
  whose changes leaving would lose gets the leave guard: `data-dirty-guard x-data="elDirtyForm"` and
  `{% include "ui/components/leave_guard.html" %}` (DESIGN_SYSTEM.md §9 "Dirty form", §15).
- A record that is a document with an output (an invoice, a quote) is created and edited on the editor, not a
  drawer: `ui_editor = "document"`, the key field first (`ui_editor_key_field`), `ui_editor_autosave` for drafts,
  a preview template per output (`get_preview_tabs`), the review's options (`get_review_options`; sending is a
  choice, never the default) and `review_document` (ui/editor.py).
- A status change with consequences (mark paid, void) is a wizard in the drawer, not a confirm: `ui_wizards` and a
  `Wizard` whose steps are Django forms and whose `done` calls the service; offer it from `get_object_actions` with
  `wizard_action(...)`, chosen by the record's status (ui/wizard.py).
- A document made from another (a credit note from an invoice) is a derived-document page (DESIGN_SYSTEM.md §8):
  the source summarised on top, required reason, the items with live totals, errors under the fields and in the
  footer, then back to the source.
- To tell people about something that happened away from their screen (a failed payout, an export that is ready),
  use `notify()` (`from superapp.apps.admin_portal.notifications import notify`): it reaches their bell and its
  panel, respecting what they turned off. Never write `Notification` rows yourself (notifications/).
- Loading: the page's skeleton (same shape as the result) immediately; spinners only inside a section, after 200 ms.
  Slow parts load as fragments with their own skeleton (`hx-get` + `hx-trigger="load"` or `revealed`).
- Keyboard: `/` or `⌘K` search, `N` the page's create action (give its button `data-hotkey="n"`), `[` collapses the
  sidebar, `g` + a key a sidebar page, `c` + a key a Create menu entry, `?` the shortcuts drawer (with the person's
  on/off switch), Esc closes the top layer. Don't bind single keys of your own; a sidebar item may name its `g` key
  (`"shortcut": "p"`).
- A model people create often says what it makes in the Create menu: `ui_create_description = _("…")` on its admin.
- Page header: `ui/components/page_header.html` with crumbs of the page's ancestors only (never the page itself);
  `divider=True` where a line belongs under it. A setup to finish: `setup_guide` in the context (§9 "Setup guide").
- A link to a page that loads into the content (boosted) may say what it opens: `data-skeleton="table|detail|overview"`.

## Overview pages (dashboards)

- An overview's numbers are widgets: `register_widget(slug, title, compute=..., span=2|3|4|6, rows=1|2|3,
  kind="metric"|"chart"|"list", permission=..., group=..., default=True)` in `AppConfig.ready()`, on a
  `DashboardPage` (ui/dashboard/).
  Don't draw KPI cards by hand: the widget gets its fragment, cache, ETag, skeleton, "No data" state,
  the toolbar's date range and a place in each person's arrangement for free.
- `compute` does one aggregate query (no query per row) and returns plain data; give the widget `version` (a callable
  that changes with the data) so a save shows at once, and a `permission` so nobody computes what they can't see.
- One widget, one question ("Gross volume", "Top customers"); titles are nouns, the foot's link "View more" (a list
  returning `Rows` says "5 of 10 results" itself). A metric card's line chart takes `y_axis="ends"`.

## Lists and records (a model admin)

Configure, don't template (`ui/admin.py` has the full list in each mixin's docstring; the built parts are in
DESIGN_SYSTEM.md §8 Detail and §10 "Built as"):

- Table: `list_display` (the first column is the key and the row's link; a `@display(label=...)` column is the
  status badge, or name it with `ui_status_column`), `list_select_related` (without it every foreign key shown is
  joined), `ui_row_menu` (the "…" menu, on), `actions_row` (its entries), `ui_per_page_choices` (20 / 50 / 100).
- Above it: `ui_views` (tabs of plain lookups: `[(_("Succeeded"), {"status__exact": "succeeded"})]`; a third item
  `{"more": True}` keeps one under "⋯"), `ui_quick_filters` (tabs of a condition in Python), `ui_view_counts`
  (count cards instead; `ui_count_cache` seconds when counting is slow), `list_filter` (bare field names get the
  theme's filters; `ui_filters = False` keeps Django's), `search_fields` (the placeholder and "No results" name
  them, or `get_ui_search_placeholder`), `get_ui_callout` (a notice; `dismiss` lets people hide it), `ui_section`
  (lists shown as one section with tabs under its title, as Stripe's Transactions: `(_("Transactions"),
  ("shop.payment", "shop.payout"))` on each member's admin; point the sidebar at the first and give it an `active`
  callable so it stays current on all of them).
- Export: `resource_classes` and `ui_export_date_field` (the field its date range applies to; default the first date
  field in `list_filter`, else `date_hierarchy`; `""` for none).
- Empty: `ui_empty_text` (the line under "No orders yet."); a filtered-empty list says so by itself.
- Documents: `ui_editor*`, `ui_review_form`, `ui_duplicate` (ui/editor.py); status changes:
  `ui_wizards` (ui/wizard.py).
- Record page (read-only; ui/record.py): fieldsets (one module each with a pencil: its dialog; class
  `ui-aside` puts one in the rail), inlines and `ui_related` (tables of five rows, "N results", "+"; an entry with
  `"order_field"` is an ordered list to drag into order, `"remove": True` adds boxes and "Remove": ui/related_lists.py),
  `get_object_actions` (state-dependent `ObjectAction`s: never a button that can't apply; a disabled one says why),
  `get_ui_detail_facts` / `get_ui_key_facts` (the line and strip under the title), `get_ui_details` (the rail's
  Details; `edit=self.ui_field_edit_url(...)` for a one-field dialog), `get_ui_detail_sections`, `get_ui_insights`,
  `get_ui_timeline`, `ui_notes`, `ui_metadata_field`, `ui_activity_aside` (False: the activity at the end of the
  main column instead of on the right) / `ui_activity_first` / `ui_activity_title`, `ui_events`, `ui_edit_action`,
  `ui_eyebrow`; "ui-form-only" fieldsets; `record.breakdown_card` for amounts. An action's own dialog answers with
  `ui.record_views.dialog_response` / `saved_response`.
- The drawer's form: fieldsets are its sections (`classes=("collapse",)` for the rarely needed ones), `readonly_fields`
  a locked strip, an inline's rows summary rows (`ui_summary_fields` on the inline: `(("amount", "currency"),
  "interval")`; `ui_inline_table = True` keeps an editable table). `ui_archive_field = "active"` (and
  `ui_archive_text`) adds Archive, and a record in use can then only be archived. A picker offers "+ Add “<typed>”"
  by itself when the related admin lets the person add.
- A link to a list filtered by a parent (`?customer__id__exact=12`) shows as a pill by itself; no filter needed. A
  link that names only a view (`?view=failed`) opens it with its lookups.

## Copy (DESIGN_SYSTEM.md §16)

- Buttons: verb + noun, no punctuation ("Add customer", "Export payments"). Never "Submit", "Get started", "Click
  here".
- Empty state: "No customers yet." / "Customers appear here after their first payment." / [Add customer].
- Error: what happened + what to do, no blame. Toast: past tense, under 4 words.
- Dates in the project's formats ("3 Jan, 15:25" by default), the year only when not this one; relative times in
  feeds ("5 min ago").
- Wrap every text in `gettext` / `{% trans %}`.

## Backend: Django's own way, and safe

- Models, `ModelForm` / `Form` for every input, class-based views (`UIPage`, `UIFormPage`, `UIModelPage` in
  `ui/views.py`) or the admin's own views; business logic in `services/`.
- Permissions on every view (`permission = "app.codename"`, `has_*_permission`, `admin_site.admin_view`); changes
  only by POST with CSRF (`@require_POST`), redirects only to safe URLs (`url_has_allowed_host_and_scheme`).
- The ORM only (no raw SQL), never client data as filter keywords (`qs.filter(**request.GET)`); validate with forms.
- Templates escape; `format_html` for HTML built in Python, never `mark_safe` on anything a person typed.
- Scripts: static files or `nonce="{{ csp_nonce }}"`, Alpine expressions the CSP build parses (logic in
  `Alpine.data` components), no inline handlers, nothing loaded from another host.

## Fast

- `select_related` / `prefetch_related` for every relation a list shows; no query per row in a template.
- Expensive numbers and charts: their own fragment URL, cached with Django's cache framework (per user where they
  differ, a short timeout), `ETag` / `Last-Modified` through `django.views.decorators.http.condition`.
- No new JavaScript library, web font or image where a token, an SVG or CSS does it.

## Mobile

Every screen works from 360 px wide: tables become cards, toolbars become search + a "Filter" sheet, dialogs become
sheets, touch targets 44 px, no hover-only controls, inputs 16 px font. Check it at 390 px before you're done.

## Done means

- [ ] One primary action; titles, buttons and empty states follow the copy rules.
- [ ] Loading, empty, filtered-empty and error states exist and look like this theme.
- [ ] Works in light and dark mode, at 390 px and 1440 px, by keyboard.
- [ ] No hex values or raw palette classes in templates; no inline script or handler.
- [ ] Views check permissions, inputs go through forms, querysets don't repeat per row.
