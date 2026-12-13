// Offline probe of character stats after the equipment and class dependencies.
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"

	"github.com/wowsims/forever/sim"
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/proto"
	"google.golang.org/protobuf/encoding/protojson"
)

func main() {
	sim.RegisterAll()
	in := bufio.NewScanner(os.Stdin)
	in.Buffer(make([]byte, 8192), 8<<20)
	out := json.NewEncoder(os.Stdout)
	for in.Scan() {
		req := new(proto.RaidSimRequest)
		if err := protojson.Unmarshal(in.Bytes(), req); err != nil {
			panic(err)
		}
		if len(req.Raid.Parties) != 1 || len(req.Raid.Parties[0].Players) != 1 {
			panic("one control player required")
		}
		result := core.ComputeStats(&proto.ComputeStatsRequest{Raid: req.Raid, Encounter: req.Encounter})
		if result.ErrorResult != "" {
			panic(result.ErrorResult)
		}
		player := result.RaidStats.Parties[0].Players[0]
		if err := out.Encode(map[string]any{"gear": player.GearStats.Stats, "final": player.FinalStats.Stats}); err != nil {
			panic(err)
		}
	}
	if err := in.Err(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
