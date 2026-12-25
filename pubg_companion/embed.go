// Package bgapp 은 exe에 함께 넣는 앱 파일이다. (exe/ 폴더 참고)
package bgapp

import "embed"

//go:embed index.html data maps
var Files embed.FS
