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
	isZoomed     = user32.NewProc("IsZoomed")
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
	if err := prepare(dir); err != nil {
		return err
	}
	exe := browser()
	if exe == "" { // 크로미움 계열이 하나도 없으면 기본 브라우저로 연다
		return windows.ShellExecute(0, w("open"), w(filepath.Join(dir, "app.html")), nil, nil, windows.SW_SHOWNORMAL)
	}
	to := monitor()
	c := exec.Command(exe, "--app="+page(dir), "--user-data-dir="+profile, "--no-first-run", "--no-default-browser-check", "--disable-sync",
		"--lang=ko", "--disable-background-mode", "--hide-crash-restore-bubble", fmt.Sprintf("--window-position=%d,%d", to.Left+40, to.Top+40))
	c.Dir = dir
	if err := c.Start(); err != nil {
		return err
	}
	for i, tried := 0, 0; i < 75; i++ { // 창이 뜨면 그 모니터에 꽉 채우고 끝낸다. 엣지는 앱 창의 자리를 기억하지 않아서 매번 한다
		time.Sleep(200 * time.Millisecond)
		h := find(profile)
		if h == 0 {
			continue
		}
		if full, _, _ := isZoomed.Call(h); tried > 0 && full != 0 || tried == 5 {
			break
		}
		setWindowPos.Call(h, 0, uintptr(to.Left+40), uintptr(to.Top+40), uintptr(to.Right-to.Left-80), uintptr(to.Bottom-to.Top-80), 0x14) // 앞뒤 순서와 활성 창은 그대로
		showWindow.Call(h, windows.SW_MAXIMIZE)
		tried++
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

// monitor 는 창을 놓을 자리다. 게임이 도는 주 모니터가 아닌 첫 모니터, 모니터가 하나면 그 모니터. 작업 표시줄은 뺀다
func monitor() (r rect) {
	found := false
	monitors.Call(0, 0, windows.NewCallback(func(m, _, _, _ uintptr) uintptr {
		i := struct {
			Size      uint32
			All, Work rect
			Flags     uint32
		}{Size: 40}
		if ok, _, _ := monitorInfo.Call(m, uintptr(unsafe.Pointer(&i))); ok != 0 && !found {
			r, found = i.Work, i.Flags&1 == 0 // 1 = 주 모니터
		}
		return 1
	}), 0)
	return
}
