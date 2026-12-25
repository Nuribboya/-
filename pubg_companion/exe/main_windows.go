package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

var (
	user32       = windows.NewLazySystemDLL("user32.dll")
	findWindowEx = user32.NewProc("FindWindowExW")
	windowText   = user32.NewProc("GetWindowTextW")
	monitors     = user32.NewProc("EnumDisplayMonitors")
	monitorInfo  = user32.NewProc("GetMonitorInfoW")
	setWindowPos = user32.NewProc("SetWindowPos")
	showWindow   = user32.NewProc("ShowWindow")
	isIconic     = user32.NewProc("IsIconic")
	foreground   = user32.NewProc("SetForegroundWindow")
)

func main() {
	// 연달아 두 번 눌러도 하나만 돈다
	lock, err := windows.CreateMutex(nil, false, w(`Local\BaegeuApp`))
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		return
	}
	defer windows.CloseHandle(lock)
	if err := run(); err != nil {
		windows.MessageBox(0, w("앱을 열지 못했습니다.\n\n"+err.Error()), w(title), windows.MB_ICONERROR)
		os.Exit(1)
	}
}

func run() error {
	base, err := os.UserCacheDir() // C:\Users\이름\AppData\Local
	if err != nil {
		return err
	}
	dir := filepath.Join(base, "BaegeuApp")
	profile := filepath.Join(dir, "browser")
	if h := find(profile); h != 0 { // 이미 떠 있으면 앞으로 가져온다
		if r, _, _ := isIconic.Call(h); r != 0 {
			showWindow.Call(h, windows.SW_RESTORE)
		}
		foreground.Call(h)
		return nil
	}
	s := load(dir)
	if err := prepare(dir, &s); err != nil {
		return err
	}
	if err := save(dir, s); err != nil {
		return err
	}
	exe := browser()
	if exe == "" { // 크로미움 계열이 하나도 없으면 기본 브라우저로 연다
		return windows.ShellExecute(0, w("open"), w(filepath.Join(dir, "app.html")), nil, nil, windows.SW_SHOWNORMAL)
	}
	args := []string{"--app=" + page(dir), "--user-data-dir=" + profile, "--no-first-run", "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble"}
	side := second()
	if s.Placed || side == nil {
		side = nil
	} else {
		args = append(args, fmt.Sprintf("--window-position=%d,%d", side.Left+40, side.Top+40))
	}
	c := exec.Command(exe, args...)
	c.Dir = dir
	if err := c.Start(); err != nil {
		return err
	}
	// 처음 한 번만 두 번째 모니터에 꽉 차게 놓는다. 그 뒤로는 마지막에 둔 자리에 뜬다
	for i := 0; side != nil && i < 75; i++ {
		time.Sleep(200 * time.Millisecond)
		if h := find(profile); h != 0 {
			place(h, side)
			s.Placed = true
			return save(dir, s)
		}
	}
	return nil
}

func w(s string) *uint16 { p, _ := windows.UTF16PtrFromString(s); return p }

// browser 는 창으로 띄울 브라우저를 찾는다. 엣지는 윈도우 10, 11에 기본으로 있다
func browser() string {
	for _, n := range []string{"msedge.exe", "chrome.exe", "whale.exe"} {
		for _, root := range []registry.Key{registry.LOCAL_MACHINE, registry.CURRENT_USER} {
			k, err := registry.OpenKey(root, `SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\`+n, registry.QUERY_VALUE)
			if err != nil {
				continue
			}
			p, _, _ := k.GetStringValue("")
			k.Close()
			p = strings.Trim(p, `"`)
			if i, err := os.Stat(p); err == nil && !i.IsDir() {
				return p
			}
		}
	}
	return ""
}

// find 는 우리가 띄운 브라우저의 앱 창이다. 크로미움은 프로필 폴더 이름을 단 숨은 창을 하나 두므로 그 주인을 찾는다
func find(profile string) (found uintptr) {
	h, _, _ := findWindowEx.Call(^uintptr(2), 0, uintptr(unsafe.Pointer(w("Chrome_MessageWindow"))), uintptr(unsafe.Pointer(w(profile)))) // ^2 = HWND_MESSAGE
	if h == 0 {
		return 0
	}
	var owner uint32
	windows.GetWindowThreadProcessId(windows.HWND(h), &owner)
	windows.EnumWindows(windows.NewCallback(func(h windows.HWND, _ uintptr) uintptr {
		var pid uint32
		windows.GetWindowThreadProcessId(h, &pid)
		if pid != owner || !windows.IsWindowVisible(h) {
			return 1
		}
		b := make([]uint16, 200)
		windowText.Call(uintptr(h), uintptr(unsafe.Pointer(&b[0])), uintptr(len(b)))
		if strings.HasPrefix(windows.UTF16ToString(b), title) {
			found = uintptr(h)
			return 0
		}
		return 1
	}), nil)
	return
}

type rect struct{ Left, Top, Right, Bottom int32 }

// place 는 창을 그 자리로 옮긴 다음 그 모니터에 꽉 채운다
func place(h uintptr, r *rect) {
	setWindowPos.Call(h, 0, uintptr(r.Left+40), uintptr(r.Top+40), uintptr(r.Right-r.Left-80), uintptr(r.Bottom-r.Top-80), 0x14) // 앞뒤 순서와 활성 창은 그대로
	showWindow.Call(h, windows.SW_MAXIMIZE)
}

// second 는 주 모니터가 아닌 첫 모니터에서 작업 표시줄을 뺀 자리다
func second() (r *rect) {
	monitors.Call(0, 0, windows.NewCallback(func(m, _, _, _ uintptr) uintptr {
		i := struct {
			Size      uint32
			All, Work rect
			Flags     uint32
		}{Size: 40}
		if ok, _, _ := monitorInfo.Call(m, uintptr(unsafe.Pointer(&i))); ok != 0 && i.Flags&1 == 0 && r == nil {
			r = &i.Work
		}
		return 1
	}), 0)
	return
}
