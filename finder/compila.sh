#!/bin/sh
# Ricompila assets/clin-finder (Mac Apple e Intel) da clin_finder.m. Serve solo a chi modifica il sorgente: richiede Xcode.
set -eu
cd "$(dirname "$0")"
impronta="$(shasum -a 256 clin_finder.m | cut -c1-64)"
clang -fobjc-arc -fapplication-extension -Os -Wall -Wno-unguarded-availability-new -arch arm64 -arch x86_64 -mmacosx-version-min=11.0 \
  -DCLIN_SORGENTE="\"$impronta\"" -framework Cocoa -framework FinderSync -framework Foundation clin_finder.m -o ../assets/clin-finder
strip -x ../assets/clin-finder
codesign --force --sign - ../assets/clin-finder
ls -l ../assets/clin-finder
