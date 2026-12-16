// Запуск: go run .
package main

import (
	"compress/gzip"
	"log"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

var compressible = map[string]bool{
	".html": true,
	".css":  true,
	".js":   true,
	".svg":  true,
	".json": true,
}

func acceptsGzip(r *http.Request) bool {
	for _, part := range strings.Split(r.Header.Get("Accept-Encoding"), ",") {
		if strings.EqualFold(strings.TrimSpace(strings.SplitN(part, ";", 2)[0]), "gzip") {
			return true
		}
	}
	return false
}

func main() {
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		cleanPath := filepath.Clean("/" + r.URL.Path)
		if strings.Contains(cleanPath, "..") {
			http.NotFound(w, r)
			return
		}

		name := strings.TrimPrefix(cleanPath, "/")
		if name == "" {
			name = "index.html"
		}
		path := filepath.Join("public", filepath.FromSlash(name))

		data, err := os.ReadFile(path)
		if err != nil {
			if os.IsNotExist(err) {
				http.NotFound(w, r)
				return
			}
			http.Error(w, "internal server error", http.StatusInternalServerError)
			return
		}

		if info, err := os.Stat(path); err != nil || info.IsDir() {
			http.NotFound(w, r)
			return
		}

		ext := strings.ToLower(filepath.Ext(path))
		if ext == ".html" {
			w.Header().Set("Cache-Control", "no-cache")
		} else {
			w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
		}
		w.Header().Set("Vary", "Accept-Encoding")

		contentType := mime.TypeByExtension(ext)
		if contentType == "" {
			contentType = http.DetectContentType(data)
		}
		w.Header().Set("Content-Type", contentType)

		if compressible[ext] && acceptsGzip(r) {
			w.Header().Set("Content-Encoding", "gzip")
			w.Header().Del("Content-Length")
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			gz := gzip.NewWriter(w)
			if _, err := gz.Write(data); err != nil {
				_ = gz.Close()
				return
			}
			if err := gz.Close(); err != nil {
				return
			}
			return
		}

		if r.Method == http.MethodHead {
			w.Header().Set("Content-Length", stringSize(len(data)))
			w.WriteHeader(http.StatusOK)
			return
		}
		w.Header().Set("Content-Length", stringSize(len(data)))
		_, _ = w.Write(data)
	})

	log.Println("сайт: http://localhost:3000")
	log.Fatal(http.ListenAndServe(":3000", handler))
}

func stringSize(n int) string {
	return strconv.Itoa(n)
}
