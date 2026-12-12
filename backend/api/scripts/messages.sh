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
#      English) join them: their empty and fuzzy entries, and the texts of the package's English catalogue that the
#      Romanian one doesn't have yet. Every other text of theirs keeps their translation.
#   3. Merged into the .po: a changed text keeps its old translation, marked fuzzy for review; obsolete entries go,
#      but not our overrides of the GAPS packages' translations (an entry of ours whose text one of them still has,
#      such as Django's change messages, "{fields} schimbat pentru …", or its password validators' hints). djangojs.po gets the same for the admin's
#      JavaScript (the date shortcuts, the permission picker): the gaps of Django's own, and our overrides of its
#      translations (its "%s disponibil" for "Available %s"); our JavaScript reads its words from the page.
#   4. Prints the counts, then the untranslated and fuzzy entries: translate them, drop the fuzzy flags, then run
#      make compilemessages and look at the pages.
set -eu
cd "$(dirname "$0")/.."

EXTRACTED="unfold import_export django_celery_beat django_celery_results guardian turnstile
    timezone_field django_svelte_jsoneditor allauth"
GAPS="django/conf/locale django/contrib/admin/locale django/contrib/auth/locale django/contrib/contenttypes/locale
    django/contrib/humanize/locale phonenumber_field/locale"

python=${PYTHON:-python3}
export SECRET_KEY="${SECRET_KEY:-dev}"
po=locale/ro/LC_MESSAGES/django.po
js=locale/ro/LC_MESSAGES/djangojs.po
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

gaps() {  # $1: the domain, $2: the folders. Their texts without a Romanian translation, without their guesses.
    for folder in $2; do
        find "$site/$folder" -path "*/locale/ro/LC_MESSAGES/$1.po"
    done | while read -r catalogue; do
        part="$work/gaps-$1-$(echo "$catalogue" | cksum | cut -d' ' -f1)"
        english="${catalogue%/ro/LC_MESSAGES/$1.po}/en/LC_MESSAGES/$1.po"
        if [ -f "$english" ]; then  # also the texts added since the Romanian was last updated
            msgmerge --quiet --no-fuzzy-matching --no-wrap "$catalogue" "$english" -o "$part-all.po"
        else
            cp "$catalogue" "$part-all.po"
        fi
        msgattrib --untranslated --no-obsolete --no-wrap --force-po "$part-all.po" -o "$part-untranslated.po"
        msgattrib --only-fuzzy --clear-fuzzy --empty --no-obsolete --no-wrap --force-po "$part-all.po" -o "$part-fuzzy.po"
        echo "$part-untranslated.po" "$part-fuzzy.po"
    done | xargs msgcat --use-first --no-wrap --force-po -o "$work/gaps-$1.po"
}

update() {  # $1: the .po to update (from $2, its old self), $3: the template. Without the merge's date in the header:
    # a run that changes no text changes no line.
    msgmerge --quiet --previous --no-wrap "$2" "$3" -o "$work/merged.po"
    msgattrib --no-obsolete --no-wrap "$work/merged.po" | sed '/^"POT-Creation-Date: /d; /^"Report-Msgid-Bugs-To: /d' \
        > "$1"
}

overrides() {  # $1: our old .po, $2: Django's English catalogue, $3: the template so far, $4: the output. Our entries
    # whose text Django has and the template doesn't: our overrides of Django's Romanian, kept (without line numbers).
    msgcomm --more-than=1 --no-location --no-wrap --force-po "$1" "$2" -o "$work/common.po"
    msgcomm --less-than=2 --no-wrap --force-po "$3" "$work/common.po" -o "$work/either.po"
    msgcomm --more-than=1 --no-location --no-wrap --force-po "$work/either.po" "$work/common.po" -o "$4"
}

english() {  # $1: the domain, $2: the folders. Their English catalogues in one: the texts they still have.
    for folder in $2; do
        find "$site/$folder" -path "*/locale/en/LC_MESSAGES/$1.po"
    done | xargs msgcat --use-first --no-wrap --force-po -o "$work/english-$1.po"
}

gaps django "$GAPS"
english django "$GAPS"
msgcat --use-first --no-wrap "$pot" "$work/gaps-django.po" -o "$work/ours.pot"
overrides "$work/previous.po" "$work/english-django.po" "$work/ours.pot" "$work/overrides-django.po"
msgcat --use-first --no-wrap "$work/ours.pot" "$work/overrides-django.po" -o "$work/all.pot"
update "$po" "$work/previous.po" "$work/all.pot"

gaps djangojs "django/contrib/admin/locale"
[ -f "$js" ] || sed -n '1,/^$/p' "$po" > "$js"  # a new catalogue starts with django.po's header
msgcomm --more-than=1 --no-wrap --force-po "$js" "$site/django/contrib/admin/locale/en/LC_MESSAGES/djangojs.po" \
    -o "$work/overrides-djangojs.po"
msgcat --use-first --no-wrap --force-po "$work/gaps-djangojs.po" "$work/overrides-djangojs.po" -o "$work/all-djangojs.pot"
update "$js" "$js" "$work/all-djangojs.pot"

count() { msgattrib "$@" 2>/dev/null | grep -c '^msgid ' | awk '{print ($1 > 0 ? $1 - 1 : 0)}'; }
for catalogue in "$po" "$js"; do
    echo "$catalogue: $(count --translated --no-fuzzy "$catalogue") translated," \
        "$(count --untranslated "$catalogue") untranslated, $(count --only-fuzzy "$catalogue") fuzzy" >&2
    msgattrib --untranslated --no-wrap "$catalogue"
    msgattrib --only-fuzzy --no-wrap "$catalogue"
done
