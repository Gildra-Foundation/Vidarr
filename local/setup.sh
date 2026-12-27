#!/bin/sh
# Linux x86_64. Everything built here stays in this checkout.
set -eu
cd "$(dirname "$0")/.."
root=$PWD
out=$root/.artifacts
src=$out/sources
mkdir -p "$src" "$out/bin"
export PATH="$out/bin:$PATH"
mode=${1:-all}
case "$mode" in all|retail|forever|core) ;; *) exit 2 ;; esac

fetch_source() {
  repo=$src/$1
  mkdir -p "$repo"
  git -C "$repo" init -q
  git -C "$repo" cat-file -e "$3^{commit}" 2>/dev/null ||
    git -C "$repo" fetch --depth 1 "https://github.com/$2.git" "$3"
}
build_simc() {
  name=$1
  rev=$2
  fetch_source "$name" simulationcraft/simc "$rev"
  tree=$repo
  if [ ! -f "$tree/patched" ]; then
    git -C "$tree" checkout -q --detach "$rev"
    (
      cd "$tree"
      if [ "$name" = simc ]; then
        git apply "$root/infra/simc/gear-metadata.patch"
      else
        git apply --exclude=engine/item/item.cpp -C1 "$root/infra/simc/gear-metadata.patch"
      fi
      git apply "$root/infra/simc/batch-initialization.patch" "$root/infra/simc/auction-armor-reads.patch"
      if [ "$name" = simc-role ]; then
        git apply "$root/infra/simc/tank-rates.patch" "$root/infra/simc/role-spells.patch"
      fi
      touch patched
    )
  fi
  # Also upgrade existing pinned checkouts with the previous patched marker.
  if [ "$name" = simc ]; then
    for patch in modern-base drop-level-squish resource-enchants; do
      if ! git -C "$tree" apply --reverse --check --quiet "$root/infra/simc/$patch.patch"; then
        git -C "$tree" apply "$root/infra/simc/$patch.patch"
      fi
    done
  fi
  make -C "$tree/engine" release -j"${JOBS:-3}" SC_NO_NETWORKING=1
  cp "$tree/engine/simc" "$out/$name"
  if [ "$name" = simc ]; then
    mkdir -p "$out/profiles"
    cp -R "$tree/profiles/MID2/." "$out/profiles/"
  fi
}
(cd backend && go build -o "$out/gear-engine" ./cmd/gear-desktop-engine)
sh packages/gear-core/build.sh "$out" native
if [ "$mode" = forever ] || [ "$mode" = all ]; then
  command -v buf >/dev/null || GOBIN="$out/bin" go install github.com/bufbuild/buf/cmd/buf@v1.72.0
  GOBIN="$out/bin" go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.11
  f=$root/scripts/forever-auction
  ordinary=3e8c0ec07c76c20a0ca36284ecfc42a236276aa2
  raid=90ac6342980a6248278ad1833b285864d84d47f9
  fetch_source wowsims wowsims/forever "$ordinary"
  fetch_source wowsims wowsims/forever "$raid"
  git -C "$repo" show "$ordinary:assets/database/db.json" > "$out/db.json"
  test -d "$out/raid" || sh "$f/reference/build-raid.sh" "$repo" "$out/raid"
  test -d "$out/pair" || sh "$f/reference/build.sh" "$repo" "$out/pair" --pair-eye-control
  test -d "$out/auction" || sh "$f/reference/build.sh" "$repo" "$out/auction" --auction-control
  mkdir -p "$f/raid-engine" "$f/reference-engine"
  for file in score set-delta db.json LICENSE WOWSIMS-REVISION; do cp "$out/raid/$file" "$f/raid-engine/"; done
  cp "$out/pair/score-pair" "$f/reference-engine/score"
  cp "$out/pair/set-delta-pair" "$f/reference-engine/set-delta"
  cp "$out/pair/LICENSE" "$out/pair/WOWSIMS-REVISION" "$f/reference-engine/"
  cp "$out/auction/score-branch-pgo" "$f/reference-engine/score-auction"
  echo 25715669b6084b513abc518950a487d22ebcf9bd > "$f/reference-engine/PAIR-RATES"
  fetch_source foreversims BGannon2/foreversims ea291ead6723893c4e491197b2b6eb0fcb7b35a7
  test -d "$f/engine" || sh "$f/build-engine.sh" "$repo" "$f/engine" --book-dev
  git rev-parse HEAD > "$f/REVISION"
fi
if [ "$mode" = retail ] || [ "$mode" = all ]; then
  build_simc simc 18428cd3902412abc8ee274d19567d603e674e66
  build_simc simc-role 8845492f54f3bf191ad79c09491c0c69d034ab28
fi
