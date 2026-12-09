#!/usr/bin/env bash
set -euo pipefail

base=
head=$(git rev-parse HEAD)
url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY"
while IFS=$'\t' read -r number ref sha; do
    (( number < GITHUB_RUN_NUMBER )) || continue
    if [[ $GITHUB_REF_TYPE == tag ]]; then
        [[ $ref == v* && $ref != "$GITHUB_REF_NAME" ]] || continue
        [[ $(git rev-parse --verify "refs/tags/$ref^{commit}" 2>/dev/null) == "$sha" ]] || continue
    else
        [[ $ref == "$GITHUB_REF_NAME" ]] || continue
    fi
    git merge-base --is-ancestor "$sha" "$head" || continue
    base=$sha
    break
done < <(sort -k1,1nr "$1")

echo '## Зміни у збірці'
echo
if [[ -n $base ]]; then
    printf '[Порівняти збірки](%s/compare/%s...%s)\n\n' "$url" "$base" "$head"
    if [[ $base == "$head" ]]; then
        echo 'Нових комітів немає.'
        exit 0
    fi
    range="$base..$head"
else
    echo 'Перша збірка з доступною історією. Нижче наведено всі коміти.'
    echo
    range=$head
fi
git log --reverse --format="- [%h]($url/commit/%H) %s" "$range"
