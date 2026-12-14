#!/usr/bin/env bash
# Public Kaggle datasets via direct API, no credentials.
# Raw data goes to ../data/raw and must NOT be committed.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/raw
cd data/raw
curl -sL --fail -o exercise-detection.zip \
  "https://www.kaggle.com/api/v1/datasets/download/mrigaankjaswal/exercise-detection-dataset"
curl -sL --fail -o vhm-fitness-motion-60k.zip \
  "https://www.kaggle.com/api/v1/datasets/download/minhhong552/vhm-fitness-motion-60k-synthetic-rgb-and-pose"
curl -sL --fail -o squat-exercise-pose.zip \
  "https://www.kaggle.com/api/v1/datasets/download/thashmiladewmini/squat-exercise-pose-dataset"
for slug in mrigaankjaswal/exercise-detection-dataset \
            minhhong552/vhm-fitness-motion-60k-synthetic-rgb-and-pose \
            thashmiladewmini/squat-exercise-pose-dataset; do
  name=$(echo "$slug" | cut -d/ -f2)
  curl -sL "https://www.kaggle.com/api/v1/datasets/view/$slug" -o "$name.metadata.json"
done
mkdir -p exercise-detection squat-exercise-pose vhm
python3 -m zipfile -e exercise-detection.zip exercise-detection/
python3 -m zipfile -e squat-exercise-pose.zip squat-exercise-pose/
# VHM: extract pose/CSV/docs only; RGB frames and videos stay in the zip.
python3 - <<'PY'
import zipfile
with zipfile.ZipFile("vhm-fitness-motion-60k.zip") as f:
    f.extractall("vhm", members=[n for n in f.namelist()
                                  if not n.lower().endswith((".jpg", ".mp4", ".png", ".gif", ".ipynb"))])
PY
sha256sum ./*.zip
