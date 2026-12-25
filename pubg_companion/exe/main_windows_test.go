package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
	"unsafe"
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
	side := second()
	t.Log("두 번째 모니터", side)
	press := func(name string) uintptr {
		start := time.Now()
		if err := exec.Command(exe).Run(); err != nil {
			t.Fatal(name, err)
		}
		took := time.Since(start).Round(100 * time.Millisecond)
		h := uintptr(0)
		for i := 0; i < 150 && h == 0; i++ {
			time.Sleep(100 * time.Millisecond)
			h = find(profile)
		}
		if h == 0 {
			shot(t, name)
			t.Fatal(name, "창이 안 뜸")
		}
		time.Sleep(2 * time.Second)
		var r rect
		user32.NewProc("GetWindowRect").Call(h, uintptr(unsafe.Pointer(&r)))
		full, _, _ := user32.NewProc("IsZoomed").Call(h)
		front, _, _ := user32.NewProc("GetForegroundWindow").Call()
		t.Log(name, "exe가 켜져 있던 시간", took, "창", r, "꽉 참", full, "맨 앞", front == h)
		if side != nil && (full == 0 || r.Left < side.Left-20 || r.Right > side.Right+20) {
			t.Error(name, "두 번째 모니터에 꽉 차지 않음")
		}
		shot(t, name)
		return h
	}
	h := press("1-first")
	if press("2-again") != h {
		t.Error("이미 떠 있는데 창을 새로 띄움")
	}
	user32.NewProc("PostMessageW").Call(h, 0x10, 0, 0) // 창 닫기
	for i := 0; i < 100 && find(profile) != 0; i++ {
		time.Sleep(100 * time.Millisecond)
	}
	time.Sleep(2 * time.Second)
	press("3-reopened")
	if n, err := update(dir); n != 0 || err != nil {
		t.Error("방금 받았는데 또 받거나 목록을 못 읽음", n, err)
	}
}

// shot 은 모든 모니터를 한 장으로 찍는다
func shot(t *testing.T, name string) {
	p := filepath.Join(os.Getenv("BG_SHOTS"), name+".png")
	out, err := exec.Command("powershell", "-NoProfile", "-Command", fmt.Sprintf(`Add-Type -A System.Windows.Forms,System.Drawing
$v=[Windows.Forms.SystemInformation]::VirtualScreen;$b=New-Object Drawing.Bitmap $v.Width,$v.Height
[Drawing.Graphics]::FromImage($b).CopyFromScreen($v.Location,[Drawing.Point]::Empty,$v.Size);$b.Save('%s')`, p)).CombinedOutput()
	if err != nil {
		t.Log("화면을 못 찍음", err, string(out))
	}
}
