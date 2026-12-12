// Command goclient does a GET with net/http; argv[1] is the URL.
package main

import (
	"fmt"
	"io"
	"net/http"
	"os"
)

func main() {
	fmt.Println("ENV HF_KEY=" + os.Getenv("HF_KEY"))
	req, _ := http.NewRequest("GET", os.Args[1], nil)
	req.Header.Set("Authorization", "Key "+os.Getenv("HF_KEY"))
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		fmt.Println("ERROR " + err.Error())
		os.Exit(3)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(resp.Body)
	fmt.Printf("STATUS %d\nANSWER %s\n", resp.StatusCode, body)
	if err != nil {
		fmt.Println("ERROR reading the answer: " + err.Error())
		os.Exit(4)
	}
}
