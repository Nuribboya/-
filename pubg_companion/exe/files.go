// 나만의 배그 앱.exe: 앱 파일을 내 컴퓨터에 풀고, 새 자료가 있으면 받고, 엣지의 별도 창으로 띄운 뒤 스스로 꺼진다.
// 게임 중에 남는 것은 엣지 창뿐이다. 게임을 찾거나 읽거나 그 위에 그리는 기능은 없고, 넣지 않는다.
package main

import (
	"bgapp"
	"bytes"
	"context"
	"crypto/sha1"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

const title = "나만의 배그 앱" // index.html 의 <title>

var (
	git = "https://api.github.com/repos/Nuribboya/-/git"
	// 매주 갱신한 자료가 올라오는 브랜치. 없어지면 기본 브랜치를 본다
	refs = []string{"claude/quirky-dijkstra-pgo7ji", "HEAD"}
	// 받아서 덮어써도 되는 파일은 이것뿐이다
	ours = regexp.MustCompile(`^(index\.html|data/[a-z]+\.json|maps/(hi/)?[a-z]+\.(jpg|webp))$`)

	//go:embed host.js
	host []byte
	//go:embed icon.png
	icon []byte
)

// state 는 앱 폴더의 state.json 이다
type state struct {
	Build  string `json:"build"`  // 마지막으로 풀어 놓은 exe
	Placed bool   `json:"placed"` // 두 번째 모니터에 한 번 놓았다. 그 뒤로는 브라우저가 기억하는 자리를 쓴다
}

func load(dir string) (s state) {
	b, _ := os.ReadFile(filepath.Join(dir, "state.json"))
	_ = json.Unmarshal(b, &s)
	return
}

func save(dir string, s state) error {
	b, _ := json.Marshal(s)
	return put(dir, "state.json", b)
}

// put 은 다 쓴 다음에 바꿔 놓는다. 중간에 꺼져도 반쪽짜리 파일이 남지 않는다
func put(dir, name string, b []byte) error {
	p := filepath.Join(dir, filepath.FromSlash(name))
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		return err
	}
	if err := os.WriteFile(p+".tmp", b, 0o644); err != nil {
		return err
	}
	return os.Rename(p+".tmp", p)
}

// sum 은 깃이 파일에 매기는 번호다. 깃허브 목록의 번호와 비교해 바뀐 파일만 받는다
func sum(b []byte) string {
	h := sha1.New()
	fmt.Fprintf(h, "blob %d\x00", len(b))
	h.Write(b)
	return hex.EncodeToString(h.Sum(nil))
}

// prepare 는 앱 폴더를 최신으로 맞춘다. 인터넷이 안 되면 있는 자료로 연다
func prepare(dir string, s *state) error {
	all := sha1.New()
	files := map[string][]byte{}
	err := fs.WalkDir(bgapp.Files, ".", func(p string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			return err
		}
		b, err := bgapp.Files.ReadFile(p)
		files[p] = b
		fmt.Fprint(all, p, sum(b))
		return err
	})
	if err != nil {
		return err
	}
	fmt.Fprint(all, sum(host), sum(icon))
	build := hex.EncodeToString(all.Sum(nil))
	_, lost := os.Stat(filepath.Join(dir, "app.html"))
	fresh := s.Build != build || lost != nil
	if fresh {
		for p, b := range files {
			if err := put(dir, p, b); err != nil {
				return err
			}
		}
	}
	n, _ := update(dir)
	if fresh || n > 0 {
		if err := derive(dir); err != nil {
			return err
		}
		s.Build = build
	}
	return nil
}

// derive 는 파일로 여는 화면을 만든다. 파일에서는 fetch가 막히므로 자료를 스크립트로도 써 둔다(host.js)
func derive(dir string) error {
	page, err := os.ReadFile(filepath.Join(dir, "index.html"))
	if err != nil {
		return err
	}
	a, b, ok := bytes.Cut(page, []byte("<head>"))
	if !ok {
		return errors.New("index.html 에 <head> 가 없습니다")
	}
	list, _ := filepath.Glob(filepath.Join(dir, "data", "*.json"))
	for _, p := range list {
		j, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		name := "data/" + filepath.Base(p)
		if err := put(dir, name+".js", fmt.Appendf(nil, "bgData[%q]=%s;", name, j)); err != nil {
			return err
		}
	}
	return errors.Join(put(dir, "host.js", host), put(dir, "icon.png", icon),
		put(dir, "app.html", bytes.Join([][]byte{a, []byte(`<head><script src="host.js"></script>`), b}, nil)))
}

type entry struct{ Path, Type, Sha string }

// update 는 바뀐 파일만 받는다. 하나라도 실패하면 아무것도 바꾸지 않는다
func update(dir string) (int, error) {
	ctx, stop := context.WithTimeout(context.Background(), 12*time.Second)
	defer stop()
	var need []entry
	err := errors.New("목록 없음")
	for _, ref := range refs {
		var b []byte
		quick, stop := context.WithTimeout(ctx, 3*time.Second)
		b, err = get(quick, "/trees/"+url.PathEscape(ref+":pubg_companion")+"?recursive=1", "application/vnd.github+json")
		stop()
		if err == nil {
			need, err = diff(dir, b)
			break
		}
	}
	if err != nil {
		return 0, err
	}
	got, errs := make([][]byte, len(need)), make([]error, len(need))
	var wg sync.WaitGroup
	for i, e := range need {
		wg.Add(1)
		go func() {
			defer wg.Done()
			got[i], errs[i] = get(ctx, "/blobs/"+e.Sha, "application/vnd.github.raw+json")
			if errs[i] == nil && sum(got[i]) != e.Sha {
				errs[i] = errors.New(e.Path + ": 받은 내용이 다름")
			}
		}()
	}
	wg.Wait()
	if err := errors.Join(errs...); err != nil {
		return 0, err
	}
	for i, e := range need {
		if err := put(dir, e.Path, got[i]); err != nil {
			return i, err
		}
	}
	return len(need), nil
}

// diff 는 깃허브 목록에서 내 컴퓨터와 다른 파일만 고른다
func diff(dir string, list []byte) (need []entry, err error) {
	var t struct{ Tree []entry }
	if err = json.Unmarshal(list, &t); err != nil {
		return nil, err
	}
	seen := 0
	for _, e := range t.Tree {
		if e.Type != "blob" || !ours.MatchString(e.Path) {
			continue
		}
		if e.Path == "index.html" || strings.HasPrefix(e.Path, "data/") {
			seen++
		}
		if b, err := os.ReadFile(filepath.Join(dir, filepath.FromSlash(e.Path))); err != nil || sum(b) != e.Sha {
			need = append(need, e)
		}
	}
	if seen < 9 { // 화면 하나, 맵 7개, 공통 자료 하나
		return nil, errors.New("목록이 온전하지 않음")
	}
	return need, nil
}

func get(ctx context.Context, path, accept string) ([]byte, error) {
	q, err := http.NewRequestWithContext(ctx, "GET", git+path, nil)
	if err != nil {
		return nil, err
	}
	q.Header.Set("Accept", accept)
	r, err := http.DefaultClient.Do(q)
	if err != nil {
		return nil, err
	}
	defer r.Body.Close()
	if r.StatusCode != 200 {
		return nil, errors.New(r.Status)
	}
	return io.ReadAll(io.LimitReader(r.Body, 30<<20))
}

// page 는 브라우저에 넘길 주소다. 윈도우 사용자 이름이 한글이어도 열린다
func page(dir string) string {
	p := filepath.ToSlash(filepath.Join(dir, "app.html"))
	return (&url.URL{Scheme: "file", Path: "/" + strings.TrimPrefix(p, "/"), Fragment: "game"}).String()
}
