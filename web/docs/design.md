# Design guideline: pages with a form

How radiocrestin.ro lays out and words a page where someone fills something in (the contact pages).
Open it before you build or restyle such a page. It was drawn for the station owner's update page, which moved to the
partner portal on the admin's address (backend app `partners`); its examples still show that page.

## The look stays the site's

- Colours, type and themes come from `public/styles/base.scss`: the page on `--bg-body`, the header panel and the cards on `--bg-header-container`, text `--text-color`, quiet text `--subtext-metadata-color`. Every page works in both themes (`data-theme="dark"` and `"light"`).
- One accent, amber `#fdae1c` with dark text on it: the main button, a ticked checkbox, the focus ring (`rgba(237, 138, 25, 0.3)`), a selected choice. Red `#e5484d` only for deleting and for errors. Green only for "it works" (a stream that plays).
- Inter, as everywhere. Titles 30–40 px, bold, tight letter spacing; section titles 20 px; labels 13.5 px semibold; hints 12.5 px quiet.
- Rounded, by level: the header panel 50 px (as on the homepage), a card 22–24 px, a field 12 px, buttons fully round (pills).

## Layout: a normal page, one column

```
╭─────────────────────────────────────────────────────────╮
│ (logo) Radio Creștin                           ✉   ◐    │   header: the homepage's rounded panel, nav only
╰─────────────────────────────────────────────────────────╯
  Actualizare date Aripi Spre Cer                              title: below the header, never inside it

  Datele titularului                                           section: title and one line, outside the card
  Persoana sau organizația care …
  ╭───────────────────────────────────────────╮
  │ fields                                    │                card: the section's fields
  ╰───────────────────────────────────────────╯
  … the next sections, one below another …

  [ Salvați datele ]                                           the save button: at the end, once
  Vă trimitem o copie pe e-mail. …
```

- The header panel holds only the navigation: no title, no text, no form, and no glow or gradient decoration.
- Everything is left-aligned under the logo, like a document. The form column is at most 880 px wide; it does not centre on wide screens.
- Sections follow one another in the order a person fills them in. No side rail, no steps bar, no floating action bar, no tabs.
- Fields: two per row where they belong together (CUI + registration number, site + Facebook), one per row otherwise; three short contact fields (email, phone, WhatsApp) may share a row. On a phone (≤ 640 px) everything is one column and nothing scrolls sideways.
- A card can end with a footer line (a note such as "Aceste date nu vor fi publicate.") on a slightly darker strip.

## Parts

- **Choice between kinds** (owner type): bordered tiles in a row, a dot and a name with a quiet example line under it; the chosen one gets an amber border and tint. Most common first: "Asociație sau biserică", "Persoană fizică", "Firmă".
- **Checkbox**: a 20 px rounded square (6 px), amber with a dark tick when on, inside a bordered row that is clickable as a whole and tints amber when on. Confirmations use it, one row each. Never the browser's default checkbox.
- **A list of things to edit** (the stations): one card per item, every card open, nothing to expand. The item's name first, then its picture in an inline row under it (thumbnail, what it should be, and a "Schimbați sigla" button), then its fields.
- **Values inherited from above** (a station's contacts falling back to the owner's): always show the field; when it's empty, the inherited value is its grey placeholder, with one hint saying so. No "has its own …" tick to reveal fields.
- **Deleting an item**: a red, labelled button ("Eliminați stația") at the card's bottom-right, above a thin line. A deleted item stays as a slim greyed card (grey picture, struck name, what will happen) with "Anulați eliminarea". Nothing disappears without a way back before saving.
- **Adding an item**: a dashed, full-width button after the list ("Adăugați o stație care nu este încă în Radio Creștin"); the new item is a card like the others.
- **Main button**: the amber pill at the end ("Salvați datele"), with what happens next in one or two quiet lines under it. A drastic alternative (remove everything) is a quiet link there, not a second button.
- **Errors**: under their field, in red, in plain words; after saving, the first one gets the focus.

## Words

- Romanian, as a well-made Romanian app writes it: short, plain, the polite plural ("Verificați", "Salvați", "dumneavoastră") everywhere, correct diacritics (ș, ț with a comma), sentence case, no exclamation marks, no English except names (Facebook, WhatsApp).
- Keep the familiar abbreviations people know: ONG, SRL, PFA, CUI.
- A checkbox speaks in the first person: "Confirm că …", "Am citit și accept …". Its text comes from the backend (`services/agreement_terms.py`), which stores it word for word as evidence: change it there.
- One action keeps one name: the button "Eliminați stația" leads to "Anulați eliminarea".
- Section titles say what's inside ("Datele titularului", "Date de contact publice", "Datele stațiilor", "Datele reprezentantului", "Confirmarea acordului").
- New or changed text is rewritten by Codex as a Romanian UX writer, then reviewed against these rules. The prompt used for the update page: polite plural, plain words for an older church volunteer, keep meaning and legal equivalence, change text only.
