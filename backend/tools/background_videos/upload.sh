#!/usr/bin/env bash
# Uploads a folder of fireplace files to radiocrestin-admin-public under public/<prefix>/, each with its
# content type and a 1-year immutable Cache-Control (the folder's name is the content's version).
# Credentials come from the infrastructure repository's radio secrets, into the environment only.
# Usage: upload.sh <local folder> <key prefix under public/>
set -euo pipefail
folder="$1"; prefix="$2"
secrets=~/Documents/Projects/bringes-infrastructure/environments/radio_crestin_production/secrets/secrets.yaml
value() { sed -n "s/^[[:space:]]*$1:[[:space:]]*//p" "$secrets" | head -1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//'; }

export AWS_ACCESS_KEY_ID="$(value AWS_PUBLIC_ACCESS_KEY_ID)"
export AWS_SECRET_ACCESS_KEY="$(value AWS_PUBLIC_SECRET_ACCESS_KEY)"
export AWS_DEFAULT_REGION="$(value AWS_PUBLIC_S3_REGION_NAME)"
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
endpoint="$(value AWS_PUBLIC_ENDPOINT_URL)"
bucket="$(value AWS_PUBLIC_STORAGE_BUCKET_NAME)"

type_of() {
  case "$1" in
    *.m3u8) echo application/vnd.apple.mpegurl ;; *.mp4) echo video/mp4 ;; *.m4a) echo audio/mp4 ;;
    *.jpg) echo image/jpeg ;; *.webp) echo image/webp ;; *) echo application/octet-stream ;;
  esac
}

for file in "$folder"/*; do
  name=$(basename "$file")
  aws s3 cp --only-show-errors --endpoint-url "$endpoint" "$file" "s3://$bucket/public/$prefix/$name" \
    --content-type "$(type_of "$name")" --cache-control "public, max-age=31536000, immutable"
  echo "uploaded public/$prefix/$name"
done
