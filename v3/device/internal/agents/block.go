package agents

import (
	"crypto/sha256"
	"encoding/hex"
	"strings"
)

// The marker lines around palaia's block in an agent file (SPEC-710). They
// are found by their prefixes, so a begin line whose explanation changes in
// a later version is still palaia's.
const (
	BeginLine   = "<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->"
	EndLine     = "<!-- palaia:end -->"
	beginPrefix = "<!-- palaia:begin"
	endPrefix   = "<!-- palaia:end"
)

// blockScan is what a file holds as far as palaia's block is concerned.
type blockScan struct {
	found   bool
	damaged bool // markers broken, doubled or in the wrong order
	// start is the offset of the begin line, end the offset just after the
	// end line's line break (or the file's end).
	start, end int
	inner      string // the text between the two marker lines, as it is
	eol        string // the file's line break: "\r\n" or "\n"
}

// lineEnding is the line break a text uses: CRLF when it has one, else LF.
func lineEnding(text string) string {
	if strings.Contains(text, "\r\n") {
		return "\r\n"
	}
	return "\n"
}

// scanBlock finds palaia's block in text.
func scanBlock(text string) blockScan {
	s := blockScan{eol: lineEnding(text)}
	var begins, ends []int // offsets of the lines
	var endsAfter []int    // offsets after those end lines
	off := 0
	for off < len(text) {
		nl := strings.IndexByte(text[off:], '\n')
		next := len(text)
		if nl >= 0 {
			next = off + nl + 1
		}
		line := strings.TrimLeft(text[off:next], " \t")
		switch {
		case strings.HasPrefix(line, beginPrefix):
			begins = append(begins, off)
		case strings.HasPrefix(line, endPrefix):
			ends = append(ends, off)
			endsAfter = append(endsAfter, next)
		}
		off = next
	}
	switch {
	case len(begins) == 0 && len(ends) == 0:
		return s
	case len(begins) != 1 || len(ends) != 1 || ends[0] < begins[0]:
		s.damaged = true
		return s
	}
	s.found = true
	s.start, s.end = begins[0], endsAfter[0]
	innerStart := strings.IndexByte(text[begins[0]:], '\n')
	if innerStart < 0 || begins[0]+innerStart+1 > ends[0] {
		// begin and end on one line cannot happen (they are different
		// lines); a begin line without a break before the end is broken.
		s.found, s.damaged = false, true
		return s
	}
	s.inner = text[begins[0]+innerStart+1 : ends[0]]
	return s
}

// normalize is the form block content is compared and hashed in: LF line
// breaks, no trailing line breaks. Trailing blank lines inside a block are
// therefore no change.
func normalize(content string) string {
	return strings.TrimRight(strings.ReplaceAll(content, "\r\n", "\n"), "\n")
}

// contentSHA is the hash palaia remembers of a block's inner content.
func contentSHA(content string) string {
	sum := sha256.Sum256([]byte(normalize(content)))
	return hex.EncodeToString(sum[:])
}

// hasMarkerLine reports whether content has a line that would read as one
// of palaia's markers; such content is never written (the hub refuses it
// too, this is the device's own check).
func hasMarkerLine(content string) bool {
	for _, line := range strings.Split(content, "\n") {
		line = strings.TrimLeft(line, " \t")
		if strings.HasPrefix(line, beginPrefix) || strings.HasPrefix(line, endPrefix) {
			return true
		}
	}
	return false
}

// renderBlock is the block for content, with the file's line breaks and a
// final line break.
func renderBlock(content, eol string) string {
	body := normalize(content)
	var b strings.Builder
	b.WriteString(BeginLine + eol)
	if body != "" {
		b.WriteString(strings.ReplaceAll(body, "\n", eol))
		b.WriteString(eol)
	}
	b.WriteString(EndLine + eol)
	return b.String()
}

// appendBlock adds a new block at the end of text, after one blank line, and
// returns the new text and the separator it put before the block, so that
// removing the block later gives back the text byte for byte.
func appendBlock(text, content string) (string, string) {
	eol := lineEnding(text)
	sep := ""
	if text != "" {
		if !strings.HasSuffix(text, "\n") {
			sep = eol
		}
		sep += eol
	}
	return text + sep + renderBlock(content, eol), sep
}

// replaceBlock puts content in place of the block s found in text.
func replaceBlock(text string, s blockScan, content string) string {
	return text[:s.start] + renderBlock(content, s.eol) + text[s.end:]
}

// cutBlock removes the block s found in text, and before it the separator
// palaia put there when it added the block (sep; unknown: one blank line).
// Text the person wrote after the block keeps starting on its own line.
func cutBlock(text string, s blockScan, sep string, sepKnown bool) string {
	before, after := text[:s.start], text[s.end:]
	switch {
	case sepKnown && strings.HasSuffix(before, sep):
		before = before[:len(before)-len(sep)]
	case !sepKnown:
		if strings.HasSuffix(before, s.eol+s.eol) {
			before = before[:len(before)-len(s.eol)]
		}
	}
	if before != "" && !strings.HasSuffix(before, "\n") && after != "" && !strings.HasPrefix(after, "\n") && !strings.HasPrefix(after, "\r\n") {
		before += s.eol
	}
	return before + after
}
