#!/bin/sh
# The admin's Romanian catalogue, locale/ro/LC_MESSAGES/django.po (docs/admin-romanian.md says how to translate).
# Run from backend/api (make messages) after code adds or changes texts: it extracts every text the admin can show,
# keeps the translations made already, and prints what is left to translate. Needs GNU gettext (brew install gettext,
# apt install gettext) and the project's Python with its packages ($PYTHON, default python3).
#
#   1. Django's makemessages over superapp/ and over copies of the installed apps whose texts are translated here
#      (EXTRACTED: they ship no Romanian, or allauth's, without diacritics and in the familiar "tu"). The copies go in
#      site-packages/ here (git-ignored, removed after): nothing is written into the venv.
#   2. The texts that Django's and phonenumber_field's own Romanian catalogues leave untranslated (GAPS: they show in
#      English) join them. Every other text of theirs keeps their translation.
#   3. Merged into the .po: a changed text keeps its old translation, marked fuzzy for review; obsolete entries go.
#   4. Prints the counts, then the untranslated and fuzzy entries: translate them, drop the fuzzy flags, then run
#      make compilemessages and look at the pages.
set -eu
cd "$(dirname "$0")/.."

EXTRACTED="unfold import_export django_celery_beat django_celery_results guardian admin_confirm massadmin turnstile
    timezone_field django_svelte_jsoneditor allauth"
GAPS="django/conf/locale django/contrib/admin/locale django/contrib/auth/locale django/contrib/contenttypes/locale
    django/contrib/humanize/locale phonenumber_field/locale"

python=${PYTHON:-python3}
export SECRET_KEY="${SECRET_KEY:-dev}"
po=locale/ro/LC_MESSAGES/django.po
pot=locale/django.pot
site=$("$python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
work=$(mktemp -d)
trap 'rm -rf "$work" site-packages "$pot"' EXIT

mkdir -p locale/ro/LC_MESSAGES
[ ! -f "$po" ] || cp "$po" "$work/previous.po"

rm -rf site-packages && mkdir site-packages
for package in $EXTRACTED; do
    # allauth's parts this project doesn't install (headless, idp, usersessions, the social providers) stay out.
    rsync -a --exclude locale --exclude static --exclude __pycache__ --exclude tests --exclude migrations \
        --exclude /allauth/headless --exclude /allauth/idp --exclude /allauth/usersessions \
        --exclude /allauth/socialaccount/providers "$site/$package" site-packages/
done
"$python" manage.py makemessages --locale ro --keep-pot --no-wrap --add-location file --verbosity 0 \
    --ignore node_modules --ignore tests --ignore migrations --ignore venv
[ -f "$work/previous.po" ] || cp "$po" "$work/previous.po"

gaps() {  # the untranslated and fuzzy entries of the GAPS catalogues, without their guesses
    for folder in $GAPS; do
        find "$site/$folder" -path '*/locale/ro/LC_MESSAGES/django.po'
    done | while read -r catalogue; do
        part="$work/gaps-$(echo "$catalogue" | cksum | cut -d' ' -f1)"
        msgattrib --untranslated --no-obsolete --no-wrap --force-po "$catalogue" -o "$part-untranslated.po"
        msgattrib --only-fuzzy --clear-fuzzy --empty --no-obsolete --no-wrap --force-po "$catalogue" -o "$part-fuzzy.po"
        echo "$part-untranslated.po" "$part-fuzzy.po"
    done | xargs msgcat --use-first --no-wrap -o "$work/gaps.po"
}
gaps
msgcat --use-first --no-wrap "$pot" "$work/gaps.po" -o "$work/all.pot"
msgmerge --quiet --previous --no-wrap "$work/previous.po" "$work/all.pot" -o "$work/merged.po"
# Without the merge's date in the header: a run that changes no text changes no line.
msgattrib --no-obsolete --no-wrap "$work/merged.po" | sed '/^"POT-Creation-Date: /d; /^"Report-Msgid-Bugs-To: /d' > "$po"

count() { msgattrib "$@" "$po" 2>/dev/null | grep -c '^msgid ' | awk '{print ($1 > 0 ? $1 - 1 : 0)}'; }
echo "$po: $(count --translated --no-fuzzy) translated, $(count --untranslated) untranslated, $(count --only-fuzzy) fuzzy" >&2
msgattrib --untranslated --no-wrap "$po"
msgattrib --only-fuzzy --no-wrap "$po"
