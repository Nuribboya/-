//go:build !windows

package main

import (
	"fmt"
	"os"
)

// 윈도우가 아닌 곳에서는 시험용으로 앱 폴더만 만든다: go run ./exe <폴더>
func main() {
	dir := os.Args[1]
	if err := prepare(dir); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	fmt.Println(page(dir))
}
