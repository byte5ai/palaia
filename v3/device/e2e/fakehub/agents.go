package fakehub

import (
	"encoding/json"
	"io"
	"net/http"
	"strconv"
	"strings"
)

// The agent-rules endpoints (SPEC-710, device contract), with simple
// in-memory behaviour: tests set what the hub answers and read what it was
// sent.

// AgentsProject is a palaia project as the hub names it.
type AgentsProject struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

// AgentsBriefingRequest is what a device sent to /agents/briefing.
type AgentsBriefingRequest struct {
	App     string   `json:"app"`
	Cwd     string   `json:"cwd"`
	Remotes []string `json:"remotes"`
}

// AgentsSlotRequest names one of the device's slots. IncludeText nil is a
// request without the field, which the hub reads as true.
type AgentsSlotRequest struct {
	Slot         string   `json:"slot"`
	Apps         []string `json:"apps"`
	IncludeRules bool     `json:"include_rules"`
	IncludeText  *bool    `json:"include_text"`
}

// AgentsRepoRequest is one registered repo in a sync request.
type AgentsRepoRequest struct {
	Repo    string              `json:"repo"`
	Path    string              `json:"path"`
	Remotes []string            `json:"remotes"`
	Slots   []AgentsSlotRequest `json:"slots"`
}

// AgentsApp is one app's mode in a sync request or report.
type AgentsApp struct {
	App   string `json:"app"`
	Mode  string `json:"mode"`
	Files bool   `json:"files"`
}

// AgentsSyncRequest is what a device sent to /agents/sync.
type AgentsSyncRequest struct {
	Revision  *int64              `json:"revision"`
	Apps      []AgentsApp         `json:"apps"`
	UserSlots []AgentsSlotRequest `json:"user_slots"`
	Repos     []AgentsRepoRequest `json:"repos"`
}

// AgentsHook is one of the owner's hooks.
type AgentsHook struct {
	ID       string   `json:"id"`
	Name     string   `json:"name"`
	Event    string   `json:"event"`
	Matcher  string   `json:"matcher"`
	Command  string   `json:"command"`
	TimeoutS int      `json:"timeout_s"`
	Apps     []string `json:"apps"`
	Version  int      `json:"version"`
	SHA      string   `json:"sha"`
}

// AgentsReport is what a device sent to /agents/report.
type AgentsReport struct {
	Revision int64       `json:"revision"`
	Apps     []AgentsApp `json:"apps"`
	Files    []struct {
		Slot   string   `json:"slot"`
		Level  string   `json:"level"`
		Apps   []string `json:"apps"`
		Repo   string   `json:"repo"`
		Path   string   `json:"path"`
		State  string   `json:"state"`
		Detail string   `json:"detail"`
	} `json:"files"`
	Hooks []struct {
		ID              string `json:"id"`
		App             string `json:"app"`
		ApprovedVersion *int   `json:"approved_version"`
		PendingVersion  *int   `json:"pending_version"`
		State           string `json:"state"`
		Detail          string `json:"detail"`
	} `json:"hooks"`
}

// Agents is what the fake hub answers on the agent-rules endpoints.
type Agents struct {
	Revision int64
	Stopped  bool
	// UserContent is the agent text per user-level slot, sent when the
	// slot asks for the text; UserRules is the rules part per slot, sent
	// when it asks for the rules. A slot with neither gets null (palaia has
	// nothing for it).
	UserContent map[string]string
	UserRules   map[string]string
	// Projects maps a normalised remote to its project; ProjectContent and
	// ProjectRules are the text and the rules per project id and slot.
	Projects map[string]AgentsProject
	// Folders maps a folder to its project, for a request whose remotes
	// name none (the longest folder above the working folder wins).
	Folders        map[string]AgentsProject
	ProjectContent map[string]map[string]string
	ProjectRules   map[string]map[string]string
	Hooks          []AgentsHook
	// Briefing is the briefing text per app; BriefingProject, when set, is
	// added for a request whose remotes name a project.
	Briefing        map[string]string
	BriefingProject map[string]string // project id → text added
	// Down makes the three endpoints answer 503 (the hub is unreachable for
	// the device's purposes).
	Down bool

	briefings []AgentsBriefingRequest
	syncs     []AgentsSyncRequest
	reports   []AgentsReport
}

func (h *Hub) agentsState() *Agents {
	if h.agents == nil {
		h.agents = &Agents{UserContent: map[string]string{}, UserRules: map[string]string{}, Projects: map[string]AgentsProject{},
			ProjectContent: map[string]map[string]string{}, ProjectRules: map[string]map[string]string{},
			Briefing: map[string]string{}, BriefingProject: map[string]string{}}
	}
	return h.agents
}

// SetAgents changes what the hub answers, under its lock.
func (h *Hub) SetAgents(f func(a *Agents)) {
	h.mu.Lock()
	defer h.mu.Unlock()
	f(h.agentsState())
}

// AgentsBriefings returns the briefing requests received so far.
func (h *Hub) AgentsBriefings() []AgentsBriefingRequest {
	h.mu.Lock()
	defer h.mu.Unlock()
	return append([]AgentsBriefingRequest(nil), h.agentsState().briefings...)
}

// AgentsSyncs returns the sync requests received so far.
func (h *Hub) AgentsSyncs() []AgentsSyncRequest {
	h.mu.Lock()
	defer h.mu.Unlock()
	return append([]AgentsSyncRequest(nil), h.agentsState().syncs...)
}

// AgentsReports returns the reports received so far.
func (h *Hub) AgentsReports() []AgentsReport {
	h.mu.Lock()
	defer h.mu.Unlock()
	return append([]AgentsReport(nil), h.agentsState().reports...)
}

func (a *Agents) project(remotes []string, cwd string) *AgentsProject {
	for _, r := range remotes {
		if p, ok := a.Projects[r]; ok {
			return &p
		}
	}
	best := ""
	for folder := range a.Folders {
		if (cwd == folder || strings.HasPrefix(cwd, folder+"/")) && len(folder) > len(best) {
			best = folder
		}
	}
	if best != "" {
		p := a.Folders[best]
		return &p
	}
	return nil
}

func (h *Hub) agentsGate(w http.ResponseWriter, r *http.Request, in any) bool {
	if _, ok := h.device(r); !ok {
		refuse(w, 401, "unauthenticated", "Unknown device key.")
		return false
	}
	h.mu.Lock()
	down := h.agentsState().Down
	h.mu.Unlock()
	if down {
		writeJSON(w, 503, map[string]string{"error": "unavailable", "message": "The hub is down."})
		return false
	}
	raw, err := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	if err == nil {
		err = json.Unmarshal(raw, in)
	}
	if err != nil {
		writeJSON(w, 400, map[string]string{"error": "bad_request", "message": err.Error()})
		return false
	}
	// The hub's request models take a list, never null, for these fields
	// (a Go nil slice is sent as null): refuse it as the hub does.
	var tree any
	_ = json.Unmarshal(raw, &tree)
	if path := nullList(tree, ""); path != "" {
		writeJSON(w, 422, map[string]string{"error": "validation_error", "message": path + " must be a list, not null"})
		return false
	}
	w.Header().Set("Cache-Control", "no-store")
	return true
}

func (h *Hub) agentsBriefing(w http.ResponseWriter, r *http.Request) {
	var in AgentsBriefingRequest
	if !h.agentsGate(w, r, &in) {
		return
	}
	h.mu.Lock()
	a := h.agentsState()
	a.briefings = append(a.briefings, in)
	text := a.Briefing[in.App]
	p := a.project(in.Remotes, in.Cwd)
	if p != nil && a.BriefingProject[p.ID] != "" {
		text += a.BriefingProject[p.ID]
	}
	rev := a.Revision
	h.mu.Unlock()
	writeJSON(w, 200, map[string]any{"text": text, "chars": len([]rune(text)), "revision": rev, "project": p})
}

func (h *Hub) agentsSync(w http.ResponseWriter, r *http.Request) {
	var in AgentsSyncRequest
	if !h.agentsGate(w, r, &in) {
		return
	}
	h.mu.Lock()
	a := h.agentsState()
	a.syncs = append(a.syncs, in)
	// content is the slot's block as the hub renders it: the agent text
	// when asked for, then the rules when asked for; null when neither.
	content := func(text, rules map[string]string, s AgentsSlotRequest) any {
		var parts []string
		if t, ok := text[s.Slot]; ok && (s.IncludeText == nil || *s.IncludeText) {
			parts = append(parts, t)
		}
		if r, ok := rules[s.Slot]; ok && s.IncludeRules {
			parts = append(parts, r)
		}
		if len(parts) == 0 {
			return nil
		}
		return strings.Join(parts, "\n\n")
	}
	user := []map[string]any{}
	for _, s := range in.UserSlots {
		user = append(user, map[string]any{"slot": s.Slot, "content": content(a.UserContent, a.UserRules, s)})
	}
	repos := []map[string]any{}
	for _, rp := range in.Repos {
		p := a.project(rp.Remotes, rp.Path)
		slots := []map[string]any{}
		for _, s := range rp.Slots {
			var c any
			if p != nil {
				c = content(a.ProjectContent[p.ID], a.ProjectRules[p.ID], s)
			}
			slots = append(slots, map[string]any{"slot": s.Slot, "content": c})
		}
		repos = append(repos, map[string]any{"repo": rp.Repo, "project": p, "slots": slots})
	}
	hooks := append([]AgentsHook{}, a.Hooks...)
	resp := map[string]any{"revision": a.Revision, "stopped": a.Stopped, "user_slots": user, "repos": repos, "hooks": hooks}
	h.mu.Unlock()
	writeJSON(w, 200, resp)
}

func (h *Hub) agentsReport(w http.ResponseWriter, r *http.Request) {
	var in AgentsReport
	if !h.agentsGate(w, r, &in) {
		return
	}
	h.mu.Lock()
	a := h.agentsState()
	a.reports = append(a.reports, in)
	h.mu.Unlock()
	w.WriteHeader(204)
}

// listFields are the fields of the agent requests that are lists.
var listFields = map[string]bool{"apps": true, "user_slots": true, "repos": true, "remotes": true, "slots": true, "files": true, "hooks": true}

// nullList returns the path of the first list field that is null, or "".
func nullList(v any, at string) string {
	switch x := v.(type) {
	case map[string]any:
		for k, val := range x {
			if val == nil && listFields[k] {
				return at + "." + k
			}
			if p := nullList(val, at+"."+k); p != "" {
				return p
			}
		}
	case []any:
		for i, val := range x {
			if p := nullList(val, at+"["+strconv.Itoa(i)+"]"); p != "" {
				return p
			}
		}
	}
	return ""
}
