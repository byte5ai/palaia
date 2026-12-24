package agents

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sort"
	"strings"
)

// hookSpec is one entry palaia writes into an app's hook config.
type hookSpec struct {
	id      string // "briefing" or the hook id
	event   string // the app's own event name
	matcher string
	command string
	timeout int // in the app's unit
}

// hookEditor edits one app's hook config. An entry is palaia's when its
// command starts with the quoted program path followed by " agents hook "
// (Gemini CLI: and its name starts with "palaia-"; Antigravity: and its key
// does). programs holds every path palaia ran from, so entries written by
// an earlier install at another path are still found and replaced.
type hookEditor struct {
	app      string
	programs []string
}

// damagedError says why a hook config is left alone.
type damagedError struct{ why string }

func (e *damagedError) Error() string { return e.why }

func damaged(why string) error { return &damagedError{why} }

func hookCommand(program, rest string) string { return `"` + program + `" agents hook ` + rest }

func (e hookEditor) ownedCommand(cmd string) bool {
	for _, p := range e.programs {
		if p != "" && strings.HasPrefix(cmd, hookCommand(p, "")) {
			return true
		}
	}
	return false
}

func strMember(text string, n *jnode, key string) (string, bool) {
	v, _ := n.member(key)
	if v == nil || v.kind != '"' {
		return "", false
	}
	return v.str, true
}

// ownedHandler: a handler object (Claude Code, Codex, Gemini CLI) that is
// palaia's.
func (e hookEditor) ownedHandler(text string, h *jnode) bool {
	if h.kind != '{' {
		return false
	}
	cmd, ok := strMember(text, h, "command")
	if !ok || !e.ownedCommand(cmd) {
		return false
	}
	if e.app == appGemini {
		name, ok := strMember(text, h, "name")
		return ok && strings.HasPrefix(name, "palaia-")
	}
	return true
}

// containsOwned: anywhere in n a handler whose command is palaia's.
func (e hookEditor) containsOwned(text string, n *jnode) bool {
	if n.kind == '{' {
		if cmd, ok := strMember(text, n, "command"); ok && e.ownedCommand(cmd) {
			return true
		}
	}
	for _, v := range n.vals {
		if e.containsOwned(text, v) {
			return true
		}
	}
	return false
}

func parseRoot(text string) (*jnode, error) {
	root, err := parseJSON(text)
	if err != nil {
		return nil, damaged("it is not valid JSON")
	}
	if root.kind != '{' {
		return nil, damaged("it is not a JSON object")
	}
	return root, nil
}

// onlyKeys reports whether the object n has no member besides allowed.
func onlyKeys(n *jnode, allowed ...string) bool {
	for _, k := range n.keys {
		ok := false
		for _, a := range allowed {
			if k.name == a {
				ok = true
			}
		}
		if !ok {
			return false
		}
	}
	return true
}

// owned lists palaia's entries in text in a fixed form: each with where it
// sits (event and matcher, or Antigravity's key) and its canonical value.
func (e hookEditor) owned(text string) ([]string, error) {
	root, err := parseRoot(text)
	if err != nil {
		return nil, err
	}
	var out []string
	if e.app == appAntigravity {
		for i, k := range root.keys {
			if strings.HasPrefix(k.name, "palaia-") && e.containsOwned(text, root.vals[i]) {
				out = append(out, k.name+"\x00"+canonical(text[root.vals[i].start:root.vals[i].end]))
			}
		}
		return out, nil
	}
	hooks, _ := root.member("hooks")
	if hooks == nil || hooks.kind != '{' {
		return nil, nil
	}
	for ei, ev := range hooks.vals {
		if ev.kind != '[' {
			continue
		}
		for _, g := range ev.vals {
			if g.kind != '{' {
				continue
			}
			matcher, _ := strMember(text, g, "matcher")
			hs, _ := g.member("hooks")
			if hs == nil || hs.kind != '[' {
				continue
			}
			for _, h := range hs.vals {
				if e.ownedHandler(text, h) {
					out = append(out, hooks.keys[ei].name+"\x00"+matcher+"\x00"+canonical(text[h.start:h.end]))
				}
			}
		}
	}
	return out, nil
}

// ownedSHA is the hash of palaia's entries in text; "" when it has none.
// The events are taken in the order of their names, whatever order the file
// has them in (the person's own events may come first); the order of the
// entries within one event counts.
func (e hookEditor) ownedSHA(text string) (string, error) {
	entries, err := e.owned(text)
	if err != nil {
		return "", err
	}
	event := func(entry string) string { ev, _, _ := strings.Cut(entry, "\x00"); return ev }
	sort.SliceStable(entries, func(i, j int) bool { return event(entries[i]) < event(entries[j]) })
	return entriesSHA(entries), nil
}

// fileOrderSHA is ownedSHA as palaia computed it before it ordered the
// events: a hash remembered from then still says that nothing was changed.
func (e hookEditor) fileOrderSHA(text string) string {
	entries, err := e.owned(text)
	if err != nil {
		return ""
	}
	return entriesSHA(entries)
}

func entriesSHA(entries []string) string {
	if len(entries) == 0 {
		return ""
	}
	sum := sha256.Sum256([]byte(strings.Join(entries, "\n")))
	return hex.EncodeToString(sum[:])
}

// strip removes palaia's entries from text. A matcher group or event list
// that held only palaia's entry goes with it; the "hooks" object goes when
// it is then empty and palaia added it (removeHooksKey).
func (e hookEditor) strip(text string, removeHooksKey bool) (string, error) {
	for {
		root, err := parseRoot(text)
		if err != nil {
			return "", err
		}
		next, changed := e.stripOne(text, root)
		if !changed {
			break
		}
		text = next
	}
	if removeHooksKey && e.app != appAntigravity {
		root, err := parseRoot(text)
		if err != nil {
			return "", err
		}
		if hooks, i := root.member("hooks"); hooks != nil && hooks.kind == '{' && len(hooks.vals) == 0 {
			text = removeChild(text, root, i)
		}
	}
	return text, nil
}

func (e hookEditor) stripOne(text string, root *jnode) (string, bool) {
	if e.app == appAntigravity {
		for i, k := range root.keys {
			if strings.HasPrefix(k.name, "palaia-") && e.containsOwned(text, root.vals[i]) {
				return removeChild(text, root, i), true
			}
		}
		return text, false
	}
	hooks, _ := root.member("hooks")
	if hooks == nil || hooks.kind != '{' {
		return text, false
	}
	for ei, ev := range hooks.vals {
		if ev.kind != '[' {
			continue
		}
		for gi, g := range ev.vals {
			if g.kind != '{' {
				continue
			}
			hs, _ := g.member("hooks")
			if hs == nil || hs.kind != '[' {
				continue
			}
			for hi, h := range hs.vals {
				if !e.ownedHandler(text, h) {
					continue
				}
				switch {
				case len(hs.vals) > 1 || !onlyKeys(g, "matcher", "hooks"):
					return removeChild(text, hs, hi), true
				case len(ev.vals) > 1:
					return removeChild(text, ev, gi), true
				default:
					return removeChild(text, hooks, ei), true
				}
			}
		}
	}
	return text, false
}

// handler is one command entry in the app's format.
func (e hookEditor) handler(s hookSpec) object {
	h := object{}
	if e.app == appGemini {
		h = append(h, kv{"name", "palaia-" + s.id})
	}
	return append(h, kv{"type", "command"}, kv{"command", s.command}, kv{"timeout", s.timeout})
}

// add inserts specs at the end of text, in order. addedHooksKey is true when
// it had to add the "hooks" object itself.
func (e hookEditor) add(text string, specs []hookSpec) (out string, addedHooksKey bool, err error) {
	member := func(k string, v any, unit, eol string) func(string) string {
		return func(ci string) string { return quote(k) + ": " + renderJSON(v, ci, unit, eol) }
	}
	elem := func(v any, unit, eol string) func(string) string {
		return func(ci string) string { return renderJSON(v, ci, unit, eol) }
	}
	for _, s := range specs {
		root, err := parseRoot(text)
		if err != nil {
			return "", false, err
		}
		unit, eol := indentUnit(text, root), lineEnding(text)
		if e.app == appAntigravity {
			var list []any
			if s.matcher != "" || s.event == "PreToolUse" || s.event == "PostToolUse" {
				g := object{}
				if s.matcher != "" {
					g = append(g, kv{"matcher", s.matcher})
				}
				list = []any{append(g, kv{"hooks", []any{e.handler(s)}})}
			} else {
				list = []any{e.handler(s)}
			}
			text = insertChild(text, root, member("palaia-"+s.id, object{{s.event, list}}, unit, eol), unit, eol)
			continue
		}
		hooks, _ := root.member("hooks")
		if hooks == nil {
			text = insertChild(text, root, member("hooks", object{}, unit, eol), unit, eol)
			addedHooksKey = true
			if root, err = parseRoot(text); err != nil {
				return "", false, err
			}
			hooks, _ = root.member("hooks")
		}
		if hooks.kind != '{' {
			return "", false, damaged(`its "hooks" is not an object`)
		}
		ev, _ := hooks.member(s.event)
		if ev == nil {
			text = insertChild(text, hooks, member(s.event, []any{}, unit, eol), unit, eol)
			if root, err = parseRoot(text); err != nil {
				return "", false, err
			}
			hooks, _ = root.member("hooks")
			ev, _ = hooks.member(s.event)
		}
		if ev.kind != '[' {
			return "", false, damaged(fmt.Sprintf(`its "hooks.%s" is not a list`, s.event))
		}
		g := object{}
		if s.matcher != "" {
			g = append(g, kv{"matcher", s.matcher})
		}
		g = append(g, kv{"hooks", []any{e.handler(s)}})
		text = insertChild(text, ev, elem(g, unit, eol), unit, eol)
	}
	return text, addedHooksKey, nil
}

// empty reports whether text is an empty JSON object.
func emptyObject(text string) bool {
	root, err := parseJSON(text)
	return err == nil && root.kind == '{' && len(root.vals) == 0
}
