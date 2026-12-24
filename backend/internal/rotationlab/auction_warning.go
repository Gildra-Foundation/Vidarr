package rotationlab

import (
	"bytes"
	"errors"
)

// Profileset diagnostics may appear only on stderr, even in JSON2 runs.
// The native stream is shared. Mark every row conservatively and never
// store the text, which may contain a character name or local path.
func auctionStderrWarning(data []byte) (bool, error) {
	if len(data) >= maxSimCOutputBytes {
		return false, errors.New("incomplete SimulationCraft auction diagnostics")
	}
	warning := false
	for len(data) > 0 {
		line, rest, _ := bytes.Cut(data, []byte("\n"))
		data = rest
		line = bytes.TrimSpace(line)
		if len(line) == 0 {
			continue
		}
		level, _, _ := bytes.Cut(line, []byte(":"))
		switch string(level) {
		case "Trivial":
		case "Severe", "Not Yet Implemented", "Error":
			return false, errors.New("unsupported SimulationCraft auction mechanics")
		default:
			warning = true
		}
	}
	return warning, nil
}
