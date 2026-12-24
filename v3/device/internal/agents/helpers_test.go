package agents

import (
	"bytes"
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/byte5ai/palaia/v3/device/e2e/fakehub"
	"github.com/byte5ai/palaia/v3/device/internal/hub"
	"github.com/byte5ai/palaia/v3/device/internal/state"
)

// world is one computer in a test: a home folder of its own (never the real
// one), the apps' config folders in it, and a fake hub this device is
// signed in to.
type world struct {
	t       *testing.T
	home    string
	cfg     string
	claude  string
	codex   string
	gemini  string
	program string
	h       *fakehub.Hub
	c       *hub.Client
	device  string // this device's id at the hub it is signed in to
	now     time.Time
	offline bool // Connect fails as without a sign-in
	// afterRead, when set, runs once right after the program's first read
	// of the sign-in (Identity or Connect): a second session that signs in
	// elsewhere while a command runs.
	afterRead func()
	// answered, when set, runs once after the hub answered a briefing and
	// before the program has the answer: what another session does meanwhile.
	answered func()
}

// slowHub is the hub client of a session, whose briefings take as long as
// w.answered does.
type slowHub struct {
	Hub
	w *world
}

func (s slowHub) AgentsBriefing(ctx context.Context, req *hub.AgentsBriefingRequest) (*hub.AgentsBriefing, error) {
	b, err := s.Hub.AgentsBriefing(ctx, req)
	if f := s.w.answered; f != nil {
		s.w.answered = nil
		f()
	}
	return b, err
}

// readDone is called by every read of the sign-in; it runs afterRead once.
func (w *world) readDone() {
	if f := w.afterRead; f != nil {
		w.afterRead = nil
		f()
	}
}

func newWorld(t *testing.T) *world {
	t.Helper()
	home := t.TempDir()
	w := &world{t: t, home: home, cfg: filepath.Join(home, "cfg"),
		claude: filepath.Join(home, ".claude"), codex: filepath.Join(home, ".codex"), gemini: filepath.Join(home, ".gemini"),
		program: filepath.Join(home, "bin", "palaia"), now: time.Date(2026, 12, 21, 19, 0, 0, 0, time.UTC)}
	t.Setenv("HOME", home)
	t.Setenv("USERPROFILE", home)
	t.Setenv(state.DirEnv, w.cfg)
	t.Setenv("CLAUDE_CONFIG_DIR", w.claude)
	t.Setenv("CODEX_HOME", w.codex)
	t.Setenv("PATH", filepath.Join(home, "no-programs")) // never a real claude, codex or gemini
	w.h = fakehub.New()
	t.Cleanup(w.h.Close)
	c, err := hub.New(w.h.URL(), "")
	if err != nil {
		t.Fatal(err)
	}
	a, err := c.Authorize(context.Background(), "laptop", "test")
	if err != nil {
		t.Fatal(err)
	}
	w.h.Approve(a.UserCode)
	tok, err := c.PollToken(context.Background(), a.DeviceCode)
	if err != nil {
		t.Fatal(err)
	}
	w.c, _ = hub.New(w.h.URL(), tok.DeviceKey)
	w.device = tok.Device.ID
	return w
}

// signInTo signs this computer out of its hub and in to a new fake hub, as
// `palaia signout` and `palaia signin --hub …` would.
func (w *world) signInTo() *fakehub.Hub {
	w.t.Helper()
	h := fakehub.New()
	w.t.Cleanup(h.Close)
	c, err := hub.New(h.URL(), "")
	if err != nil {
		w.t.Fatal(err)
	}
	a, err := c.Authorize(context.Background(), "laptop", "test")
	if err != nil {
		w.t.Fatal(err)
	}
	h.Approve(a.UserCode)
	tok, err := c.PollToken(context.Background(), a.DeviceCode)
	if err != nil {
		w.t.Fatal(err)
	}
	w.h = h
	w.c, _ = hub.New(h.URL(), tok.DeviceKey)
	w.device = tok.Device.ID
	return h
}

// run runs `palaia agents ARGS` with stdin typed as answers.
func (w *world) run(stdin string, args ...string) (code int, stdout, stderr string) {
	w.t.Helper()
	var out, errb bytes.Buffer
	env := &Env{Stdin: strings.NewReader(stdin), Stdout: &out, Stderr: &errb, Interactive: stdin != "",
		Program: w.program, Now: func() time.Time { return w.now },
		Connect: func() (*Session, error) {
			defer w.readDone()
			if w.offline {
				return nil, ErrNotSignedIn
			}
			return &Session{Hub: slowHub{w.c, w}, HubURL: w.c.Base, Device: w.device}, nil
		},
		Identity: w.identity}
	code = Main(context.Background(), args, env)
	return code, out.String(), errb.String()
}

// identity is this device's sign-in, as Env.Identity gives it.
func (w *world) identity() (string, string, error) {
	defer w.readDone()
	if w.offline {
		return "", "", ErrNotSignedIn
	}
	return w.c.Base, w.device, nil
}

// must runs and fails the test unless the command succeeds.
func (w *world) must(stdin string, args ...string) string {
	w.t.Helper()
	code, out, errs := w.run(stdin, args...)
	if code != 0 {
		w.t.Fatalf("palaia agents %s: exit %d\nstdout:\n%s\nstderr:\n%s", strings.Join(args, " "), code, out, errs)
	}
	return out + errs
}

func (w *world) local() *Local {
	w.t.Helper()
	l, err := loadLocal()
	if err != nil {
		w.t.Fatal(err)
	}
	return l
}

func write(t *testing.T, path, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}

func read(t *testing.T, path string) string {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(raw)
}

func gone(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		t.Errorf("%s still exists (%v)", path, err)
	}
}

// makeRepo creates a git repo folder with an origin remote, without git.
func makeRepo(t *testing.T, dir, remote string) string {
	t.Helper()
	write(t, filepath.Join(dir, ".git", "HEAD"), "ref: refs/heads/main\n")
	write(t, filepath.Join(dir, ".git", "info", "exclude"), "# git ls-files --others --exclude-from=.git/info/exclude\n")
	write(t, filepath.Join(dir, ".git", "config"), "[core]\n\trepositoryformatversion = 0\n[remote \"origin\"]\n\turl = "+remote+"\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n")
	return dir
}
