package controller

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/mhsanaei/3x-ui/v3/internal/web/session"
)

const dravenHelper = "/usr/local/lib/draven-ui/host.py"
const dravenDir = "/etc/x-ui/draven"

var dravenMu sync.Mutex

func registerDravenRoutes(g *gin.RouterGroup) {
	// These endpoints change the host, never expose them to bearer, node or MCP clients.
	g.Use(func(c *gin.Context) {
		if !session.IsLogin(c) || c.GetBool("api_authed") {
			c.AbortWithStatus(http.StatusForbidden)
			return
		}
		c.Next()
	})
	g.GET("/status", dravenStatus)
	g.POST("/job", dravenStartJob)
}

func dravenStatus(c *gin.Context) {
	c.Header("Cache-Control", "no-store")
	if runtime.GOOS != "linux" {
		jsonObj(c, gin.H{"managed": false}, nil)
		return
	}
	ctx, cancel := context.WithTimeout(c.Request.Context(), 8*time.Second)
	defer cancel()
	b, err := exec.CommandContext(ctx, "/usr/bin/python3", dravenHelper, "status").Output()
	if err != nil {
		jsonObj(c, gin.H{"managed": false}, nil)
		return
	}
	var result map[string]any
	if json.Unmarshal(b, &result) != nil {
		jsonObj(c, nil, errors.New("Host status is not available"))
		return
	}
	jsonObj(c, result, nil)
}

type dravenJob struct {
	Action string `json:"action"`
	Domain string `json:"domain"`
	Email  string `json:"email"`
	Token  string `json:"token"`
	Zone   string `json:"zone"`
	IPv4   string `json:"ipv4"`
}

func dravenStartJob(c *gin.Context) {
	c.Header("Cache-Control", "no-store")
	if runtime.GOOS != "linux" {
		jsonObj(c, nil, errors.New("Linux managed installation required"))
		return
	}
	c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 8192)
	decoder := json.NewDecoder(c.Request.Body)
	decoder.DisallowUnknownFields()
	var job dravenJob
	if err := decoder.Decode(&job); err != nil || decoder.Decode(new(any)) != io.EOF {
		jsonObj(c, nil, errors.New("Invalid request"))
		return
	}
	switch job.Action {
	case "domain", "firewall", "backup", "update":
	default:
		jsonObj(c, nil, errors.New("Unknown operation"))
		return
	}
	if _, err := os.Stat(dravenHelper); err != nil {
		jsonObj(c, nil, errors.New("Managed installer required"))
		return
	}
	dravenMu.Lock()
	defer dravenMu.Unlock()
	// Exclusive creation prevents overlapping requests. The systemd job removes the request.
	path := filepath.Join(dravenDir, "request.json")
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		jsonObj(c, nil, errors.New("Another host operation is queued, or managed installation is unavailable"))
		return
	}
	if err = json.NewEncoder(f).Encode(job); err != nil {
		f.Close()
		os.Remove(path)
		jsonObj(c, nil, errors.New("Unable to queue request"))
		return
	}
	if err = f.Close(); err != nil {
		os.Remove(path)
		jsonObj(c, nil, errors.New("Unable to save request"))
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err = exec.CommandContext(ctx, "/usr/bin/systemd-run", "--unit=draven-host-job", "--collect", "/usr/bin/python3", dravenHelper, "job").Run(); err != nil {
		os.Remove(path)
		jsonObj(c, nil, errors.New("Host job could not start; check systemd and installer configuration"))
		return
	}
	jsonObj(c, gin.H{"queued": true}, nil)
}
