// test785 : kformat detect
package main

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// go mod init example.com
// go mod tidy
// go build -ldflags="-s -w" -trimpath detect.go

// get abspath
func Abs(path string) string {
	path, _ = filepath.Abs(path)
	path = strings.Replace(path, "\\", "/", -1)
	file, _ := os.Open(path)
	defer file.Close()
	fileinfo, _ := file.Stat()
	if fileinfo.IsDir() {
		if path[len(path)-1] != '/' {
			path = path + "/"
		}
	}
	return path
}

// list dir
func Listdir(path string) []string {
	names := make([]string, 0)
	dir, _ := os.Open(path)
	defer dir.Close()
	fileinfos, _ := dir.Readdir(-1)
	for _, fileinfo := range fileinfos {
		if fileinfo.IsDir() {
			names = append(names, fileinfo.Name()+"/")
		} else {
			names = append(names, fileinfo.Name())
		}
	}
	return names
}

// get extension
func Getext(path string) string {
	return strings.ToLower(filepath.Ext(path))
}

// check if file is kformat
func Check(path string) string {
	f, _ := os.Open(path)
	defer f.Close()
	clear(frontbuf[:])
	f.Read(frontbuf[:])

	// G1ENC G2ENC G4ENC G4KV4
	if bytes.Equal(frontbuf[0:4], []byte(".kos")) {
		return "G1ENC"
	}
	if bytes.Equal(frontbuf[0:4], []byte("kos2")) {
		return "G1ENC"
	}
	if bytes.Equal(frontbuf[0:4], []byte("OTE1")) {
		return "G4ENC"
	}
	if bytes.Equal(frontbuf[0:4], []byte("KV4H")) {
		return "G4KV4"
	}

	// G3KZIP G3KAES G4KAES G5KSC G7YAS
	f.Seek(0, 0)
	clear(midbuf[:])
	n, _ := f.Read(midbuf[:])
	for i := 0; i <= n-128; i = i + 128 {
		if bytes.Equal(midbuf[i:i+4], []byte("KTS2")) {
			return "G3KZIP"
		}
		if bytes.Equal(midbuf[i:i+4], []byte("KES3")) {
			return "G3KAES"
		}
		if bytes.Equal(midbuf[i:i+5], []byte("KAES4")) {
			return "G4KAES"
		}
		if bytes.Equal(midbuf[i:i+4], []byte("KSC5")) {
			return "G5KSC"
		}
		if bytes.Equal(midbuf[i:i+4], []byte("YAS2")) {
			return "G7YAS"
		}
	}
	return ""
}

func run(path string) {
	tgtExt := []string{".k", ".kv4", ".kv5", ".png", ".jpg", ".jpeg", ".webp", ".avif"}
	fmt.Println("checking " + path)
	names := Listdir(path)
	reserve := make([]string, 0)
	for _, name := range names {
		if name[len(name)-1] == '/' {
			reserve = append(reserve, name)
		} else {
			ext := Getext(name)
			flag := false
			for _, tgt := range tgtExt {
				if ext == tgt {
					flag = true
					break
				}
			}
			if flag {
				res := Check(path + name)
				if res != "" {
					fmt.Printf("    [%s, %d]: %s\n", res, count, path+name)
					count = count + 1
				}
			}
		}
	}
	for _, name := range reserve {
		run(path + name)
	}
}

var count int = 0
var frontbuf [16]byte
var midbuf [8388608]byte

func main() {
	if len(os.Args) < 2 {
		fmt.Println("Usage: detect [dirpath]\nRange: Gen1 - Gen7")
		return
	}
	run(Abs(os.Args[1]))
	fmt.Printf("total: %d\n", count)
}
