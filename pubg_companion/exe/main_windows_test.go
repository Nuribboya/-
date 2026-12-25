package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// 진짜 윈도우와 진짜 엣지에서 다 만든 exe를 눌러 본다. BG_EXE 에 exe 경로를 준다 (.github/workflows/baegeu-app-exe.yml)
func TestExe(t *testing.T) {
	exe := os.Getenv("BG_EXE")
	if exe == "" {
		t.Skip("BG_EXE 가 없음")
	}
	base, _ := os.UserCacheDir()
	dir := filepath.Join(base, "BaegeuApp")
	profile := filepath.Join(dir, "browser")
	press := func(name string) (h uintptr) {
		start := time.Now()
		if err := exec.Command(exe).Run(); err != nil {
			t.Fatal(name, err)
		}
		took := time.Since(start).Round(100 * time.Millisecond)
		for i := 0; i < 150 && h == 0; i++ {
			time.Sleep(100 * time.Millisecond)
			h = find(profile)
		}
		if h == 0 {
			t.Fatal(name, "창이 안 뜸")
		}
		time.Sleep(2 * time.Second)
		var r rect
		user32.NewProc("GetWindowRect").Call(h, uintptr(unsafe.Pointer(&r)))
		full, _, _ := isZoomed.Call(h)
		all := windowsOf(h)
		t.Log(name, "/ exe가 켜져 있던 시간", took, "/ 창", r, "/ 꽉 참", full == 1, "/ 뜬 창", all)
		if len(all) != 1 {
			t.Error(name, "앱 창 말고 다른 창이 같이 뜸")
		}
		if to := monitor(); full == 0 || r.Left < to.Left-20 || r.Right > to.Right+20 {
			t.Error(name, "정한 모니터에 꽉 차지 않음", to)
		}
		return
	}
	h := press("처음")
	if press("떠 있을 때 또") != h {
		t.Error("창을 새로 띄움")
	}
	user32.NewProc("PostMessageW").Call(h, 0x10, 0, 0) // 창 닫기
	for i := 0; i < 100 && find(profile) != 0; i++ {
		time.Sleep(100 * time.Millisecond)
	}
	time.Sleep(2 * time.Second)
	press("닫고 다시")
	if n, err := update(dir); n != 0 || err != nil {
		t.Error("방금 받았는데 또 받거나 목록을 못 읽음", n, err)
	}
}

// windowsOf 는 같은 브라우저가 화면에 띄운 창 이름을 모두 모은다
func windowsOf(h uintptr) (all []string) {
	var owner uint32
	windows.GetWindowThreadProcessId(windows.HWND(h), &owner)
	windows.EnumWindows(windows.NewCallback(func(h windows.HWND, _ uintptr) uintptr {
		var pid uint32
		windows.GetWindowThreadProcessId(h, &pid)
		if pid == owner && windows.IsWindowVisible(h) {
			b := make([]uint16, 200)
			windowText.Call(uintptr(h), uintptr(unsafe.Pointer(&b[0])), uintptr(len(b)))
			all = append(all, windows.UTF16ToString(b))
		}
		return 1
	}), nil)
	return
}
