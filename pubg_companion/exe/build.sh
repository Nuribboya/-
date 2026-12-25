#!/bin/sh
# exe 만들기: sh exe/build.sh  → dist/BaegeuApp.exe  (리눅스, 맥, 윈도우 어디서나. Go만 있으면 된다)
set -e
cd "$(dirname "$0")/.."
(cd exe && go run github.com/tc-hib/go-winres@v0.3.3 make --in winres.json --out rsrc --arch amd64)
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -buildvcs=false -ldflags "-H windowsgui -s -w" -o dist/BaegeuApp.exe ./exe
ls -l dist
