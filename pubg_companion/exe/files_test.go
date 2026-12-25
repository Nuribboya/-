package main

import (
	"bgapp"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// serve 는 깃허브 흉내다. files 의 내용을 목록과 파일로 내준다. bad 에 적은 파일은 엉뚱한 내용을 준다
func serve(t *testing.T, files map[string]string, bad string) *int {
	n := 0
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/trees/") {
			var l []entry
			for p, b := range files {
				l = append(l, entry{p, "blob", sum([]byte(b))})
			}
			json.NewEncoder(w).Encode(map[string]any{"tree": l})
			return
		}
		for p, b := range files {
			if strings.HasSuffix(r.URL.Path, sum([]byte(b))) {
				n++
				if p == bad {
					b = "?"
				}
				fmt.Fprint(w, b)
				return
			}
		}
		http.NotFound(w, r)
	}))
	old := git
	git = s.URL
	t.Cleanup(func() { git = old; s.Close() })
	return &n
}

// repo 는 exe에 든 것과 같은 파일 묶음이다
func repo(t *testing.T) map[string]string {
	m := map[string]string{"tools/check.js": "x"}
	for _, d := range []string{".", "data", "maps", "maps/hi"} {
		l, err := bgapp.Files.ReadDir(d)
		if err != nil {
			t.Fatal(err)
		}
		for _, e := range l {
			if !e.IsDir() {
				p := strings.TrimPrefix(d+"/"+e.Name(), "./")
				b, _ := bgapp.Files.ReadFile(p)
				m[p] = string(b)
			}
		}
	}
	return m
}

func read(t *testing.T, dir, p string) string {
	b, err := os.ReadFile(filepath.Join(dir, p))
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestPrepare(t *testing.T) {
	r, dir := repo(t), t.TempDir()
	if !strings.Contains(r["index.html"], "<title>"+title+"</title>") {
		t.Fatal("창 이름이 index.html 의 제목과 다름")
	}
	n := serve(t, r, "")
	if err := prepare(dir); err != nil || *n != 0 {
		t.Fatal("exe와 같은 자료인데 다시 받음", *n, err)
	}
	if p := read(t, dir, "app.html"); !strings.Contains(p, `<head><script src="host.js"></script>`) {
		t.Fatal("host.js 가 안 들어감")
	}
	if !strings.HasPrefix(read(t, dir, "data/meta.json.js"), `bgData["data/meta.json"]={`) {
		t.Fatal("자료 스크립트가 이상함")
	}
	// 매주 갱신: 바뀐 파일만 받고, 화면용 파일도 다시 만든다
	r["data/meta.json"] = `{"made":"2027-01-06"}`
	r["maps/new.jpg"] = "새 지도"
	if err := prepare(dir); err != nil || *n != 2 {
		t.Fatal("바뀐 파일 2개만 받아야 함", *n, err)
	}
	if read(t, dir, "data/meta.json.js") != `bgData["data/meta.json"]={"made":"2027-01-06"};` || read(t, dir, "maps/new.jpg") != "새 지도" {
		t.Fatal("새 자료가 안 들어감")
	}
	if err := prepare(dir); err != nil || *n != 2 {
		t.Fatal("그대로인데 다시 받음", *n, err)
	}
	// 화면 파일이 지워졌거나, 새 자료로 바꾸는 도중에 꺼졌으면 다시 만든다
	os.Remove(filepath.Join(dir, "app.html"))
	if err := prepare(dir); err != nil {
		t.Fatal(err)
	}
	read(t, dir, "app.html")
	r["data/meta.json"] = `{"made":"2027-01-13"}`
	update(dir)
	if err := prepare(dir); err != nil || read(t, dir, "data/meta.json.js") != `bgData["data/meta.json"]={"made":"2027-01-13"};` {
		t.Fatal("바꾸는 도중에 꺼진 뒤 옛 자료로 열림", err)
	}
}

func TestBadDownload(t *testing.T) {
	r, dir := repo(t), t.TempDir()
	serve(t, r, "")
	prepare(dir)
	old := read(t, dir, "data/taego.json")
	r["data/erangel.json"], r["data/taego.json"] = `{"a":1}`, `{"b":1}`
	serve(t, r, "data/erangel.json")
	if n, err := update(dir); err == nil || n != 0 || read(t, dir, "data/taego.json") != old {
		t.Fatal("하나가 깨졌으면 아무것도 바꾸면 안 됨", n, err)
	}
	git = "http://127.0.0.1:1"
	if err := prepare(dir); err != nil {
		t.Fatal("인터넷이 안 돼도 열려야 함", err)
	}
}

func TestDiff(t *testing.T) {
	var l []entry
	for _, p := range []string{"../a.json", "data/../../a.json", "exe/main.go", "data/x.js", "index.html/x", `data\a.json`} {
		l = append(l, entry{p, "blob", "0"})
	}
	b, _ := json.Marshal(map[string]any{"tree": l})
	if n, err := diff(t.TempDir(), b); err == nil || n != nil {
		t.Fatal("모르는 파일만 있는 목록을 받아들임", n)
	}
	for p := range repo(t) {
		l = append(l, entry{p, "blob", "0"})
	}
	b, _ = json.Marshal(map[string]any{"tree": l})
	n, err := diff(t.TempDir(), b)
	if err != nil || len(n) != 24 {
		t.Fatal("앱 파일 24개여야 함", len(n), err)
	}
	for _, e := range n {
		if strings.Contains(e.Path, "..") || strings.HasPrefix(e.Path, "exe") {
			t.Fatal(e.Path)
		}
	}
}

func TestPage(t *testing.T) {
	if p := page("C:/Users/홍 길동/AppData/Local/BaegeuApp"); p != "file:///C:/Users/%ED%99%8D%20%EA%B8%B8%EB%8F%99/AppData/Local/BaegeuApp/app.html#game" {
		t.Fatal(p)
	}
}
