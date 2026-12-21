package agents

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"strconv"
	"strings"
)

// A small JSON editor that changes a file by splicing its text: palaia's
// entries are inserted and removed as text, and everything else in the file
// (the person's entries, their order, their formatting) stays byte for byte.
// Inserting an entry and removing it again gives back the original text.

// jnode is one JSON value with its place in the text.
type jnode struct {
	kind       byte // '{', '[', '"', '0' (number), 'l' (true, false, null)
	start, end int  // the value's text is text[start:end]
	str        string
	keys       []jkey   // objects: the member names, in order
	vals       []*jnode // object member values or array elements, in order
}

type jkey struct {
	name  string
	start int // offset of the key's opening quote
}

var errNotJSON = errors.New("not valid JSON")

// parseJSON parses text, which must be one JSON value (an object for every
// config palaia edits). It refuses anything encoding/json would refuse.
func parseJSON(text string) (*jnode, error) {
	if !json.Valid([]byte(text)) {
		return nil, errNotJSON
	}
	p := &jparser{s: text}
	p.ws()
	n, err := p.value()
	if err != nil {
		return nil, err
	}
	return n, nil
}

type jparser struct {
	s string
	i int
}

func (p *jparser) ws() {
	for p.i < len(p.s) {
		switch p.s[p.i] {
		case ' ', '\t', '\n', '\r':
			p.i++
		default:
			return
		}
	}
}

func (p *jparser) value() (*jnode, error) {
	if p.i >= len(p.s) {
		return nil, errNotJSON
	}
	start := p.i
	switch c := p.s[p.i]; {
	case c == '{':
		n := &jnode{kind: '{', start: start}
		p.i++
		p.ws()
		if p.i < len(p.s) && p.s[p.i] == '}' {
			p.i++
			n.end = p.i
			return n, nil
		}
		for {
			p.ws()
			kstart := p.i
			k, err := p.value()
			if err != nil || k.kind != '"' {
				return nil, errNotJSON
			}
			p.ws()
			if p.i >= len(p.s) || p.s[p.i] != ':' {
				return nil, errNotJSON
			}
			p.i++
			p.ws()
			v, err := p.value()
			if err != nil {
				return nil, err
			}
			n.keys = append(n.keys, jkey{name: k.str, start: kstart})
			n.vals = append(n.vals, v)
			p.ws()
			if p.i >= len(p.s) {
				return nil, errNotJSON
			}
			if p.s[p.i] == ',' {
				p.i++
				continue
			}
			if p.s[p.i] == '}' {
				p.i++
				n.end = p.i
				return n, nil
			}
			return nil, errNotJSON
		}
	case c == '[':
		n := &jnode{kind: '[', start: start}
		p.i++
		p.ws()
		if p.i < len(p.s) && p.s[p.i] == ']' {
			p.i++
			n.end = p.i
			return n, nil
		}
		for {
			p.ws()
			v, err := p.value()
			if err != nil {
				return nil, err
			}
			n.vals = append(n.vals, v)
			p.ws()
			if p.i >= len(p.s) {
				return nil, errNotJSON
			}
			if p.s[p.i] == ',' {
				p.i++
				continue
			}
			if p.s[p.i] == ']' {
				p.i++
				n.end = p.i
				return n, nil
			}
			return nil, errNotJSON
		}
	case c == '"':
		p.i++
		for p.i < len(p.s) && p.s[p.i] != '"' {
			if p.s[p.i] == '\\' {
				p.i++
			}
			p.i++
		}
		if p.i >= len(p.s) {
			return nil, errNotJSON
		}
		p.i++
		n := &jnode{kind: '"', start: start, end: p.i}
		if err := json.Unmarshal([]byte(p.s[start:p.i]), &n.str); err != nil {
			return nil, errNotJSON
		}
		return n, nil
	case c == '-' || (c >= '0' && c <= '9'):
		for p.i < len(p.s) && strings.IndexByte("+-0123456789.eE", p.s[p.i]) >= 0 {
			p.i++
		}
		return &jnode{kind: '0', start: start, end: p.i}, nil
	default:
		for _, lit := range []string{"true", "false", "null"} {
			if strings.HasPrefix(p.s[p.i:], lit) {
				p.i += len(lit)
				return &jnode{kind: 'l', start: start, end: p.i}, nil
			}
		}
		return nil, errNotJSON
	}
}

// member returns the value of the last member named key (JSON readers keep
// the last of duplicate names), and its index.
func (n *jnode) member(key string) (*jnode, int) {
	if n == nil || n.kind != '{' {
		return nil, -1
	}
	for i := len(n.keys) - 1; i >= 0; i-- {
		if n.keys[i].name == key {
			return n.vals[i], i
		}
	}
	return nil, -1
}

// childStart is where child i's text starts (an object member starts at its
// key).
func (n *jnode) childStart(i int) int {
	if n.kind == '{' {
		return n.keys[i].start
	}
	return n.vals[i].start
}

// lineIndent is the whitespace that starts the line the offset is on.
func lineIndent(text string, off int) string {
	ls := strings.LastIndexByte(text[:off], '\n') + 1
	i := ls
	for i < len(text) && (text[i] == ' ' || text[i] == '\t') {
		i++
	}
	return text[ls:i]
}

// ownLine reports whether the text between the start of off's line and off
// is only whitespace.
func ownLine(text string, off int) bool {
	ls := strings.LastIndexByte(text[:off], '\n') + 1
	return strings.TrimLeft(text[ls:off], " \t") == ""
}

// indentUnit guesses the file's indentation step from its root object: the
// indentation of its first member when that is on its own line, else two
// spaces.
func indentUnit(text string, root *jnode) string {
	if root != nil && len(root.vals) > 0 {
		off := root.childStart(0)
		if ownLine(text, off) {
			if in := lineIndent(text, off); in != "" {
				return in
			}
		}
	}
	return "  "
}

// insertChild adds a new last child to the container n: rendered is the
// child's text (for an object: `"key": value`), written for the
// indentation childIndent. It returns the new text.
func insertChild(text string, n *jnode, render func(childIndent string) string, unit, eol string) string {
	if len(n.vals) == 0 {
		outer := lineIndent(text, n.start)
		child := outer + unit
		return text[:n.start+1] + eol + child + render(child) + eol + outer + text[n.end-1:]
	}
	last := n.vals[len(n.vals)-1]
	first := n.childStart(0)
	if ownLine(text, first) {
		child := lineIndent(text, first)
		return text[:last.end] + "," + eol + child + render(child) + text[last.end:]
	}
	child := lineIndent(text, n.start) + unit
	return text[:last.end] + ", " + render(child) + text[last.end:]
}

// removeChild removes child i of the container n with its separating comma.
// The last child goes with the comma before it, so that removing what
// insertChild added gives back the text it had.
func removeChild(text string, n *jnode, i int) string {
	switch {
	case len(n.vals) == 1:
		return text[:n.start+1] + text[n.end-1:]
	case i == len(n.vals)-1:
		return text[:n.vals[i-1].end] + text[n.vals[i].end:]
	default:
		return text[:n.childStart(i)] + text[n.childStart(i+1):]
	}
}

// canonical is a value's text in a fixed form (sorted keys, no spaces), so
// two writings of the same value compare equal.
func canonical(raw string) string {
	var v any
	d := json.NewDecoder(strings.NewReader(raw))
	d.UseNumber()
	if err := d.Decode(&v); err != nil {
		return raw
	}
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(v)
	return strings.TrimRight(b.String(), "\n")
}

// ordered JSON values palaia writes: kv lists keep their order.
type kv struct {
	k string
	v any
}

type object []kv

// renderJSON writes v at the indentation indent with the step unit.
func renderJSON(v any, indent, unit, eol string) string {
	var b strings.Builder
	writeJSON(&b, v, indent, unit, eol)
	return b.String()
}

func quote(s string) string {
	var b bytes.Buffer
	enc := json.NewEncoder(&b)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(s)
	return strings.TrimRight(b.String(), "\n")
}

func writeJSON(b *strings.Builder, v any, indent, unit, eol string) {
	switch x := v.(type) {
	case object:
		if len(x) == 0 {
			b.WriteString("{}")
			return
		}
		b.WriteString("{" + eol)
		for i, m := range x {
			b.WriteString(indent + unit + quote(m.k) + ": ")
			writeJSON(b, m.v, indent+unit, unit, eol)
			if i < len(x)-1 {
				b.WriteString(",")
			}
			b.WriteString(eol)
		}
		b.WriteString(indent + "}")
	case []any:
		if len(x) == 0 {
			b.WriteString("[]")
			return
		}
		b.WriteString("[" + eol)
		for i, e := range x {
			b.WriteString(indent + unit)
			writeJSON(b, e, indent+unit, unit, eol)
			if i < len(x)-1 {
				b.WriteString(",")
			}
			b.WriteString(eol)
		}
		b.WriteString(indent + "]")
	case string:
		b.WriteString(quote(x))
	case int:
		b.WriteString(strconv.Itoa(x))
	case bool:
		b.WriteString(strconv.FormatBool(x))
	default:
		panic(fmt.Sprintf("renderJSON: %T", v))
	}
}

// sortedCopy returns s sorted, leaving s as it is.
func sortedCopy(s []string) []string {
	out := append([]string(nil), s...)
	sort.Strings(out)
	return out
}
