// The set comparator is a separate, single-use executable. Its edits to the
// in-memory bonus table cannot affect the search scorer or the next comparison.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"sort"

	"github.com/wowsims/forever/sim"
	"github.com/wowsims/forever/sim/core"
	"github.com/wowsims/forever/sim/core/proto"
	"google.golang.org/protobuf/encoding/protojson"
)

type threshold struct {
	ID    int32  `json:"id"`
	Name  string `json:"name"`
	Count int32  `json:"count"`
}

type side struct {
	Bonuses []threshold `json:"bonuses"`
	Scores  []float64   `json:"scores,omitempty"`
}

func active(raw json.RawMessage) map[threshold]*core.ItemSet {
	req := new(proto.RaidSimRequest)
	if err := protojson.Unmarshal(raw, req); err != nil {
		panic(err)
	}
	player := req.Raid.Parties[0].Players[0]
	if player.EnableItemSwap || player.Database != nil {
		panic("dynamic equipment")
	}
	equipment := core.ProtoToEquipment(player.Equipment)
	out := make(map[threshold]*core.ItemSet)
	for _, b := range equipment.GearControlBonuses() {
		prof := b.RequiredProfession
		if prof != proto.Profession_ProfessionUnknown && prof != player.Profession1 && prof != player.Profession2 {
			continue
		}
		var found *core.ItemSet
		for _, set := range core.ItemSets() {
			if set.Name == b.Name && set.Bonuses[b.NumPieces] != nil {
				if found != nil {
					panic("ambiguous bonus")
				}
				found = set
			}
		}
		if found == nil || found.ID <= 0 {
			panic("unknown bonus")
		}
		out[threshold{found.ID, b.Name, b.NumPieces}] = found
	}
	return out
}

func suppress(current, other map[threshold]*core.ItemSet) side {
	result := side{Bonuses: []threshold{}}
	for key, set := range current {
		if _, same := other[key]; same {
			continue
		}
		if set.Bonuses[key.Count] == nil {
			panic("missing bonus")
		}
		delete(set.Bonuses, key.Count)
		result.Bonuses = append(result.Bonuses, key)
	}
	sort.Slice(result.Bonuses, func(i, j int) bool {
		a, b := result.Bonuses[i], result.Bonuses[j]
		if a.ID == b.ID {
			return a.Count < b.Count
		}
		return a.ID < b.ID
	})
	return result
}

func main() {
	sim.RegisterAll()
	var input struct{ Before, After json.RawMessage }
	if err := json.NewDecoder(io.LimitReader(os.Stdin, 8<<20)).Decode(&input); err != nil {
		panic(err)
	}
	left, right := active(input.Before), active(input.After)
	lost, gained := suppress(left, right), suppress(right, left)
	for _, trial := range []struct {
		side *side
		raw  json.RawMessage
	}{{&lost, input.Before}, {&gained, input.After}} {
		s, raw := trial.side, trial.raw
		if len(s.Bonuses) == 0 {
			continue
		}
		scores, err := run(raw)
		if err != nil {
			panic(fmt.Errorf("set comparison failed: %w", err))
		}
		s.Scores = scores
	}
	if err := json.NewEncoder(os.Stdout).Encode(map[string]side{"lost": lost, "gained": gained}); err != nil {
		panic(err)
	}
}
