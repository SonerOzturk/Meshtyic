package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

func main() {
	executable, err := os.Executable()
	if err != nil {
		os.Exit(1)
	}
	script := filepath.Join(filepath.Dir(executable), "..", "Resources", "launch.sh")
	if err := syscall.Exec("/bin/bash", []string{"bash", script}, os.Environ()); err != nil {
		_ = exec.Command("/usr/bin/osascript", "-e", `display alert "Meshtyic açılamadı" message "Başlatma dosyası çalıştırılamadı."`).Run()
		os.Exit(1)
	}
}
